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


def planned_stay_minutes(poi: dict[str, Any], intent: Intent, stop_count_hint: int | None = None) -> int:
    base = stay_minutes(poi)
    target = max(1, stop_count_hint or target_stop_count(intent))
    if target <= 2 and intent.time_budget_min >= 240:
        return base

    category = str(poi.get("category") or "")
    sub_category = str(poi.get("sub_category") or "")
    travel_buffer = max(0, (target - 1) * 12)
    per_stop_budget = max(45, int((intent.time_budget_min - travel_buffer) / target))
    multipliers = {
        "餐饮": 1.0,
        "购物": 0.72,
        "娱乐": 0.95,
        "景点": 0.82,
        "文化": 0.88,
        "运动": 0.9,
    }
    floors = {
        "餐饮": 50,
        "购物": 35,
        "娱乐": 45,
        "景点": 35,
        "文化": 40,
        "运动": 40,
    }
    cap = int(round(per_stop_budget * multipliers.get(category, 0.9)))
    cap = max(floors.get(category, 35), cap)
    if category == "娱乐" and sub_category in {"夜生活", "演出"} and target >= 3:
        cap = min(cap, 70 if intent.time_budget_min >= 300 else 65)
    elif category == "购物" and target >= 3:
        cap = min(cap, 55 if intent.time_budget_min >= 300 else 50)
    elif category == "餐饮" and target >= 3:
        cap = min(cap, 80 if intent.time_budget_min >= 300 else 75)
    return min(base, cap)


def estimated_spend_rmb(poi: dict[str, Any]) -> int:
    base = int(poi.get("avg_price_rmb") or 0)
    category = str(poi.get("category") or "")
    sub_category = str(poi.get("sub_category") or "")
    if category == "购物":
        if sub_category in {"逛街", "商场", "市集"}:
            return max(0, min(60, int(round(base * 0.18))))
        if sub_category == "伴手礼":
            return max(25, min(90, int(round(base * 0.35))))
        if sub_category == "买手店":
            return max(40, min(120, int(round(base * 0.45))))
        return max(20, min(90, int(round(base * 0.28))))
    if category == "景点":
        return max(0, min(60, base))
    if category == "文化":
        return max(0, min(80, int(round(base * 0.75))))
    if category == "运动":
        return max(0, min(70, int(round(base * 0.7))))
    if category == "娱乐":
        if sub_category in {"夜生活", "演出"}:
            return max(35, min(120, int(round(base * 0.55))))
        return max(35, min(110, int(round(base * 0.56))))
    if category == "餐饮" and sub_category == "咖啡甜品":
        return max(35, min(base, int(round(base * 0.82))))
    return base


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
        severe_limit = max(50, int(intent.budget_rmb * 0.92))
        priced = [poi for poi in candidates if estimated_spend_rmb(poi) <= severe_limit]
        if priced:
            candidates = priced
            steps.append(f"按预估开销过滤后剩余 {len(candidates)} 个")
        else:
            steps.append("预算约束过紧，保留低开销优先排序而不硬剔除")

    long_limit = min(120, max(45, int(intent.time_budget_min * 0.5)))
    duration_candidates = [poi for poi in candidates if planned_stay_minutes(poi, intent) <= long_limit]
    if duration_candidates:
        candidates = duration_candidates
        steps.append(f"按停留时长过滤后剩余 {len(candidates)} 个")

    return candidates, steps


