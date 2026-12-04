import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from whypoint.api.deps import (
    CurrentUser,
    DartSource,
    get_current_user,
    get_dart_source,
    get_session,
)
from whypoint.models import Stock
from whypoint.sources.dart import DartError

router = APIRouter(prefix="/stocks", tags=["stocks"])

MAX_RESULTS = 10
DISCLOSURE_DAYS = 7
MAX_DISCLOSURES = 3
KST = ZoneInfo("Asia/Seoul")

logger = logging.getLogger(__name__)


class StockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    market: str


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/search", response_model=list[StockOut])
def search(
    q: str = "",
    _: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[Stock]:
    term = q.strip()
    if not term:
        return []
    escaped = _escape_like(term)
    return list(
        session.scalars(
            select(Stock)
            .where(
                or_(
                    Stock.name.ilike(f"%{escaped}%", escape="\\"),
                    Stock.code.ilike(f"{escaped}%", escape="\\"),
                )
            )
            .order_by(Stock.name)
            .limit(MAX_RESULTS)
        )
    )


class DisclosureOut(BaseModel):
    title: str
    date: date
    url: str


@router.get("/{code}/disclosures", response_model=list[DisclosureOut])
def recent_disclosures(
    code: str,
    _: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_session),
    dart: DartSource | None = Depends(get_dart_source),
) -> list[DisclosureOut]:
    if dart is None:
        return []
    stock = session.get(Stock, code)
    if stock is None or not stock.dart_corp_code:
        return []
    today = datetime.now(KST).date()
    try:
        found = dart.disclosures(
            stock.dart_corp_code, today - timedelta(days=DISCLOSURE_DAYS), today
        )
    except DartError as e:
        logger.warning("DART disclosures unavailable: %s", e)
        return []
    except Exception as e:  # noqa: BLE001 - never 500 on DART; text may contain the key
        logger.warning("DART disclosures failed: %s", type(e).__name__)
        return []
    found = sorted(found, key=lambda d: (d.rcept_date, d.rcept_no), reverse=True)
    return [
        DisclosureOut(title=d.report_nm, date=d.rcept_date, url=d.url)
        for d in found[:MAX_DISCLOSURES]
    ]
