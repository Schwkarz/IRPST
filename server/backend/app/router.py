import math
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

from app.models.schemas import GeoPoint, Intent, RouteStop
from app.services.rag_engine import RagMatch


def parse_clock(value: str) -> int:
    hour, minute = value.split(":", 1)
    return int(hour) * 60 + int(minute)


def format_clock(minutes: int) -> str:
    minutes = minutes % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def is_open_at(business_hours: str, clock_minutes: int) -> bool:
    if business_hours == "全天开放":
        return True
    try:
        start_raw, end_raw = business_hours.split("-", 1)
        start = parse_clock(start_raw)
        end = parse_clock(end_raw)
    except ValueError:
        return True
    if start <= end:
        return start <= clock_minutes <= end
    return clock_minutes >= start or clock_minutes <= end


def stay_minutes(poi: dict[str, Any]) -> int:
    return int(poi.get("stay_time_min") or poi["recommended_duration_min"])


def filter_pois(pois: list[dict[str, Any]], intent: Intent) -> tuple[list[dict[str, Any]], list[str]]:
    steps: list[str] = []
    start_minutes = parse_clock(intent.start_time)
    candidates = pois
    if intent.categories:
        candidates = [poi for poi in candidates if poi["category"] in intent.categories]
        steps.append(f"按品类保留 {len(candidates)} 个候选地点")

    if intent.districts:
        district_candidates = [poi for poi in candidates if poi.get("district") in intent.districts]
        if district_candidates:
            candidates = district_candidates
            steps.append(f"按区域 {', '.join(intent.districts)} 过滤后剩余 {len(candidates)} 个地点")
        else:
            steps.append("指定区域没有完全匹配，保留原候选继续按语义排序")

    open_candidates = [poi for poi in candidates if is_open_at(poi["business_hours"], start_minutes)]
    if open_candidates:
        candidates = open_candidates
        steps.append(f"按 {intent.start_time} 营业状态过滤后剩余 {len(candidates)} 个地点")
    else:
        steps.append("当前时间没有完全营业匹配，放宽营业时间限制")

    if intent.budget_rmb:
        severe_limit = max(80, intent.budget_rmb)
        priced = [poi for poi in candidates if poi["avg_price_rmb"] <= severe_limit]
        if priced:
            candidates = priced
            steps.append(f"剔除明显超出预算的地点后剩余 {len(candidates)} 个")
        else:
            steps.append("预算约束过紧，保留低价优先排序而不硬剔除")

    long_limit = min(120, max(45, int(intent.time_budget_min * 0.5)))
    duration_candidates = [poi for poi in candidates if stay_minutes(poi) <= long_limit]
    if duration_candidates:
        candidates = duration_candidates
        steps.append(f"按停留时长过滤后剩余 {len(candidates)} 个")

    return candidates, steps


