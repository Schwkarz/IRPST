from fastapi import APIRouter, Header, HTTPException

from app.models.schemas import AuthResponse, ConversationDetail, ConversationSummary, LoginRequest, RegisterRequest, UserHistoryItem, UserProfile, UserPublic
from app.services.user_store import user_store

router = APIRouter()


def _require_user_id(authorization: str | None) -> str:
    user_id = user_store.user_id_from_authorization(authorization)
    if not user_id:
        raise HTTPException(status_code=401, detail="请先登录")
    return user_id


@router.post("/auth/register", response_model=AuthResponse)
async def register(request: RegisterRequest) -> AuthResponse:
    try:
        token, user, profile = user_store.register(request.username, request.password, request.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return AuthResponse(token=token, user=user, profile=profile, history=[])


@router.post("/auth/login", response_model=AuthResponse)
async def login(request: LoginRequest) -> AuthResponse:
    try:
        token, user, profile = user_store.login(request.username, request.password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return AuthResponse(token=token, user=user, profile=profile, history=user_store.list_history(user.user_id))


@router.get("/auth/me", response_model=UserPublic)
async def me(authorization: str | None = Header(default=None)) -> UserPublic:
    return user_store.get_user(_require_user_id(authorization))


@router.get("/users/me/profile", response_model=UserProfile)
async def my_profile(authorization: str | None = Header(default=None)) -> UserProfile:
    return user_store.get_profile(_require_user_id(authorization))


@router.get("/users/me/history", response_model=list[UserHistoryItem])
async def my_history(authorization: str | None = Header(default=None)) -> list[UserHistoryItem]:
    return user_store.list_history(_require_user_id(authorization))


@router.get("/conversations", response_model=list[ConversationSummary])
async def conversations(authorization: str | None = Header(default=None)) -> list[ConversationSummary]:
    return user_store.list_conversations(_require_user_id(authorization))


@router.post("/conversations", response_model=ConversationSummary)
async def create_conversation(authorization: str | None = Header(default=None)) -> ConversationSummary:
    return user_store.create_conversation(_require_user_id(authorization))


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, authorization: str | None = Header(default=None)) -> dict[str, bool]:
    try:
        user_store.delete_conversation(_require_user_id(authorization), conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def conversation_detail(conversation_id: str, authorization: str | None = Header(default=None)) -> ConversationDetail:
    try:
        return user_store.get_conversation_detail(_require_user_id(authorization), conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
