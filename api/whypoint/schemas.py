from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from whypoint.constants import CHART_PRESETS, REASON_TYPES, SELL_REASONS


def _one_of(allowed: tuple[str, ...]):
    def check(value: str) -> str:
        if value not in allowed:
            raise ValueError(f"must be one of {', '.join(allowed)}")
        return value

    return check


ReasonType = Annotated[str, AfterValidator(_one_of(REASON_TYPES))]
SellReason = Annotated[str, AfterValidator(_one_of(SELL_REASONS))]
ChartPreset = Annotated[str, AfterValidator(_one_of(CHART_PRESETS))]
PositiveInt = Annotated[int, Field(gt=0)]


class ReasonIn(BaseModel):
    types: list[ReasonType] = Field(min_length=1)
    memo: str | None = None
    source_title: str | None = None


class SellRuleIn(BaseModel):
    target_price: PositiveInt | None = None
    stop_price: PositiveInt | None = None
    chart_preset: ChartPreset | None = None
    chart_param: PositiveInt | None = None
    notify_on_weaken: bool = True

    @model_validator(mode="after")
    def _drop_pct_needs_param(self):
        if self.chart_preset == "drop_pct" and self.chart_param is None:
            raise ValueError("chart_param is required for drop_pct")
        return self


class BuyIn(BaseModel):
    stock_code: str
    traded_at: date
    price: PositiveInt
    qty: PositiveInt
    reason: ReasonIn | None = None
    sell_rule: SellRuleIn | None = None


class SellIn(BaseModel):
    traded_at: date
    price: PositiveInt
    qty: PositiveInt
    sell_reason: SellReason


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ReasonOut(_Out):
    version: int
    types: list[str]
    memo: str | None
    source_title: str | None
    status: str
    created_at: datetime


class SellRuleOut(_Out):
    target_price: int | None
    stop_price: int | None
    chart_preset: str | None
    chart_param: int | None
    notify_on_weaken: bool


class TradeOut(_Out):
    side: str
    traded_at: date
    price: int
    qty: int


class PositionDetail(BaseModel):
    id: str
    stock_code: str
    stock_name: str
    status: str
    opened_at: date
    closed_at: date | None
    held_qty: int
    avg_cost: float | None
    reason: ReasonOut | None
    reason_versions: int
    sell_rule: SellRuleOut | None
    trades: list[TradeOut]
    current_price: int | None = None
    return_pct: float | None = None


class PositionListItem(BaseModel):
    id: str
    stock_code: str
    stock_name: str
    status: str
    held_qty: int
    avg_cost: float | None
    current_price: int | None
    return_pct: float | None
    reason_types: list[str]
    reason_memo: str | None
    reason_status: str | None
    has_sell_rule: bool
    unread_alerts: int = 0


class AlertOut(BaseModel):
    id: str
    position_id: str
    stock_code: str
    stock_name: str
    kind: str
    basis: str
    trade_date: date
    threshold: int | None = None
    observed: int | None = None
    close: int | None = None
    preset: str | None = None
    title: str | None = None
    url: str | None = None
    label: str | None = None
    quote: str | None = None
    user_action: str | None = None
    position_open: bool
    reason_types: list[str]
    reason_memo: str | None
    created_at: datetime
    read_at: datetime | None


class AlertActionIn(BaseModel):
    action: Literal["keep"]


class PushKeysIn(BaseModel):
    p256dh: str
    auth: str


PushEndpoint = Annotated[str, Field(pattern=r"^https://", max_length=2048)]


class PushSubscriptionIn(BaseModel):
    endpoint: PushEndpoint
    keys: PushKeysIn


class PushUnsubscribeIn(BaseModel):
    endpoint: PushEndpoint


class UnreadCountOut(BaseModel):
    count: int


class ReasonTypeStatOut(BaseModel):
    type: str
    count: int
    avg_return_pct: float
    avg_holding_days: float


class ReviewSummary(BaseModel):
    review_count: int
    followed_rate: float | None
    by_reason_type: list[ReasonTypeStatOut]
