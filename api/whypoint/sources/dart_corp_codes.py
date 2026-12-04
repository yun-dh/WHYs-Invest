"""Fill stocks.dart_corp_code from DART's corpCode.xml bulk download.

DART queries companies by an 8-digit corp_code, not by the 6-digit stock code.
Run once (and after new listings): python -m whypoint.sources.dart_corp_codes
"""

import io
import xml.etree.ElementTree as ET
import zipfile

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from whypoint.core.config import get_settings
from whypoint.core.db import make_engine
from whypoint.models import Stock
from whypoint.sources.dart import DartError

_CORP_CODE_URL = "https://opendart.fss.or.kr/api/corpCode.xml"
_MAX_UNZIPPED_BYTES = 50 * 1024 * 1024  # guard against a zip bomb


def parse_corp_code_xml(xml_bytes: bytes) -> dict[str, str]:
    """Map 6-digit stock code -> 8-digit corp_code. Unlisted companies are skipped."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise DartError("DART corp code XML is malformed") from None
    mapping: dict[str, str] = {}
    for item in root.iter("list"):
        stock_code = (item.findtext("stock_code") or "").strip()
        corp_code = (item.findtext("corp_code") or "").strip()
        if stock_code and corp_code:
            mapping[stock_code] = corp_code
    return mapping


def _read_first_xml(body: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            names = zf.namelist()
            if not names:
                raise DartError("DART corp code zip is empty")
            # Read with a cap instead of trusting the declared size in the zip header.
            with zf.open(names[0]) as member:
                data = member.read(_MAX_UNZIPPED_BYTES + 1)
    except zipfile.BadZipFile:
        # DART answers errors (bad key, rate limit) with a small non-zip body.
        raise DartError("DART did not return a corp code zip") from None
    if len(data) > _MAX_UNZIPPED_BYTES:
        raise DartError("DART corp code XML exceeds the size limit")
    return data


def fetch_corp_code_map(api_key: str, *, client: httpx.Client | None = None) -> dict[str, str]:
    http = client or httpx.Client()
    try:
        response = http.get(_CORP_CODE_URL, params={"crtfc_key": api_key}, timeout=60)
        response.raise_for_status()
        body = response.content
    except httpx.HTTPError:
        # The key is in the request URL, so the original exception must not be chained.
        raise DartError("DART corp code request failed") from None
    return parse_corp_code_xml(_read_first_xml(body))


def load_corp_codes(session: Session, mapping: dict[str, str]) -> int:
    """Set dart_corp_code on stocks already in the master; returns how many matched."""
    matched = 0
    for stock in session.scalars(select(Stock)):
        if stock.code not in mapping:
            continue
        matched += 1
        if stock.dart_corp_code != mapping[stock.code]:
            stock.dart_corp_code = mapping[stock.code]
    session.commit()
    return matched


def main() -> int:
    settings = get_settings()
    if not settings.dart_api_key:
        print("DART_API_KEY is not set; get one at https://opendart.fss.or.kr and set it in .env")
        return 1
    mapping = fetch_corp_code_map(settings.dart_api_key)
    factory = sessionmaker(make_engine(settings.database_url))
    with factory() as session:
        count = load_corp_codes(session, mapping)
    print(f"filled dart_corp_code for {count} stocks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
