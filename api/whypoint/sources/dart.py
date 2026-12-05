"""DART client: disclosure list and document text.

The real document.xml layout (zip member names, member encoding, size, latency) is UNVERIFIED:
no live call has been made. extract_text is therefore tolerant: it reads every .xml/.html/.htm
member, decodes as UTF-8, then cp949 if that is not valid UTF-8, and finally UTF-8 with
errors="replace". Revisit once a real response has been inspected.
"""

import io
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Protocol

import httpx

_LIST_URL = "https://opendart.fss.or.kr/api/list.json"
_DOCUMENT_URL = "https://opendart.fss.or.kr/api/document.xml"
_TEXT_SUFFIXES = (".xml", ".html", ".htm")
# The zip is third-party input, so every dimension is bounded. The judge only ever uses the first
# max_chars (~8000) characters, so a few MB of decompressed text in total is far more than needed.
_MAX_TOTAL_BYTES = 4_000_000  # decompressed bytes read across all members
_MAX_MEMBER_BYTES = 20_000_000  # members declaring a larger size are skipped unread
_MAX_MEMBERS = 50  # members considered
_MAX_RESPONSE_BYTES = 20_000_000  # downloaded zip size
_VIEWER_URL = "https://dart.fss.or.kr/dsp/viewer.do?rcpNo={rcept_no}"


class DartError(Exception):
    """DART request or response failure. Messages never carry the API key or request URL."""


@dataclass(frozen=True)
class Disclosure:
    rcept_no: str
    report_nm: str
    rcept_date: date
    url: str


class DartSource(Protocol):
    def disclosures(self, corp_code: str, start: date, end: date) -> list[Disclosure]:
        """Disclosures received in [start, end], oldest first. Failures raise DartError."""
        ...

    def document_text(self, rcept_no: str) -> str:
        """Plain text of a disclosure document. Failures raise DartError."""
        ...


class _TextCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    # Every tag boundary becomes a space so adjacent elements (<P>a</P><P>b</P>) do not fuse.
    def handle_starttag(self, tag, attrs):
        self.parts.append(" ")
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        self.parts.append(" ")
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _decode(raw: bytes, truncated: bool = False) -> str:
    # A byte-budget cut can split a multibyte character; drop up to 3 trailing bytes for UTF-8.
    for trim in range(4 if truncated else 1):
        try:
            return (raw[: len(raw) - trim] if trim else raw).decode("utf-8")
        except UnicodeDecodeError:
            continue
    try:
        return raw.decode("cp949")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def extract_text(zip_bytes: bytes) -> str:
    """Concatenate the tag-stripped, whitespace-collapsed text of every xml/html member."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise DartError("DART document is not a zip archive") from None
    texts: list[str] = []
    remaining = _MAX_TOTAL_BYTES
    with archive:
        for info in archive.infolist()[:_MAX_MEMBERS]:
            if remaining <= 0:
                break
            if not info.filename.lower().endswith(_TEXT_SUFFIXES):
                continue
            if info.file_size > _MAX_MEMBER_BYTES:
                continue
            limit = min(remaining, _MAX_MEMBER_BYTES)
            try:
                with archive.open(info) as member:
                    raw = member.read(limit)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError):
                raise DartError("DART document could not be read") from None
            remaining -= len(raw)
            parser = _TextCollector()
            parser.feed(_decode(raw, truncated=len(raw) == limit))
            parser.close()
            text = " ".join("".join(parser.parts).split())
            if text:
                texts.append(text)
    if not texts:
        raise DartError("DART document has no text")
    return " ".join(texts)[:_MAX_TOTAL_BYTES]


def _parse_row(row: dict) -> Disclosure | None:
    rcept_no = str(row.get("rcept_no") or "").strip()
    report_nm = str(row.get("report_nm") or "").strip()
    raw_date = str(row.get("rcept_dt") or "")
    if not rcept_no or not report_nm or len(raw_date) != 8 or not raw_date.isdigit():
        return None
    try:
        rcept_date = datetime.strptime(raw_date, "%Y%m%d").date()
    except ValueError:
        return None
    return Disclosure(
        rcept_no=rcept_no,
        report_nm=report_nm,
        rcept_date=rcept_date,
        url=_VIEWER_URL.format(rcept_no=rcept_no),
    )


def parse_list_response(payload: dict) -> list[Disclosure]:
    """Parse DART list.json. "013" (no data) is empty; other non-"000" statuses raise."""
    status = str(payload.get("status", ""))
    if status == "013":
        return []
    if status != "000":
        raise DartError(f"DART status {status}: {payload.get('message', '')}")
    rows = payload.get("list") or []
    parsed = [d for d in (_parse_row(r) for r in rows if isinstance(r, dict)) if d is not None]
    return sorted(parsed, key=lambda d: (d.rcept_date, d.rcept_no))


class DartClient:
    def __init__(self, api_key: str, *, client: httpx.Client | None = None, timeout: float = 5.0):
        self._api_key = api_key
        self._client = client or httpx.Client()
        self._timeout = timeout

    def disclosures(self, corp_code: str, start: date, end: date) -> list[Disclosure]:
        params = {
            "crtfc_key": self._api_key,
            "corp_code": corp_code,
            "bgn_de": start.strftime("%Y%m%d"),
            "end_de": end.strftime("%Y%m%d"),
            "page_count": 100,
        }
        try:
            response = self._client.get(_LIST_URL, params=params, timeout=self._timeout)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            # The key is in the request URL, so the original exception must not be chained.
            raise DartError("DART request failed") from None
        if not isinstance(payload, dict):
            raise DartError("DART returned an unexpected response")
        return parse_list_response(payload)

    def document_text(self, rcept_no: str) -> str:
        params = {"crtfc_key": self._api_key, "rcept_no": rcept_no}
        try:
            with self._client.stream(
                "GET", _DOCUMENT_URL, params=params, timeout=self._timeout
            ) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > _MAX_RESPONSE_BYTES:
                        raise DartError("DART document too large")
                    chunks.append(chunk)
            content = b"".join(chunks)
        except httpx.HTTPError:
            # The key is in the request URL, so the original exception must not be chained.
            raise DartError("DART request failed") from None
        if not content.startswith(b"PK"):
            # DART reports errors (e.g. status 014) as a non-zip payload.
            raise DartError("DART returned no document")
        return extract_text(content)