def target_stop_count(intent: Intent) -> int:
    pace_minutes = {
        "特种兵": 75,
        "适中": 95,
        "慢节奏": 120,
    }.get(intent.travel_pace, 95)
    count = max(1, min(5, int(round(intent.time_budget_min / pace_minutes + 0.1))))
    category_count = len(set(intent.categories))
    if category_count >= 2 and intent.time_budget_min >= 140:
        count = max(count, min(category_count, 4))
    if intent.requested_stop_count:
        count = max(count, min(intent.requested_stop_count, 5))
    return count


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
    elapsed = (travel_minutes(distance_km(start_location, first.poi["location"])) if start_location else 0) + planned_stay_minutes(first.poi, intent, desired_count)

    while remaining and len(ordered) < desired_count:
        previous_location = ordered[-1].poi["location"]
        covered_categories = {item.poi["category"] for item in ordered}
        missing_categories = set(intent.categories) - covered_categories
        previous_zone = _zone_key_from_poi(ordered[-1].poi)
        ranked = sorted(
            remaining,
            key=lambda item: (
                0 if item.poi["category"] in missing_categories else 1,
                0 if _zone_key(item) == previous_zone else 1,
                distance_km(previous_location, item.poi["location"]) - item.score * 0.4 + estimated_spend_rmb(item.poi) * 0.002,
                estimated_spend_rmb(item.poi),
                int(item.poi["avg_price_rmb"]),
            ),
        )
        next_item = None
        for candidate in ranked:
            leg_km = distance_km(previous_location, candidate.poi["location"])
            projected = elapsed + travel_minutes(leg_km) + planned_stay_minutes(candidate.poi, intent, desired_count)
            needs_coverage = bool(missing_categories) and candidate.poi["category"] in missing_categories
            if leg_km > max_leg_km and len(ordered) >= 1:
                continue
            if projected > time_cap and len(ordered) >= min_stop_count and not needs_coverage:
                continue
            next_item = candidate
            break
        if next_item is None:
            break
        ordered.append(next_item)
        remaining.remove(next_item)
        elapsed += travel_minutes(distance_km(previous_location, next_item.poi["location"])) + planned_stay_minutes(next_item.poi, intent, desired_count)
    return ordered


