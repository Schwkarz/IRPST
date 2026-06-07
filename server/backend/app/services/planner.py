import json
import re
from itertools import combinations
from typing import Any

from app.models.schemas import ChatRequest, GeoPoint, Intent, Poi, RouteResponse
from app.services.data_loader import load_pois, load_reviews
from app.services.guide_writer import GuideWriter
from app.services.intent_agent import EVENING_TOKENS, IntentAgent
from app.services.rag_engine import LocalRagEngine
from app.services.router import build_route_stops, estimated_spend_rmb, filter_pois, order_route, target_stop_count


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
DRINK_TOKENS = ["小酌", "微醺", "酒吧", "精酿", "鸡尾酒", "喝点酒", "喝点小酒"]


class PlannerService:
    def __init__(self) -> None:
        self._intent_agent = IntentAgent()
        self._guide_writer = GuideWriter()
        self._pois = load_pois()
        self._reviews = load_reviews()
        self._rag = LocalRagEngine(self._pois, self._reviews)

    async def plan(self, request: ChatRequest, memory: dict[str, Any] | None = None) -> RouteResponse:
        memory_state = self._memory_state(request, memory)
        effective_request = self._with_memory(request, memory_state)
        intent, intent_fallback = await self._intent_agent.extract(effective_request)
        intent = self._merge_intent_with_memory(intent, request.message, memory_state)
        intent = self._shape_intent_for_tasks(intent, request.message, memory_state.get("last_route_count"))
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
        if len(set(intent.categories)) >= 2 and not intent.districts and not planning_origin:
            top_k = max(top_k, 18)
        elif len(set(intent.categories)) >= 3:
            top_k = max(top_k, 12)
        rag_preferences = self._rag_preferences(intent)
        matches = self._rag.retrieve(
            query=effective_request.message,
            candidates=candidates,
            preferences=rag_preferences,
            aversions=intent.aversions,
            top_k=top_k,
        )
        matches = self._ensure_category_match_coverage(matches, candidates, effective_request.message, intent, rag_preferences)
        status_steps.append(f"正在从 {len(self._reviews)} 条历史评价中检索，召回 {len(matches)} 个高相关地点")

        if not matches:
            fallback_candidates = sorted(
                self._pois,
                key=lambda poi: (poi["avg_price_rmb"], poi.get("stay_time_min") or poi["recommended_duration_min"]),
            )[:top_k]
            matches = self._rag.retrieve(
                query=request.message,
                candidates=fallback_candidates,
                preferences=rag_preferences,
                aversions=[],
                top_k=top_k,
            )
            matches = self._ensure_category_match_coverage(matches, fallback_candidates, request.message, intent, rag_preferences)
            status_steps.append("语义召回为空，已启用低预算高可达候选")

        ordered = order_route(matches, intent=intent, start_location=planning_origin)
        ordered, stops, total_time, total_cost, polyline, trimmed = self._fit_route_to_time(
            ordered,
            intent=intent,
            start_location=planning_origin,
        )
        if trimmed:
            status_steps.append(f"已按 {intent.time_budget_min} 分钟预算裁剪为 {len(stops)} 站，并优先保留原任务结构")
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

    def _memory_state(self, request: ChatRequest, memory: dict[str, Any] | None) -> dict[str, Any]:
        state = {
            "prior_user_messages": [],
            "last_intent": None,
            "last_summary": None,
            "last_route_count": None,
            "last_route_places": [],
        }
        if memory:
            state.update({key: value for key, value in memory.items() if key in state and value is not None})
        if request.conversation_context:
            for line in request.conversation_context.splitlines():
                if line.startswith("历史用户需求：") and not state["prior_user_messages"]:
                    state["prior_user_messages"] = [item for item in line.split("：", 1)[1].split("；") if item]
                elif line.startswith("上一版结构化意图：") and not state["last_intent"]:
                    raw = line.split("：", 1)[1].strip()
                    try:
                        state["last_intent"] = json.loads(raw)
                    except json.JSONDecodeError:
                        pass
                elif line.startswith("上一版路线摘要：") and not state["last_summary"]:
                    state["last_summary"] = line.split("：", 1)[1].strip()
                elif line.startswith("上一版路线站点：") and not state["last_route_places"]:
                    state["last_route_places"] = [item for item in line.split("：", 1)[1].split("；") if item]
        if state["last_route_count"] is None and state["last_summary"]:
            match = re.search(r"(\d+)\s*站", str(state["last_summary"]))
            if match:
                state["last_route_count"] = int(match.group(1))
        if state["last_route_count"] is None and state["last_intent"]:
            try:
                previous = Intent.model_validate(state["last_intent"])
                state["last_route_count"] = previous.requested_stop_count
            except Exception:
                pass
        return state

    def _with_memory(self, request: ChatRequest, memory_state: dict[str, Any]) -> ChatRequest:
        context_parts: list[str] = []
        if request.conversation_context:
            context_parts.append(request.conversation_context)
        prior_user_messages = memory_state.get("prior_user_messages") or []
        if prior_user_messages:
            context_parts.append("历史用户需求：" + "；".join(prior_user_messages[-4:]))
        last_intent = memory_state.get("last_intent")
        if last_intent:
            context_parts.append("上一版结构化意图：" + json.dumps(last_intent, ensure_ascii=False))
        last_summary = memory_state.get("last_summary")
        if last_summary:
            context_parts.append("上一版路线摘要：" + str(last_summary))
        include_route_places = not (self._intent_agent._infer_districts(request.message) or any(area in request.message for area in AREA_POINTS))
        last_route_places = memory_state.get("last_route_places") or []
        if include_route_places and last_route_places:
            context_parts.append("上一版路线站点：" + "；".join(last_route_places[:4]))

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
        candidates: list[tuple[int, str, GeoPoint]] = []
        segments = []
        if "用户最新补充：" in message:
            segments.append((0, message.rsplit("用户最新补充：", 1)[1]))
        segments.append((1, message))

        for segment_priority, segment in segments:
            for area, point in AREA_POINTS.items():
                index = segment.find(area)
                if index < 0:
                    continue
                score = segment_priority * 10000 + index
                if f"从{area}" in segment or f"{area}出发" in segment:
                    score -= 5000
                if f"在{area}" in segment or f"{area}附近" in segment or f"{area}周围" in segment:
                    score -= 2500
                candidates.append((score, area, point))
        if not candidates:
            return None
        _, _, point = min(candidates, key=lambda item: item[0])
        return point

    def _rag_preferences(self, intent: Intent) -> list[str]:
        return list(dict.fromkeys([*intent.preferences, *intent.categories]))

    def _merge_intent_with_memory(self, intent: Intent, latest_message: str, memory_state: dict[str, Any]) -> Intent:
        last_intent_data = memory_state.get("last_intent")
        if not last_intent_data:
            return intent
        previous = Intent.model_validate(last_intent_data)
        latest_delta = self._intent_agent._fallback_parse(latest_message)
        explicit_budget = bool(
            re.search(r"(?:预算|人均|控制在|不超过|以内)[^\d]{0,6}(\d{2,5})|(\d{2,5})\s*(?:元|块|rmb)", latest_message, re.I)
        )
        explicit_duration = self._intent_agent._has_explicit_duration(latest_message)
        explicit_time = bool(re.search(r"(\d{1,2})(?::|点)(\d{2})?", latest_message) or any(token in latest_message for token in EVENING_TOKENS + ["下午", "上午"]))
        explicit_pace = any(token in latest_message for token in ["特种兵", "赶", "紧凑", "效率", "悠闲", "轻松", "慢节奏", "不赶"])
        latest_categories = list(dict.fromkeys(latest_delta.categories + self._intent_agent._infer_categories(latest_message)))
        latest_districts = self._intent_agent._infer_districts(latest_message)

        merged_categories = list(dict.fromkeys(previous.categories + latest_categories)) if latest_categories else previous.categories
        requested_stop_count = previous.requested_stop_count or memory_state.get("last_route_count")
        previous_stop_count = requested_stop_count or max(1, len(set(previous.categories)) or 1)
        absolute_stop_count = self._intent_agent._extract_requested_stop_count(latest_message)
        stop_delta = self._extract_stop_delta(latest_message)
        if stop_delta:
            requested_stop_count = min(5, max(previous_stop_count + stop_delta, 1))
        elif absolute_stop_count:
            requested_stop_count = absolute_stop_count
        elif len(set(merged_categories)) > len(set(previous.categories)):
            requested_stop_count = max(requested_stop_count or 0, min(len(set(merged_categories)), 5))

        merged = intent.model_copy(
            update={
                "travel_pace": latest_delta.travel_pace if explicit_pace else previous.travel_pace,
                "time_budget_min": latest_delta.time_budget_min if explicit_duration else previous.time_budget_min,
                "budget_rmb": latest_delta.budget_rmb if explicit_budget else previous.budget_rmb,
                "requested_stop_count": requested_stop_count,
                "preferences": sorted(set(previous.preferences + latest_delta.preferences)),
                "aversions": sorted(set(previous.aversions + latest_delta.aversions)),
                "categories": merged_categories,
                "districts": latest_districts if latest_districts else previous.districts,
                "start_time": latest_delta.start_time if explicit_time else previous.start_time,
            }
        )
        return merged

    def _fit_route_to_time(
        self,
        ordered,
        *,
        intent: Intent,
        start_location: GeoPoint | None,
    ):
        stops, total_time, total_cost, polyline = build_route_stops(
            ordered,
            intent=intent,
            start_location=start_location,
        )
        if total_time <= intent.time_budget_min or len(ordered) <= 1:
            return ordered, stops, total_time, total_cost, polyline, False

        requested_categories = set(intent.categories)
        best_bundle = None
        best_key = None
        for size in range(len(ordered) - 1, 0, -1):
            for indexes in combinations(range(len(ordered)), size):
                candidate_order = [ordered[index] for index in indexes]
                candidate_stops, candidate_time, candidate_cost, candidate_polyline = build_route_stops(
                    candidate_order,
                    intent=intent,
                    start_location=start_location,
                )
                if candidate_time > intent.time_budget_min:
                    continue
                coverage = len({item.poi["category"] for item in candidate_order} & requested_categories)
                score_sum = round(sum(item.score for item in candidate_order), 6)
                key = (len(candidate_order), coverage, score_sum, -candidate_time)
                if best_key is None or key > best_key:
                    best_key = key
                    best_bundle = (
                        candidate_order,
                        candidate_stops,
                        candidate_time,
                        candidate_cost,
                        candidate_polyline,
                    )
            if best_bundle is not None:
                break

        if best_bundle is not None:
            candidate_order, candidate_stops, candidate_time, candidate_cost, candidate_polyline = best_bundle
            return candidate_order, candidate_stops, candidate_time, candidate_cost, candidate_polyline, True

        while total_time > intent.time_budget_min and len(ordered) > 1:
            ordered = ordered[:-1]
            stops, total_time, total_cost, polyline = build_route_stops(
                ordered,
                intent=intent,
                start_location=start_location,
            )
        return ordered, stops, total_time, total_cost, polyline, True

    def _shape_intent_for_tasks(self, intent: Intent, latest_message: str, last_route_count: int | None) -> Intent:
        category_count = len(set(intent.categories))
        requested_stop_count = intent.requested_stop_count
        if requested_stop_count is None and category_count >= 3:
            requested_stop_count = min(category_count, 5)
        if requested_stop_count is None and last_route_count and self._extract_stop_delta(latest_message):
            requested_stop_count = min(last_route_count + self._extract_stop_delta(latest_message), 5)
        if requested_stop_count is not None and category_count:
            requested_stop_count = max(requested_stop_count, min(category_count, 5))

        time_budget_min = intent.time_budget_min
        if requested_stop_count:
            time_budget_min = max(time_budget_min, self._time_floor_for_stops(requested_stop_count, intent.travel_pace))
        if category_count >= 3:
            time_budget_min = max(time_budget_min, 240)
        if any(token in latest_message for token in DRINK_TOKENS) and category_count >= 2:
            time_budget_min = max(time_budget_min, 220)
        return intent.model_copy(
            update={
                "requested_stop_count": requested_stop_count,
                "time_budget_min": min(time_budget_min, 360),
            }
        )

    def _extract_stop_delta(self, text: str) -> int | None:
        patterns = [
            r"多(?:安排|加|来)?\s*([一二两俩三四五六七八\d]+)\s*(?:个地点|个地方|个点|站)",
            r"再(?:安排|加|来)\s*([一二两俩三四五六七八\d]+)\s*(?:个地点|个地方|个点|站)",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                value = self._intent_agent._parse_count_token(match.group(1))
                if value:
                    return value
        if any(token in text for token in ["多安排几站", "多加几站", "多几个点", "更丰富些", "再丰富一点"]):
            return 2
        return None

    def _time_floor_for_stops(self, stop_count: int, pace: str) -> int:
        per_stop = {
            "特种兵": 55,
            "适中": 68,
            "慢节奏": 82,
        }.get(pace, 68)
        return min(360, stop_count * per_stop + max(10, (stop_count - 1) * 12))

    def _ensure_category_match_coverage(
        self,
        matches,
        candidates,
        query: str,
        intent: Intent,
        preferences: list[str],
    ):
        if len(set(intent.categories)) < 2:
            return matches
        covered = {match.poi["category"] for match in matches}
        selected_ids = {match.poi["poi_id"] for match in matches}
        augmented = list(matches)
        for category in intent.categories:
            if category in covered:
                continue
            category_candidates = [poi for poi in candidates if poi["category"] == category]
            if not category_candidates:
                continue
            category_matches = self._rag.retrieve(
                query=query,
                candidates=category_candidates,
                preferences=preferences,
                aversions=intent.aversions,
                top_k=min(8, len(category_candidates)),
            )
            category_matches = sorted(
                category_matches,
                key=lambda match: (
                    0 if not intent.budget_rmb else estimated_spend_rmb(match.poi),
                    -match.score,
                ),
            )
            for match in category_matches:
                poi_id = match.poi["poi_id"]
                if poi_id in selected_ids:
                    continue
                augmented.append(match)
                selected_ids.add(poi_id)
                covered.add(category)
                break
        return sorted(augmented, key=lambda item: item.score, reverse=True)
