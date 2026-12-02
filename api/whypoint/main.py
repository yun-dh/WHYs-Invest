from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from whypoint.api import positions, reviews, stocks
from whypoint.holdings.service import InvalidTrade, NotFound

app = FastAPI(title="Why:Point API")
app.include_router(positions.router)
app.include_router(reviews.router)
app.include_router(stocks.router)


@app.exception_handler(NotFound)
def _not_found(_: Request, exc: NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidTrade)
def _invalid_trade(_: Request, exc: InvalidTrade) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