def _pick_first_stop(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> RagMatch:
    if start_location:
        return min(
            matches,
            key=lambda item: (
                _category_rank(item, intent),
                distance_km(start_location, item.poi["location"]) - item.score * 0.68 + estimated_spend_rmb(item.poi) * 0.0018,
                estimated_spend_rmb(item.poi),
            ),
        )
    center = _group_center(matches[: min(4, len(matches))])
    return min(
        matches,
        key=lambda item: (
            _category_rank(item, intent),
            distance_km(center, item.poi["location"]) - item.score * 0.58 + estimated_spend_rmb(item.poi) * 0.0018,
            estimated_spend_rmb(item.poi),
        ),
    )


def _choose_compact_pool(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> list[RagMatch]:
    pool = matches[:24]
    if intent.districts:
        district_pool = [match for match in pool if match.poi.get("district") in intent.districts]
        if district_pool:
            pool = district_pool

    desired_count = min(target_stop_count(intent), len(pool))
    zone_pool = _best_zone_pool(pool, intent, start_location)
    if zone_pool and len(zone_pool) >= desired_count:
        pool = zone_pool
    elif not intent.districts:
        district_pool = _best_district_pool(pool, intent, start_location)
        if district_pool:
            pool = district_pool

    center = start_location or _group_center(pool[: min(4, len(pool))])
    radius_km = _cluster_radius_km(intent, anchored=bool(start_location or zone_pool))
    compact = [match for match in pool if distance_km(center, match.poi["location"]) <= radius_km]
    if compact:
        pool = compact

    return sorted(
        pool,
        key=lambda item: (
            _category_rank(item, intent),
            0 if _zone_key(item) == _zone_key(pool[0]) else 1,
            distance_km(center, item.poi["location"]),
            estimated_spend_rmb(item.poi),
            -item.score,
        ),
    )[:14]


def _best_zone_pool(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> list[RagMatch]:
    groups: dict[tuple[str, str], list[RagMatch]] = defaultdict(list)
    for match in matches:
        groups[_zone_key(match)].append(match)
    if not groups:
        return []

    requested_categories = [category for category in intent.categories if category]
    needed_coverage = min(_desired_category_coverage(intent), len(set(requested_categories))) if requested_categories else 1
    ranked = sorted(
        groups.items(),
        key=lambda item: (
            _coverage_count(item[1], intent),
            _zone_value(item[1], intent, start_location),
        ),
        reverse=True,
    )
    for _, items in ranked:
        if _coverage_count(items, intent) >= needed_coverage or len(items) >= _min_stop_count(intent):
            zone = _zone_key(items[0])
            return [match for match in matches if _zone_key(match) == zone]
    return []


def _best_district_pool(matches: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> list[RagMatch]:
    groups: dict[str, list[RagMatch]] = defaultdict(list)
    for match in matches:
        groups[str(match.poi.get("district") or "")].append(match)
    if not groups:
        return []
    best_group = max(groups.values(), key=lambda items: _district_value(items, intent, start_location))
    district = best_group[0].poi.get("district")
    return [match for match in matches if match.poi.get("district") == district]


def _district_value(items: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> float:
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
    proximity = distance_km(start_location, center) if start_location else 0.0
    avg_price = sum(estimated_spend_rmb(item.poi) for item in top_items[:4]) / min(4, len(top_items))
    score_sum = sum(item.score for item in top_items[:4])
    return score_sum + coverage * 0.8 - spread * 0.18 - proximity * 0.22 - avg_price * 0.003


def _zone_value(items: list[RagMatch], intent: Intent, start_location: GeoPoint | None) -> float:
    top_items = sorted(items, key=lambda item: item.score, reverse=True)[:6]
    center = _group_center(top_items[: min(4, len(top_items))])
    spread = sum(distance_km(center, item.poi["location"]) for item in top_items) / len(top_items)
    proximity = distance_km(start_location, center) if start_location else 0.0
    avg_price = sum(estimated_spend_rmb(item.poi) for item in top_items[:4]) / min(4, len(top_items))
    score_sum = sum(item.score for item in top_items[:4])
    coverage = _coverage_count(top_items, intent)
    return score_sum + coverage * 1.0 - spread * 0.28 - proximity * 0.24 - avg_price * 0.0035


def _coverage_count(items: list[RagMatch], intent: Intent) -> int:
    categories = {item.poi["category"] for item in items}
    if intent.categories:
        return len(categories & set(intent.categories))
    return len(categories)


def _desired_category_coverage(intent: Intent) -> int:
    category_count = len(set(intent.categories))
    if intent.requested_stop_count:
        return max(1, min(category_count or 1, intent.requested_stop_count))
    return max(1, min(category_count, 3)) if category_count else 1


def _group_center(items: list[RagMatch]) -> GeoPoint:
    lat = sum(item.poi["location"]["lat"] for item in items) / len(items)
    lng = sum(item.poi["location"]["lng"] for item in items) / len(items)
    return GeoPoint(lat=lat, lng=lng)


def _zone_key(match: RagMatch) -> tuple[str, str]:
    return _zone_key_from_poi(match.poi)


def _zone_key_from_poi(poi: dict[str, Any]) -> tuple[str, str]:
    return str(poi.get("district") or ""), str(poi.get("sub_area") or "")


def _min_stop_count(intent: Intent) -> int:
    if intent.requested_stop_count and intent.requested_stop_count >= 3 and intent.time_budget_min >= 180:
        return 2
    return 2 if len(set(intent.categories)) >= 2 and intent.time_budget_min >= 140 else 1


def _cluster_radius_km(intent: Intent, *, anchored: bool) -> float:
    if intent.time_budget_min <= 180:
        return 2.8 if anchored else 3.6
    if intent.time_budget_min <= 240:
        return 3.8 if anchored else 4.8
    if intent.time_budget_min <= 360:
        return 4.8 if anchored else 6.0
    return 6.8


def _max_leg_km(intent: Intent) -> float:
    if intent.time_budget_min <= 180:
        return 2.8
    if intent.time_budget_min <= 240:
        return 4.2
    if intent.time_budget_min <= 360:
        return 5.2
    return 6.5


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
    pool = [match for match in matches[:24] if estimated_spend_rmb(match.poi) <= budget]
    if not pool:
        cheapest = min(matches[:6], key=lambda item: estimated_spend_rmb(item.poi))
        return [cheapest], 1

    max_size = min(desired_count, len(pool))
    best_combo: tuple[RagMatch, ...] | None = None
    best_value = float("-inf")
    for size in range(max_size, 0, -1):
        for combo in combinations(pool, size):
            cost = sum(estimated_spend_rmb(item.poi) for item in combo)
            if cost > budget:
                continue
            score = sum(item.score for item in combo)
            requested_coverage = len({item.poi["category"] for item in combo} & set(intent.categories)) * 0.95
            category_diversity = len({item.poi["category"] for item in combo}) * 0.08
            value = score + requested_coverage + category_diversity - cost * 0.0022
            if value > best_value:
                best_combo = combo
                best_value = value
        if best_combo is not None:
            return _sort_by_intent_category(list(best_combo), intent), len(best_combo)

    cheapest = min(pool, key=lambda item: estimated_spend_rmb(item.poi))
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
            estimated_spend_rmb(item.poi),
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
        stay = planned_stay_minutes(poi, intent, len(ordered) or None)
        estimated_spend = estimated_spend_rmb(poi)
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
                estimated_spend_rmb=estimated_spend,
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
        total_cost += estimated_spend
        clock += stay
        previous = current_location

    return stops, total_travel + total_stay, total_cost, polyline


def human_time_window(start_time: str, total_minutes: int) -> str:
    start = datetime.strptime(start_time, "%H:%M")
    end = start + timedelta(minutes=total_minutes)
    return f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')}"
