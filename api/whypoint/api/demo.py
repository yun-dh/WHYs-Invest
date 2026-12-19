from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from whypoint.api.deps import CurrentUser, get_current_user, get_session
from whypoint.demo.seed import seed_demo

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("/seed")
def seed(
    user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_session)
) -> dict[str, bool]:
    if not user.is_anonymous:
        raise HTTPException(status_code=403, detail="demo only")
    return {"seeded": seed_demo(session, user.id, date.today())}
