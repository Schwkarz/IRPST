import json
from typing import Any

from app.models.schemas import ChatRequest, GeoPoint, Poi, RouteResponse
from app.services.data_loader import load_pois, load_reviews
from app.services.guide_writer import GuideWriter
from app.services.intent_agent import IntentAgent
from app.services.rag_engine import LocalRagEngine
from app.services.router import build_route_stops, filter_pois, order_route, target_stop_count


AREA_POINTS = {
    "人民广场": GeoPoint(lat=31.2304, lng=121.4737),
    "外滩": GeoPoint(lat=31.2397, lng=121.4903),
    "豫园": GeoPoint(lat=31.2270, lng=121.4920),
    "新天地": GeoPoint(lat=31.2195, lng=121.4752),
    "静安寺": GeoPoint(lat=31.2230, lng=121.4453),
    "南京西路": GeoPoint(lat=31.2310, lng=121.4550),
    "徐家汇": GeoPoint(lat=31.1839, lng=121.4377),
    "中山公园": GeoPoint(lat=31.2182, lng=121.4142),
    "虹桥": GeoPoint(lat=31.1960, lng=121.3820),
    "环球港": GeoPoint(lat=31.2315, lng=121.4140),
    "真如": GeoPoint(lat=31.2520, lng=121.3980),
    "北外滩": GeoPoint(lat=31.2510, lng=121.4950),
    "四川北路": GeoPoint(lat=31.2600, lng=121.4850),
    "五角场": GeoPoint(lat=31.2989, lng=121.5150),
    "大学路": GeoPoint(lat=31.3060, lng=121.5070),
    "杨浦滨江": GeoPoint(lat=31.2680, lng=121.5480),
    "黄兴公园": GeoPoint(lat=31.2930, lng=121.5370),
    "新江湾城": GeoPoint(lat=31.3220, lng=121.5150),
    "陆家嘴": GeoPoint(lat=31.2390, lng=121.4998),
    "世纪公园": GeoPoint(lat=31.2160, lng=121.5500),
    "张江": GeoPoint(lat=31.2040, lng=121.5950),
    "七宝": GeoPoint(lat=31.1560, lng=121.3560),
    "莘庄": GeoPoint(lat=31.1120, lng=121.3850),
    "顾村": GeoPoint(lat=31.3450, lng=121.3850),
    "松江大学城": GeoPoint(lat=31.0500, lng=121.2100),
    "佘山": GeoPoint(lat=31.0960, lng=121.1900),
    "泰晤士小镇": GeoPoint(lat=31.0340, lng=121.1960),
    "泗泾": GeoPoint(lat=31.1150, lng=121.2600),
    "嘉定新城": GeoPoint(lat=31.3300, lng=121.2600),
    "南翔": GeoPoint(lat=31.2950, lng=121.3150),
}


class PlannerService:
    def __init__(self) -> None:
        self._intent_agent = IntentAgent()
        self._guide_writer = GuideWriter()
        self._pois = load_pois()
        self._reviews = load_reviews()
        self._rag = LocalRagEngine(self._pois, self._reviews)

    async def plan(self, request: ChatRequest, memory: dict[str, Any] | None = None) -> RouteResponse:
        effective_request = self._with_memory(request, memory)
        intent, intent_fallback = await self._intent_agent.extract(effective_request)
        planning_origin = request.start_location or self._infer_planning_origin(effective_request.message)
        status_steps = ["已解析自然语言意图"]
        if effective_request.message != request.message:
            status_steps.append("已读取当前会话窗口的上一轮需求，并在原方案基础上叠加新条件")
        if planning_origin and not request.start_location:
            status_steps.append("已根据对话中的起点或片区信息锁定路线中心")

        candidates, filter_steps = filter_pois(self._pois, intent)
        status_steps.extend(filter_steps)
        if not candidates:
            candidates = self._pois
            status_steps.append("硬过滤为空，已回退到全量 POI 做兜底推荐")

        top_k = max(target_stop_count(intent) + 5, 8)
        matches = self._rag.retrieve(
            query=effective_request.message,
            candidates=candidates,
            preferences=intent.preferences,
            aversions=intent.aversions,
            top_k=top_k,
        )
        status_steps.append(f"正在从 {len(self._reviews)} 条历史评价中检索，召回 {len(matches)} 个高相关地点")

        if not matches:
            fallback_candidates = sorted(
                self._pois,
                key=lambda poi: (poi["avg_price_rmb"], poi.get("stay_time_min") or poi["recommended_duration_min"]),
            )[:top_k]
            matches = self._rag.retrieve(
                query=request.message,
                candidates=fallback_candidates,
                preferences=[],
                aversions=[],
                top_k=top_k,
            )
            status_steps.append("语义召回为空，已启用低预算高可达候选")

        ordered = order_route(matches, intent=intent, start_location=planning_origin)
        stops, total_time, total_cost, polyline = build_route_stops(
            ordered,
            intent=intent,
            start_location=planning_origin,
        )
        if total_time > intent.time_budget_min and len(ordered) > 1:
            while total_time > intent.time_budget_min and len(ordered) > 1:
                ordered = ordered[:-1]
                stops, total_time, total_cost, polyline = build_route_stops(
                    ordered,
                    intent=intent,
                    start_location=planning_origin,
                )
            status_steps.append(f"已按 {intent.time_budget_min} 分钟预算裁剪为 {len(stops)} 站")
        status_steps.append("已按地理距离完成物理路线连线")

        message, summary, guide_fallback = await self._guide_writer.write(
            user_message=effective_request.message,
            intent=intent,
            stops=stops,
            total_time_min=total_time,
            total_cost_rmb=total_cost,
        )
        status_steps.append("已生成导游式行程说明")

        for poi in self._pois[:1]:
            Poi.model_validate(poi)

        return RouteResponse(
            conversation_id=request.conversation_id,
            message=message,
            summary=summary,
            intent=intent,
            status_steps=status_steps,
            route=stops,
            polyline=polyline,
            total_time_min=total_time,
            total_cost_rmb=total_cost,
            fallback_used=intent_fallback or guide_fallback,
        )

    def _with_memory(self, request: ChatRequest, memory: dict[str, Any] | None) -> ChatRequest:
        context_parts: list[str] = []
        if request.conversation_context:
            context_parts.append(request.conversation_context)
        if memory:
            prior_user_messages = memory.get("prior_user_messages") or []
            if prior_user_messages:
                context_parts.append("历史用户需求：" + "；".join(prior_user_messages[-4:]))
            last_intent = memory.get("last_intent")
            if last_intent:
                context_parts.append("上一版结构化意图：" + json.dumps(last_intent, ensure_ascii=False))
            last_summary = memory.get("last_summary")
            if last_summary:
                context_parts.append("上一版路线摘要：" + str(last_summary))

        if not context_parts:
            return request

        merged_message = (
            "这是同一个会话窗口内的连续路线规划。请保留已确认的时间、区域、品类和偏好，"
            "只根据用户最新补充调整方案，不要把最新短句当成全新需求。\n"
            + "\n".join(context_parts)
            + "\n用户最新补充："
            + request.message
        )
        return request.model_copy(update={"message": merged_message})

    def _infer_planning_origin(self, message: str) -> GeoPoint | None:
        for area, point in AREA_POINTS.items():
            if area in message:
                return point
        return None
