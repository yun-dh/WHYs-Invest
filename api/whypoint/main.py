from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from whypoint.api import alerts, demo, positions, push, reviews, stocks
from whypoint.core.config import get_settings
from whypoint.holdings.service import InvalidTrade, NotFound

app = FastAPI(title="WHYs API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(positions.router)
app.include_router(reviews.router)
app.include_router(stocks.router)
app.include_router(alerts.router)
app.include_router(push.router)
app.include_router(demo.router)


@app.exception_handler(NotFound)
def _not_found(_: Request, exc: NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidTrade)
def _invalid_trade(_: Request, exc: InvalidTrade) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
