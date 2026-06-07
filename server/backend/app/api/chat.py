from fastapi import APIRouter, Header, HTTPException

from app.models.schemas import ChatRequest, RouteResponse
from app.services.planner import PlannerService
from app.services.user_store import user_store

router = APIRouter()
planner = PlannerService()


@router.post("/chat", response_model=RouteResponse)
async def chat(request: ChatRequest, authorization: str | None = Header(default=None)) -> RouteResponse:
    try:
        user_id = user_store.user_id_from_authorization(authorization)
        memory = {}
        if user_id:
            conversation = user_store.ensure_conversation(user_id, request.conversation_id, request.message)
            request.conversation_id = conversation.conversation_id
            memory = user_store.conversation_memory(user_id, conversation.conversation_id)
        response = await planner.plan(request, memory=memory)
        if user_id:
            user_store.record_plan(user_id, request.message, response, request.conversation_id)
        elif request.conversation_id:
            response.conversation_id = request.conversation_id
        return response
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"路线规划服务暂时不可用：{exc}",
        ) from exc


@router.post("/route", response_model=RouteResponse)
async def route(request: ChatRequest, authorization: str | None = Header(default=None)) -> RouteResponse:
    return await chat(request, authorization)
