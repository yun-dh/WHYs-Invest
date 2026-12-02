"""Listed-stock master (code, name, market) from KRX KIND's public listing download.

pykrx is not used here: its KRX endpoints now require a KRX login.
"""

import html
import re
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from whypoint.core.config import get_settings
from whypoint.core.db import make_engine
from whypoint.models import Stock

KIND_URL = "https://kind.krx.co.kr/corpgeneral/corpList.do"
_MARKETS = {"유가": "KOSPI", "코스닥": "KOSDAQ", "코넥스": "KONEX"}


@dataclass(frozen=True)
class StockRow:
    code: str
    name: str
    market: str


def _text(cell_html: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell_html))).strip()


def parse_kind_html(document: str) -> list[StockRow]:
    rows: list[StockRow] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", document, re.S):
        cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cells) < 3:
            continue
        name, market_label, code = cells[0], cells[1], cells[2]
        market = _MARKETS.get(market_label)
        if market is None or not code:
            continue
        if code.isdigit():
            code = code.zfill(6)  # spreadsheets drop leading zeros
        rows.append(StockRow(code=code.upper(), name=name, market=market))
    return rows


def fetch_stock_master_kind() -> list[StockRow]:
    response = httpx.get(KIND_URL, params={"method": "download", "searchType": "13"}, timeout=60)
    response.raise_for_status()
    return parse_kind_html(response.content.decode("euc-kr", errors="replace"))


def load_stock_master(session: Session, rows: list[StockRow]) -> int:
    existing = {s.code: s for s in session.scalars(select(Stock))}
    for row in rows:
        stock = existing.get(row.code)
        if stock is None:
            session.add(Stock(code=row.code, name=row.name, market=row.market))
        else:
            stock.name = row.name
            stock.market = row.market
    session.commit()
    return len(rows)


def main() -> None:
    rows = fetch_stock_master_kind()
    factory = sessionmaker(make_engine(get_settings().database_url))
    with factory() as session:
        count = load_stock_master(session, rows)
    print(f"loaded {count} stocks")


if __name__ == "__main__":
    main()
