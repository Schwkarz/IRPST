import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.llm_client import LLMUnavailableError, llm_client
from app.models.schemas import ChatRequest
from app.services.planner import AREA_POINTS, PlannerService
from app.services.router import distance_km


async def _force_no_llm(*args, **kwargs):
    raise LLMUnavailableError("forced fallback for deterministic regression")


def ensure(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def categories(route):
    return {stop.category for stop in route}


def max_leg(route):
    return max((stop.distance_km_from_previous for stop in route[1:]), default=0.0)


def districts(route):
    return {stop.district for stop in route if stop.district}


def max_radius_from(point_name: str, route) -> float:
    point = AREA_POINTS[point_name]
    return max((distance_km(point, stop.location) for stop in route), default=0.0)


async def run() -> None:
    llm_client.chat_json = _force_no_llm
    llm_client.chat_text = _force_no_llm
    planner = PlannerService()
    results = []

    generic = await planner.plan(ChatRequest(message="今天晚上6点后，想吃饭逛街"))
    ensure(generic.total_time_min <= 210, f"generic total_time too long: {generic.total_time_min}")
    ensure({"餐饮", "购物"}.issubset(categories(generic.route)), f"generic categories wrong: {categories(generic.route)}")
    ensure(len(districts(generic.route)) == 1, f"generic crosses districts: {districts(generic.route)}")
    ensure(max_leg(generic.route) <= 4.2, f"generic max leg too long: {max_leg(generic.route)}")
    results.append({
        "case": "generic_evening_food_shopping",
        "summary": generic.summary,
        "districts": sorted(districts(generic.route)),
        "max_leg_km": max_leg(generic.route),
        "total_time_min": generic.total_time_min,
    })

    wujiaochang = await planner.plan(ChatRequest(message="今天6点下班后，在五角场周围吃点，然后附近逛逛街"))
    ensure(wujiaochang.total_time_min <= 210, f"wujiaochang total_time too long: {wujiaochang.total_time_min}")
    ensure({"餐饮", "购物"}.issubset(categories(wujiaochang.route)), f"wujiaochang categories wrong: {categories(wujiaochang.route)}")
    ensure(districts(wujiaochang.route) == {"杨浦"}, f"wujiaochang district drift: {districts(wujiaochang.route)}")
    ensure(max_radius_from("五角场", wujiaochang.route) <= 3.8, f"wujiaochang radius too large: {max_radius_from('五角场', wujiaochang.route)}")
    memory = {
        "prior_user_messages": ["今天6点下班后，在五角场周围吃点，然后附近逛逛街"],
        "last_intent": wujiaochang.intent.model_dump(),
        "last_summary": wujiaochang.summary,
        "last_route_count": len(wujiaochang.route),
        "last_route_places": [f"{stop.district}{stop.sub_area}｜{stop.name}" for stop in wujiaochang.route],
    }
    revised = await planner.plan(ChatRequest(message="预算300"), memory=memory)
    ensure(revised.total_cost_rmb <= 300, f"revised cost too high: {revised.total_cost_rmb}")
    ensure({"餐饮", "购物"}.issubset(categories(revised.route)), f"revised categories wrong: {categories(revised.route)}")
    ensure(districts(revised.route) == {"杨浦"}, f"revised district drift: {districts(revised.route)}")
    results.append({
        "case": "wujiaochang_with_budget_memory",
        "summary": revised.summary,
        "districts": sorted(districts(revised.route)),
        "total_time_min": revised.total_time_min,
        "total_cost_rmb": revised.total_cost_rmb,
    })

    multi_turn_turns = [
        "今天晚上6点后，想吃饭逛街",
        "在杨浦区，预算人均200",
        "吃完饭还想逛逛街，喝点小酒",
        "今天赚钱了 人均预算500",
        "多安排两个地点",
    ]
    memory = None
    multi_turn_results = []
    for index, message in enumerate(multi_turn_turns, 1):
        response = await planner.plan(ChatRequest(message=message), memory=memory)
        multi_turn_results.append(response)
        memory = {
            "prior_user_messages": multi_turn_turns[:index],
            "last_intent": response.intent.model_dump(),
            "last_summary": response.summary,
            "last_route_count": len(response.route),
            "last_route_places": [f"{stop.district}{stop.sub_area}｜{stop.name}" for stop in response.route],
        }
    turn2, turn3, turn4, turn5 = multi_turn_results[1], multi_turn_results[2], multi_turn_results[3], multi_turn_results[4]
    ensure({"餐饮", "购物"}.issubset(categories(turn2.route)), f"turn2 categories wrong: {categories(turn2.route)}")
    ensure(turn2.total_cost_rmb <= 200, f"turn2 cost too high: {turn2.total_cost_rmb}")
    ensure(districts(turn2.route) == {"杨浦"}, f"turn2 district drift: {districts(turn2.route)}")
    ensure({"餐饮", "购物", "娱乐"}.issubset(categories(turn3.route)), f"turn3 categories wrong: {categories(turn3.route)}")
    ensure(len(turn3.route) >= 3, f"turn3 stop count too small: {len(turn3.route)}")
    ensure(turn4.total_cost_rmb <= 500, f"turn4 cost too high: {turn4.total_cost_rmb}")
    ensure(turn5.intent.requested_stop_count >= 5, f"turn5 requested stop count too small: {turn5.intent.requested_stop_count}")
    ensure(len(turn5.route) > len(turn4.route), f"turn5 stop count did not grow: turn4={len(turn4.route)} turn5={len(turn5.route)}")
    results.append({
        "case": "multi_turn_slot_and_constraint_merge",
        "turn2_summary": turn2.summary,
        "turn3_summary": turn3.summary,
        "turn4_summary": turn4.summary,
        "turn5_summary": turn5.summary,
        "turn5_categories": sorted(categories(turn5.route)),
        "turn5_stop_count": len(turn5.route),
    })

    songjiang = await planner.plan(ChatRequest(message="从松江大学城出发，今天晚上6点后，想吃饭逛街，只玩3小时"))
    ensure(songjiang.total_time_min <= 180, f"songjiang total_time too long: {songjiang.total_time_min}")
    ensure({"餐饮", "购物"}.issubset(categories(songjiang.route)), f"songjiang categories wrong: {categories(songjiang.route)}")
    ensure(districts(songjiang.route) == {"松江"}, f"songjiang district drift: {districts(songjiang.route)}")
    ensure(max_radius_from("松江大学城", songjiang.route) <= 4.5, f"songjiang radius too large: {max_radius_from('松江大学城', songjiang.route)}")
    results.append({
        "case": "songjiang_three_hour_evening",
        "summary": songjiang.summary,
        "districts": sorted(districts(songjiang.route)),
        "max_radius_km": round(max_radius_from("松江大学城", songjiang.route), 2),
        "total_time_min": songjiang.total_time_min,
    })

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
