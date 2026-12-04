from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

import httpx

_LIST_URL = "https://opendart.fss.or.kr/api/list.json"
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
