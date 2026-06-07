from pydantic import BaseModel, Field


class GeoPoint(BaseModel):
    lat: float
    lng: float


class Poi(BaseModel):
    poi_id: str
    name: str
    category: str
    sub_category: str | None = None
    district: str | None = None
    sub_area: str | None = None
    address: str | None = None
    location: GeoPoint
    business_hours: str
    avg_price_rmb: int
    stay_time_min: int | None = None
    recommended_duration_min: int
    tags: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    crowd_level: int | None = None
    queue_level: int | None = None
    reservation_required: bool | None = None
    indoor: bool | None = None
    transit: str | None = None
    rating_hint: float | None = None


class Review(BaseModel):
    review_id: str
    poi_id: str
    user_id: str | None = None
    rating: float
    content: str
    visit_time: str
    sentiment: str | None = None
    tags: list[str] = Field(default_factory=list)


class Intent(BaseModel):
    travel_pace: str = "适中"
    time_budget_min: int = 360
    budget_rmb: int | None = None
    requested_stop_count: int | None = Field(default=None, ge=1, le=6)
    preferences: list[str] = Field(default_factory=list)
    aversions: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    districts: list[str] = Field(default_factory=list)
    start_time: str = "10:00"
    raw: dict = Field(default_factory=dict)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1200)
    conversation_id: str | None = None
    conversation_context: str | None = Field(default=None, max_length=4000)
    start_time: str | None = None
    time_budget_min: int | None = Field(default=None, ge=60, le=960)
    budget_rmb: int | None = Field(default=None, ge=0, le=10000)
    start_location: GeoPoint | None = None


class RouteStop(BaseModel):
    poi_id: str
    name: str
    category: str
    sub_category: str | None = None
    district: str | None = None
    sub_area: str | None = None
    address: str | None = None
    location: GeoPoint
    arrival_time: str
    stay_minutes: int
    travel_minutes_from_previous: int
    distance_km_from_previous: float
    avg_price_rmb: int
    estimated_spend_rmb: int | None = None
    business_hours: str
    tags: list[str]
    highlights: list[str] = Field(default_factory=list)
    queue_level: int | None = None
    crowd_level: int | None = None
    transit: str | None = None
    match_score: float
    reason: str
    review_highlight: str | None = None


class RouteResponse(BaseModel):
    conversation_id: str | None = None
    message: str
    summary: str
    intent: Intent
    status_steps: list[str]
    route: list[RouteStop]
    polyline: list[GeoPoint]
    total_time_min: int
    total_cost_rmb: int
    fallback_used: bool = False


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_\u4e00-\u9fff]+$")
    password: str = Field(min_length=6, max_length=80)
    display_name: str | None = Field(default=None, max_length=32)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=80)


class UserPublic(BaseModel):
    user_id: str
    username: str
    display_name: str
    created_at: str


class UserProfile(BaseModel):
    user_id: str
    travel_pace: str = "适中"
    preferred_categories: list[str] = Field(default_factory=list)
    preference_tags: list[str] = Field(default_factory=list)
    aversion_tags: list[str] = Field(default_factory=list)
    preferred_districts: list[str] = Field(default_factory=list)
    budget_rmb: int | None = None
    history_count: int = 0
    updated_at: str | None = None


class UserHistoryItem(BaseModel):
    history_id: str
    user_id: str
    conversation_id: str | None = None
    message: str
    summary: str
    route_names: list[str]
    route_poi_ids: list[str]
    intent: dict
    total_time_min: int
    total_cost_rmb: int
    created_at: str


class AuthResponse(BaseModel):
    token: str
    user: UserPublic
    profile: UserProfile
    history: list[UserHistoryItem] = Field(default_factory=list)


class ConversationSummary(BaseModel):
    conversation_id: str
    user_id: str
    title: str
    last_summary: str | None = None
    created_at: str
    updated_at: str


class ConversationMessage(BaseModel):
    message_id: str
    conversation_id: str
    role: str
    content: str
    created_at: str


class ConversationDetail(BaseModel):
    conversation: ConversationSummary
    messages: list[ConversationMessage] = Field(default_factory=list)
    last_response: RouteResponse | None = None
