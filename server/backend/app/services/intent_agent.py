import re
from typing import Any

from app.core.config import settings
from app.core.llm_client import LLMUnavailableError, llm_client
from app.models.schemas import ChatRequest, Intent


CATEGORIES = ["餐饮", "景点", "购物", "娱乐", "文化", "运动"]
DISTRICTS = ["黄浦", "静安", "徐汇", "长宁", "普陀", "虹口", "杨浦", "浦东", "闵行", "宝山", "松江", "嘉定"]
EVENING_TOKENS = ["晚上", "今晚", "夜间", "夜晚", "下班", "晚点"]
CATEGORY_HINTS = {
    "餐饮": ["吃", "餐", "饭", "咖啡", "甜品", "夜宵", "必吃", "晚饭", "晚餐", "小吃", "小馆"],
    "景点": ["景点", "拍照", "展", "公园", "老街", "江景", "城市漫步", "散步", "夜景", "滨江"],
    "购物": ["买", "购物", "商场", "买手店", "逛店", "逛街", "街区", "市集", "伴手礼"],
    "娱乐": ["娱乐", "沉浸", "剧本", "游戏", "演出", "体验", "游玩", "live", "脱口秀", "手作", "小酌", "微醺", "酒吧", "精酿", "鸡尾酒", "喝点酒", "喝点小酒"],
    "文化": ["文化", "书店", "美术馆", "博物馆", "阅读", "展览", "影像", "人文"],
    "运动": ["运动", "跑步", "健身", "骑行", "瑜伽", "攀岩", "夜跑", "散步锻炼"],
}
AREA_DISTRICTS = {
    "人民广场": "黄浦",
    "外滩": "黄浦",
    "豫园": "黄浦",
    "新天地": "黄浦",
    "静安寺": "静安",
    "南京西路": "静安",
    "苏河湾": "静安",
    "大宁": "静安",
    "徐家汇": "徐汇",
    "衡山路": "徐汇",
    "龙华": "徐汇",
    "西岸": "徐汇",
    "中山公园": "长宁",
    "虹桥": "长宁",
    "新华路": "长宁",
    "古北": "长宁",
    "环球港": "普陀",
    "真如": "普陀",
    "苏州河普陀段": "普陀",
    "桃浦": "普陀",
    "北外滩": "虹口",
    "鲁迅公园": "虹口",
    "四川北路": "虹口",
    "曲阳": "虹口",
    "五角场": "杨浦",
    "大学路": "杨浦",
    "新江湾城": "杨浦",
    "杨浦滨江": "杨浦",
    "黄兴公园": "杨浦",
    "陆家嘴": "浦东",
    "世纪公园": "浦东",
    "金桥": "浦东",
    "张江": "浦东",
    "七宝": "闵行",
    "莘庄": "闵行",
    "虹桥商务区": "闵行",
    "颛桥": "闵行",
    "顾村": "宝山",
    "淞宝": "宝山",
    "大场": "宝山",
    "共康": "宝山",
    "松江大学城": "松江",
    "佘山": "松江",
    "泰晤士小镇": "松江",
    "泗泾": "松江",
    "嘉定新城": "嘉定",
    "南翔": "嘉定",
    "安亭": "嘉定",
    "州桥": "嘉定",
}
CHINESE_NUMBERS = {"一": 1, "二": 2, "两": 2, "俩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8}


class IntentAgent:
    async def extract(self, request: ChatRequest) -> tuple[Intent, bool]:
        prompt = self._build_prompt(request.message)
        try:
            payload = await llm_client.chat_json(
                model=settings.intent_model,
                messages=[
                    {"role": "system", "content": "你是路线规划系统的意图识别器，只返回 JSON。"},
                    {"role": "user", "content": prompt},
                ],
            )
            intent = self._coerce(payload)
            fallback_used = False
        except (LLMUnavailableError, TimeoutError, ValueError, KeyError, TypeError, re.error):
            intent = self._fallback_parse(request.message)
            fallback_used = True

        intent = self._enrich_from_text(intent, request.message)
        if request.start_time:
            intent.start_time = request.start_time
        if request.time_budget_min:
            intent.time_budget_min = request.time_budget_min
        if request.budget_rmb is not None:
            intent.budget_rmb = request.budget_rmb
        return intent, fallback_used

    def _build_prompt(self, message: str) -> str:
        return f"""
请从用户需求中提取结构化旅行意图。只输出 JSON，不要 Markdown。

字段：
- travel_pace: "特种兵" | "适中" | "慢节奏"
- time_budget_min: 整数分钟，未知时按 240
- budget_rmb: 整数或 null
- requested_stop_count: 整数或 null，表示用户明确想安排几站或多加几站后的目标站数
- preferences: 用户喜欢或明确想要的标签/体验数组
- aversions: 用户排斥的体验数组，例如排队过久、价格刺客、人多拥挤
- categories: 从 ["餐饮","景点","购物","娱乐","文化","运动"] 中选择，未知可为空数组
- districts: 从 ["黄浦","静安","徐汇","长宁","普陀","虹口","杨浦","浦东","闵行","宝山","松江","嘉定"] 中选择，未知可为空数组
- start_time: HH:MM，未知按 10:00

用户需求：{message}
""".strip()

    def _coerce(self, payload: dict[str, Any]) -> Intent:
        categories = [item for item in payload.get("categories", []) if item in CATEGORIES]
        districts = [item for item in payload.get("districts", []) if item in DISTRICTS]
        requested_stop_count = payload.get("requested_stop_count")
        if requested_stop_count is not None:
            requested_stop_count = max(1, min(int(requested_stop_count), 6))
        return Intent(
            travel_pace=str(payload.get("travel_pace") or "适中"),
            time_budget_min=int(payload.get("time_budget_min") or 240),
            budget_rmb=payload.get("budget_rmb"),
            requested_stop_count=requested_stop_count,
            preferences=[str(item) for item in payload.get("preferences", [])],
            aversions=[str(item) for item in payload.get("aversions", [])],
            categories=categories,
            districts=districts,
            start_time=str(payload.get("start_time") or "10:00"),
            raw=payload,
        )

    def _fallback_parse(self, message: str) -> Intent:
        text = message.strip()
        travel_pace = "适中"
        if any(token in text for token in ["特种兵", "赶", "紧凑", "多逛", "效率"]):
            travel_pace = "特种兵"
        if any(token in text for token in ["悠闲", "轻松", "慢", "不赶", "舒服"]):
            travel_pace = "慢节奏"

        time_budget_min = 240 if any(token in text for token in EVENING_TOKENS) else 300
        hour_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:小时|h)", text, re.I)
        minute_match = re.search(r"(\d+)\s*(?:分钟|min)", text, re.I)
        if hour_match:
            time_budget_min = int(float(hour_match.group(1)) * 60)
        elif minute_match:
            time_budget_min = int(minute_match.group(1))
        elif "半天" in text:
            time_budget_min = 240
        elif "一天" in text:
            time_budget_min = 480

        budget_rmb = None
        budget_match = re.search(
            r"(?:预算|人均|控制在|不超过|以内)[^\d]{0,6}(\d{2,5})|(\d{2,5})\s*(?:元|块|rmb)",
            text,
            re.I,
        )
        if budget_match:
            budget_rmb = int(next(group for group in budget_match.groups() if group))

        categories = self._infer_categories(text)
        districts = self._infer_districts(text)
        requested_stop_count = self._extract_requested_stop_count(text)

        preferences: list[str] = []
        aversions: list[str] = []
        phrase_map = {
            "不排队": ("少排队", "排队过久"),
            "少排队": ("少排队", "排队过久"),
            "不用排队": ("少排队", "排队过久"),
            "小众": ("小众", ""),
            "亲子": ("亲子友好", ""),
            "情侣": ("适合情侣", ""),
            "夜景": ("夜景", ""),
            "地铁": ("地铁方便", ""),
            "性价比": ("性价比高", "价格刺客"),
            "便宜": ("性价比高", "价格刺客"),
            "不贵": ("性价比高", "价格刺客"),
            "雨天": ("雨天可去", ""),
            "预约": ("需要预约", ""),
            "小酌": ("适合小酌", ""),
            "微醺": ("适合小酌", ""),
        }
        for phrase, (preference, aversion) in phrase_map.items():
            if phrase in text:
                if preference:
                    preferences.append(preference)
                if aversion and any(token in text for token in ["不", "少", "别", "避免", "讨厌", "怕"]):
                    aversions.append(aversion)

        if any(token in text for token in ["不要太多人", "人少", "避开人多", "不拥挤"]):
            aversions.append("人多拥挤")
        if any(token in text for token in ["太贵", "价格刺客", "预算有限"]):
            aversions.append("价格刺客")
        if "排" in text and "队" in text and any(token in text for token in ["不", "少", "别", "避免", "怕"]):
            preferences.append("少排队")
            aversions.append("排队过久")

        start_time = "10:00"
        time_match = re.search(r"(\d{1,2})(?::|点)(\d{2})?", text)
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2) or 0)
            if hour < 12 and any(token in text for token in EVENING_TOKENS + ["下午"]):
                hour += 12
            start_time = f"{hour:02d}:{minute:02d}"
        elif any(token in text for token in EVENING_TOKENS):
            start_time = "18:00"
        elif "下午" in text:
            start_time = "14:00"
        elif "上午" in text:
            start_time = "10:00"

        return Intent(
            travel_pace=travel_pace,
            time_budget_min=max(60, min(time_budget_min, 960)),
            budget_rmb=budget_rmb,
            requested_stop_count=requested_stop_count,
            preferences=sorted(set(preferences)),
            aversions=sorted(set(aversions)),
            categories=categories,
            districts=districts,
            start_time=start_time,
            raw={"source": "fallback_regex"},
        )

    def _infer_categories(self, text: str) -> list[str]:
        categories: list[str] = []
        for category, hints in CATEGORY_HINTS.items():
            if any(hint in text for hint in hints):
                categories.append(category)
        return categories

    def _infer_districts(self, text: str) -> list[str]:
        districts = [district for district in DISTRICTS if district in text]
        for area, district in AREA_DISTRICTS.items():
            if area in text and district not in districts:
                districts.append(district)
        return districts

    def _extract_requested_stop_count(self, text: str) -> int | None:
        absolute_patterns = [
            r"(?<!多)(?<!再)(?<!还)(?<!又)安排\s*([一二两俩三四五六七八\d]+)\s*(?:个地点|个地方|个点|站)",
            r"(?:去|逛|玩)\s*([一二两俩三四五六七八\d]+)\s*(?:个地点|个地方|个点|站)",
            r"(?:一共|总共)\s*([一二两俩三四五六七八\d]+)\s*站",
        ]
        for pattern in absolute_patterns:
            match = re.search(pattern, text)
            if match:
                value = self._parse_count_token(match.group(1))
                if value:
                    return max(1, min(value, 6))
        return None

    def _parse_count_token(self, token: str) -> int | None:
        token = token.strip()
        if not token:
            return None
        if token.isdigit():
            return int(token)
        return CHINESE_NUMBERS.get(token)

    def _has_explicit_duration(self, text: str) -> bool:
        return bool(re.search(r"\d+(?:\.\d+)?\s*(?:小时|h|分钟|min)", text, re.I) or any(token in text for token in ["半天", "一天", "只玩"]))

    def _enrich_from_text(self, intent: Intent, text: str) -> Intent:
        categories = list(dict.fromkeys(intent.categories + self._infer_categories(text)))
        districts = list(dict.fromkeys(intent.districts + self._infer_districts(text)))
        time_budget_min = int(intent.time_budget_min or 240)
        start_time = intent.start_time
        if start_time == "10:00" and any(token in text for token in EVENING_TOKENS):
            start_time = "18:00"
        if any(token in text for token in EVENING_TOKENS) and not self._has_explicit_duration(text):
            time_budget_min = min(time_budget_min, 240)
            if len(set(categories)) <= 2 and any(token in text for token in ["吃饭逛街", "吃点", "逛逛街", "附近逛逛", "晚饭后"]):
                time_budget_min = min(time_budget_min, 210)
        if len(set(categories)) >= 3:
            time_budget_min = max(time_budget_min, 240)
        requested_stop_count = intent.requested_stop_count
        if requested_stop_count is None and len(set(categories)) >= 3:
            requested_stop_count = len(set(categories))
        return intent.model_copy(
            update={
                "categories": categories,
                "districts": districts,
                "requested_stop_count": requested_stop_count,
                "time_budget_min": max(60, min(time_budget_min, 960)),
                "start_time": start_time,
            }
        )
