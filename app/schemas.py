"""Response models.

They describe every field in the OpenAPI document that RapidAPI Studio imports,
so a subscriber sees typed examples instead of a blob.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Shared
# --------------------------------------------------------------------------- #
class ErrorBody(BaseModel):
    code: str = Field(description="Machine-readable error code.")
    message: str = Field(description="What went wrong, with the service key always redacted.")
    hint: str | None = Field(default=None, description="What the caller can change to succeed.")


class ErrorResponse(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: str = Field(description="Always 'ok' when the process is serving traffic.")


# --------------------------------------------------------------------------- #
# K-Pop charts
# --------------------------------------------------------------------------- #
class ChartItem(BaseModel):
    rank: int = Field(description="1-based position in the Apple Music Korea chart.")
    title: str
    artist: str
    releaseDate: str | None = None
    genres: list[str] = Field(default_factory=list)
    isKpop: bool = Field(description="True when the track/album is tagged K-Pop.")
    url: str | None = None
    artworkUrl: str | None = Field(default=None, description="Artwork at 1000x1000 when available.")


class ChartResponse(BaseModel):
    chart: str
    country: str
    updated: str | None = Field(default=None, description="Feed timestamp in KST.")
    items: list[ChartItem]
    totalInChart: int = Field(description="Items held before the K-Pop filter and limit.")
    kpopOnly: bool
    attribution: str
    fetchedAt: str
    stale: bool = Field(
        default=False,
        description="True when the upstream was unreachable and this is the last good answer.",
    )


# --------------------------------------------------------------------------- #
# Startup grants
# --------------------------------------------------------------------------- #
class GrantItem(BaseModel):
    id: str = Field(description="Stable announcement id, e.g. kstartup:12345.")
    source: str = Field(description="K-Startup or bizinfo.")
    title: str
    organization: str
    category: str
    target: str = Field(description="Eligible applicants as published, contacts removed.")
    region: str | None = None
    startDate: str | None = Field(default=None, description="YYYY-MM-DD, application opens.")
    endDate: str | None = Field(default=None, description="YYYY-MM-DD, application closes.")
    status: str = Field(description="open, upcoming, closed or unknown.")
    daysLeft: int | None = None
    url: str | None = None


class GrantsResponse(BaseModel):
    items: list[GrantItem]
    scanned: int = Field(description="Announcements read from both feeds before filtering.")
    matched: int = Field(description="Announcements matching the filters.")
    keyword: str
    region: str
    includeClosed: bool
    attribution: str
    fetchedAt: str
    stale: bool = False


# --------------------------------------------------------------------------- #
# Real estate
# --------------------------------------------------------------------------- #
class TradeItem(BaseModel):
    complex: str = Field(description="Apartment complex name (aptNm).")
    dong: str = Field(description="Legal dong (umdNm).")
    areaM2: float | None = Field(default=None, description="Exclusive floor area in m².")
    priceManwon: int | None = Field(default=None, description="Reported price in 만원.")
    priceKrw: int | None = Field(default=None, description="Reported price in KRW.")
    floor: str | None = None
    buildYear: str | None = None
    dealDate: str | None = Field(default=None, description="YYYY-MM-DD contract date.")
    dealingType: str | None = None
    cancelled: str | None = Field(default=None, description="Cancellation marker; null when active.")
    district: str


class TradeSummary(BaseModel):
    count: int
    medianPriceManwon: float | None = None
    averagePriceManwon: float | None = None
    minPriceManwon: int | None = None
    maxPriceManwon: int | None = None
    averagePerM2Manwon: float | None = None


class IndustryCount(BaseModel):
    industry: str
    count: int


class ShopSample(BaseModel):
    name: str
    industry: str
    dong: str
    address: str


class CommercialSummary(BaseModel):
    total: int = Field(description="Registered shops the feed reports for the district.")
    sampled: int = Field(description="Shops actually read on this request's pages.")
    topIndustries: list[IndustryCount]
    samples: list[ShopSample]


class RealestateResponse(BaseModel):
    dataset: str = Field(description="apartment or commercial.")
    districtCode: str = Field(description="5-digit 법정동 district code.")
    district: str
    month: str | None = Field(default=None, description="Contract month (YYYY-MM) for apartment trades.")
    items: list[TradeItem]
    total: int
    fetched: int
    summary: TradeSummary | None = None
    commercial: CommercialSummary | None = None
    attribution: str
    fetchedAt: str
    stale: bool = False


# --------------------------------------------------------------------------- #
# Tourism
# --------------------------------------------------------------------------- #
class TourismItem(BaseModel):
    contentId: str
    title: str
    type: str = Field(description="attraction, festival / event, shopping, restaurant, lodging, ...")
    address: str
    latitude: float | None = None
    longitude: float | None = None
    image: str | None = None
    regionCode: str | None = None
    modified: str | None = None


class TourismResponse(BaseModel):
    items: list[TourismItem]
    total: int
    region: str
    type: str
    keyword: str
    attribution: str
    fetchedAt: str
    stale: bool = False