def target_stop_count(intent: Intent) -> int:
    pace_minutes = {
        "特种兵": 85,
        "适中": 120,
        "慢节奏": 150,
    }.get(intent.travel_pace, 120)
    return max(1, min(4, max(1, intent.time_budget_min // pace_minutes)))


def distance_km(a: GeoPoint | dict[str, float], b: GeoPoint | dict[str, float]) -> float:
    a_lat = a.lat if isinstance(a, GeoPoint) else a["lat"]
    a_lng = a.lng if isinstance(a, GeoPoint) else a["lng"]
    b_lat = b.lat if isinstance(b, GeoPoint) else b["lat"]
    b_lng = b.lng if isinstance(b, GeoPoint) else b["lng"]
    lat_km = abs(a_lat - b_lat) * 111.0
    lng_km = abs(a_lng - b_lng) * 111.0 * math.cos(math.radians((a_lat + b_lat) / 2))
    return lat_km + lng_km


def travel_minutes(km: float) -> int:
    return max(6, int(round((km / 16.0) * 60)))


def order_route(
    matches: list[RagMatch],
    *,
    intent: Intent,
    start_location: GeoPoint | None,
) -> list[RagMatch]:
    if not matches:
        return []

    pool = _choose_compact_pool(matches, intent, start_location)
    desired_count = min(target_stop_count(intent), len(pool))
    remaining, desired_count = _budget_limited_pool(pool, intent, desired_count)
    if not remaining:
        return []

    ordered: list[RagMatch] = []
    min_stop_count = _min_stop_count(intent)
    time_cap = max(60, intent.time_budget_min)
    max_leg_km = _max_leg_km(intent)

    first = _pick_first_stop(remaining, intent, start_location)
    ordered.append(first)
    remaining.remove(first)
    elapsed = (travel_minutes(distance_km(start_location, first.poi["location"])) if start_location else 0) + stay_minutes(first.poi)

    while remaining and len(ordered) < desired_count:
        previous_location = ordered[-1].poi["location"]
        ranked = sorted(
            remaining,
            key=lambda item: (
                distance_km(previous_location, item.poi["location"]) - item.score * 0.45 + int(item.poi["avg_price_rmb"]) * 0.0015,
                int(item.poi["avg_price_rmb"]),
            ),
        )
        next_item = None
        for candidate in ranked:
            leg_km = distance_km(previous_location, candidate.poi["location"])
            projected = elapsed + travel_minutes(leg_km) + stay_minutes(candidate.poi)
            if leg_km > max_leg_km and len(ordered) >= 1:
                continue
            if projected > time_cap and len(ordered) >= min_stop_count:
                continue
            next_item = candidate
            break
        if next_item is None:
            break
        ordered.append(next_item)
        remaining.remove(next_item)
        elapsed += travel_minutes(distance_km(previous_location, next_item.poi["location"])) + stay_minutes(next_item.poi)
    return ordered


def _pick_first_stop(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> RagMatch:
    if start_location:
        return min(
            matches,
            key=lambda item: distance_km(start_location, item.poi["location"]) - item.score * 0.65 + int(item.poi["avg_price_rmb"]) * 0.0012,
        )
    center = _group_center(matches[: min(4, len(matches))])
    return min(
        matches,
        key=lambda item: distance_km(center, item.poi["location"]) - item.score * 0.55 + int(item.poi["avg_price_rmb"]) * 0.0012,
    )


def _choose_compact_pool(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> list[RagMatch]:
    pool = matches[:24]
    if intent.districts:
        district_pool = [match for match in pool if match.poi.get("district") in intent.districts]
        if district_pool:
            pool = district_pool
    else:
        groups: dict[str, list[RagMatch]] = defaultdict(list)
        for match in pool:
            district = str(match.poi.get("district") or "")
            groups[district].append(match)
        if groups:
            best_group = max(groups.values(), key=lambda items: _district_value(items, intent))
            best_district = best_group[0].poi.get("district")
            pool = [match for match in pool if match.poi.get("district") == best_district]

    center = start_location or _group_center(pool[: min(4, len(pool))])
    radius_km = _cluster_radius_km(intent)
    compact = [match for match in pool if distance_km(center, match.poi["location"]) <= radius_km]
    if compact:
        pool = compact

    return sorted(
        pool,
        key=lambda item: (
            distance_km(center, item.poi["location"]),
            _category_rank(item, intent),
            int(item.poi["avg_price_rmb"]),
            -item.score,
        ),
    )[:12]


def _district_value(items: list[RagMatch], intent: Intent) -> float:
    top_items = sorted(items, key=lambda item: item.score, reverse=True)[:8]
    if not top_items:
        return float("-inf")
    center = _group_center(top_items[: min(4, len(top_items))])
    spread = sum(distance_km(center, item.poi["location"]) for item in top_items) / len(top_items)
    requested = set(intent.categories)
    if requested:
        coverage = len({item.poi["category"] for item in top_items} & requested)
    else:
        coverage = len({item.poi["category"] for item in top_items})
    avg_price = sum(int(item.poi["avg_price_rmb"]) for item in top_items[:4]) / min(4, len(top_items))
    score_sum = sum(item.score for item in top_items[:4])
    return score_sum + coverage * 0.75 - spread * 0.18 - avg_price * 0.0012


def _group_center(items: list[RagMatch]) -> GeoPoint:
    lat = sum(item.poi["location"]["lat"] for item in items) / len(items)
    lng = sum(item.poi["location"]["lng"] for item in items) / len(items)
    return GeoPoint(lat=lat, lng=lng)


def _min_stop_count(intent: Intent) -> int:
    return 2 if len(set(intent.categories)) >= 2 and intent.time_budget_min >= 140 else 1


def _cluster_radius_km(intent: Intent) -> float:
    if intent.time_budget_min <= 180:
        return 4.0
    if intent.time_budget_min <= 240:
        return 5.5
    if intent.time_budget_min <= 360:
        return 7.0
    return 8.5


def _max_leg_km(intent: Intent) -> float:
    if intent.time_budget_min <= 180:
        return 3.8
    if intent.time_budget_min <= 240:
        return 5.0
    if intent.time_budget_min <= 360:
        return 6.5
    return 8.0


def _category_rank(item: RagMatch, intent: Intent) -> int:
    order = {category: index for index, category in enumerate(intent.categories)}
    return order.get(item.poi["category"], len(order))


def _budget_limited_pool(
    matches: list[RagMatch],
    intent: Intent,
    desired_count: int,
) -> tuple[list[RagMatch], int]:
    if not intent.budget_rmb:
        pool = matches[: max(desired_count + 4, desired_count)]
        return _category_balanced_pool(pool, intent, desired_count), desired_count

    budget = intent.budget_rmb
    pool = [match for match in matches[:20] if int(match.poi["avg_price_rmb"]) <= budget]
    if not pool:
        return matches[:1], 1

    max_size = min(desired_count, len(pool))
    best_combo: tuple[RagMatch, ...] | None = None
    best_value = float("-inf")
    for size in range(max_size, 0, -1):
        for combo in combinations(pool, size):
            cost = sum(int(item.poi["avg_price_rmb"]) for item in combo)
            if cost > budget:
                continue
            score = sum(item.score for item in combo)
            requested_coverage = len({item.poi["category"] for item in combo} & set(intent.categories)) * 0.85
            category_diversity = len({item.poi["category"] for item in combo}) * 0.06
            value = score + requested_coverage + category_diversity - cost * 0.0005
            if value > best_value:
                best_combo = combo
                best_value = value
        if best_combo is not None:
            return _sort_by_intent_category(list(best_combo), intent), len(best_combo)

    cheapest = min(pool, key=lambda item: int(item.poi["avg_price_rmb"]))
    return [cheapest], 1


def _category_balanced_pool(matches: list[RagMatch], intent: Intent, desired_count: int) -> list[RagMatch]:
    selected: list[RagMatch] = []
    selected_ids: set[str] = set()
    for category in intent.categories:
        category_match = next((match for match in matches if match.poi["category"] == category and match.poi["poi_id"] not in selected_ids), None)
        if category_match:
            selected.append(category_match)
            selected_ids.add(category_match.poi["poi_id"])
        if len(selected) >= desired_count:
            return _sort_by_intent_category(selected, intent)

    for match in matches:
        if match.poi["poi_id"] in selected_ids:
            continue
        selected.append(match)
        selected_ids.add(match.poi["poi_id"])
        if len(selected) >= desired_count:
            break
    return _sort_by_intent_category(selected, intent)


def _sort_by_intent_category(matches: list[RagMatch], intent: Intent) -> list[RagMatch]:
    category_order = {category: index for index, category in enumerate(intent.categories)}
    return sorted(
        matches,
        key=lambda item: (
            category_order.get(item.poi["category"], len(category_order)),
            int(item.poi["avg_price_rmb"]),
            -item.score,
        ),
    )


def build_route_stops(
    ordered: list[RagMatch],
    *,
    intent: Intent,
    start_location: GeoPoint | None,
) -> tuple[list[RouteStop], int, int, list[GeoPoint]]:
    clock = parse_clock(intent.start_time)
    total_travel = 0
    total_stay = 0
    total_cost = 0
    stops: list[RouteStop] = []
    polyline: list[GeoPoint] = []
    previous = start_location

    if start_location:
        polyline.append(start_location)

    for index, match in enumerate(ordered):
        poi = match.poi
        current_location = GeoPoint.model_validate(poi["location"])
        dist = 0.0 if previous is None else distance_km(previous, poi["location"])
        travel = 0 if index == 0 and previous is None else travel_minutes(dist)
        clock += travel
        stay = stay_minutes(poi)
        stops.append(
            RouteStop(
                poi_id=poi["poi_id"],
                name=poi["name"],
                category=poi["category"],
                sub_category=poi.get("sub_category"),
                district=poi.get("district"),
                sub_area=poi.get("sub_area"),
                address=poi.get("address"),
                location=current_location,
                arrival_time=format_clock(clock),
                stay_minutes=stay,
                travel_minutes_from_previous=travel,
                distance_km_from_previous=round(dist, 2),
                avg_price_rmb=int(poi["avg_price_rmb"]),
                business_hours=poi["business_hours"],
                tags=list(poi.get("tags", [])),
                highlights=list(poi.get("highlights", [])),
                queue_level=poi.get("queue_level"),
                crowd_level=poi.get("crowd_level"),
                transit=poi.get("transit"),
                match_score=match.score,
                reason=match.reason,
                review_highlight=match.review_highlight,
            )
        )
        polyline.append(current_location)
        total_travel += travel
        total_stay += stay
        total_cost += int(poi["avg_price_rmb"])
        clock += stay
        previous = current_location

    return stops, total_travel + total_stay, total_cost, polyline


def human_time_window(start_time: str, total_minutes: int) -> str:
    start = datetime.strptime(start_time, "%H:%M")
    end = start + timedelta(minutes=total_minutes)
    return f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')}"
