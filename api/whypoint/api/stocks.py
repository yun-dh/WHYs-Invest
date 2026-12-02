from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.models import Stock

router = APIRouter(prefix="/stocks", tags=["stocks"])

MAX_RESULTS = 10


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
