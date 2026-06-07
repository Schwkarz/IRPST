from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Sequence, TypedDict

try:
    from faker import Faker
except ImportError:
    Faker = None  # type: ignore[assignment]


Category = Literal["餐饮", "景点", "娱乐", "购物", "文化", "运动"]
TravelPace = Literal["特种兵", "适中", "慢节奏"]
Sentiment = Literal["positive", "neutral", "negative"]


class Location(TypedDict):
    lat: float
    lng: float


class DistrictConfig(TypedDict):
    bbox: tuple[float, float, float, float]
    anchors: tuple[tuple[str, float, float], ...]
    streets: tuple[str, ...]


class PoiRecord(TypedDict):
    poi_id: str
    name: str
    category: Category
    sub_category: str
    district: str
    sub_area: str
    address: str
    location: Location
    business_hours: str
    avg_price_rmb: int
    stay_time_min: int
    recommended_duration_min: int
    tags: list[str]
    highlights: list[str]
    crowd_level: int
    queue_level: int
    reservation_required: bool
    indoor: bool
    transit: str
    rating_hint: float


class UgcRecord(TypedDict):
    review_id: str
    poi_id: str
    user_id: str
    rating: float
    content: str
    visit_time: str
    sentiment: Sentiment
    tags: list[str]


class UserProfileRecord(TypedDict):
    user_id: str
    username: str
    display_name: str
    travel_pace: TravelPace
    preferred_categories: list[Category]
    preference_tags: list[str]
    aversion_tags: list[str]
    preferred_districts: list[str]
    budget_rmb: int


class CategoryConfig(TypedDict):
    business_hours: tuple[str, ...]
    price_range: tuple[int, int]
    durations: tuple[int, ...]
    sub_categories: tuple[str, ...]
    tags: tuple[str, ...]
    highlights: tuple[str, ...]
    cores: tuple[str, ...]
    suffixes: tuple[str, ...]
    indoor_probability: float


RANDOM_SEED = 20260518
POI_COUNT = 240
UGC_COUNT = 1800
USER_COUNT = 36
SHANGHAI_TZ = timezone(timedelta(hours=8))
CATEGORIES: tuple[Category, ...] = ("餐饮", "景点", "娱乐", "购物", "文化", "运动")

# Each district uses conservative central-city boxes and recognizable anchor areas.
# Validation fails if a generated coordinate leaves the district box.
DISTRICTS: dict[str, DistrictConfig] = {
    "黄浦": {"bbox": (31.205, 31.245, 121.462, 121.505), "anchors": (("人民广场", 31.2304, 121.4737), ("外滩", 31.2397, 121.4903), ("豫园", 31.2270, 121.4920), ("新天地", 31.2195, 121.4752)), "streets": ("南京东路", "福州路", "淮海中路", "中山东二路")},
    "静安": {"bbox": (31.220, 31.258, 121.425, 121.472), "anchors": (("静安寺", 31.2230, 121.4453), ("南京西路", 31.2310, 121.4550), ("苏河湾", 31.2460, 121.4650), ("大宁", 31.2550, 121.4450)), "streets": ("南京西路", "愚园路", "北京西路", "西藏北路")},
    "徐汇": {"bbox": (31.155, 31.218, 121.415, 121.475), "anchors": (("徐家汇", 31.1839, 121.4377), ("衡山路", 31.2040, 121.4465), ("龙华", 31.1730, 121.4500), ("西岸", 31.1815, 121.4680)), "streets": ("衡山路", "天钥桥路", "龙华中路", "瑞宁路")},
    "长宁": {"bbox": (31.185, 31.235, 121.360, 121.430), "anchors": (("中山公园", 31.2182, 121.4142), ("虹桥", 31.1960, 121.3820), ("新华路", 31.2050, 121.4180), ("古北", 31.1910, 121.4050)), "streets": ("愚园路", "新华路", "天山路", "虹桥路")},
    "普陀": {"bbox": (31.235, 31.292, 121.360, 121.455), "anchors": (("环球港", 31.2315, 121.4140), ("真如", 31.2520, 121.3980), ("苏州河普陀段", 31.2470, 121.4380), ("桃浦", 31.2850, 121.3850)), "streets": ("金沙江路", "曹杨路", "中山北路", "光新路")},
    "虹口": {"bbox": (31.245, 31.290, 121.470, 121.515), "anchors": (("北外滩", 31.2510, 121.4950), ("鲁迅公园", 31.2700, 121.4800), ("四川北路", 31.2600, 121.4850), ("曲阳", 31.2820, 121.4940)), "streets": ("四川北路", "东大名路", "海伦路", "曲阳路")},
    "杨浦": {"bbox": (31.258, 31.332, 121.492, 121.572), "anchors": (("五角场", 31.2989, 121.5150), ("大学路", 31.3060, 121.5070), ("杨浦滨江", 31.2680, 121.5480), ("黄兴公园", 31.2930, 121.5370), ("新江湾城", 31.3220, 121.5150)), "streets": ("大学路", "国定路", "淞沪路", "杨树浦路", "控江路")},
    "浦东": {"bbox": (31.170, 31.285, 121.500, 121.655), "anchors": (("陆家嘴", 31.2390, 121.4998), ("世纪公园", 31.2160, 121.5500), ("金桥", 31.2520, 121.5860), ("张江", 31.2040, 121.5950)), "streets": ("世纪大道", "银城中路", "芳甸路", "金科路")},
    "闵行": {"bbox": (31.020, 31.165, 121.325, 121.470), "anchors": (("七宝", 31.1560, 121.3560), ("莘庄", 31.1120, 121.3850), ("虹桥商务区", 31.1500, 121.3300), ("颛桥", 31.0700, 121.4050)), "streets": ("七莘路", "沪闵路", "申长路", "莘松路")},
    "宝山": {"bbox": (31.310, 31.410, 121.360, 121.520), "anchors": (("顾村", 31.3450, 121.3850), ("淞宝", 31.3900, 121.4950), ("大场", 31.3150, 121.4100), ("共康", 31.3250, 121.4450)), "streets": ("沪太路", "蕰川路", "水产路", "宝杨路")},
    "松江": {"bbox": (30.980, 31.120, 121.150, 121.300), "anchors": (("松江大学城", 31.0500, 121.2100), ("佘山", 31.0960, 121.1900), ("泰晤士小镇", 31.0340, 121.1960), ("泗泾", 31.1150, 121.2600)), "streets": ("文汇路", "广富林路", "人民北路", "辰花路")},
    "嘉定": {"bbox": (31.250, 31.410, 121.180, 121.340), "anchors": (("嘉定新城", 31.3300, 121.2600), ("南翔", 31.2950, 121.3150), ("安亭", 31.2900, 121.2100), ("州桥", 31.3850, 121.2500)), "streets": ("白银路", "沪宜公路", "宝安公路", "德富路")},
}

CATEGORY_CONFIG: dict[Category, CategoryConfig] = {
    "餐饮": {"business_hours": ("07:30-14:00", "10:00-21:30", "11:00-22:00", "17:00-23:30", "18:00-01:00"), "price_range": (28, 268), "durations": (40, 50, 60, 75, 90), "sub_categories": ("美食", "咖啡甜品", "夜宵", "本帮菜", "轻晚餐"), "tags": ("本帮菜", "咖啡甜品", "夜宵", "江景", "小众", "性价比高", "需要预约", "排队稳定", "适合约会", "亲子友好", "素食友好", "宠物友好", "人多拥挤", "价格刺客"), "highlights": ("招牌菜稳定", "可看江景", "出餐快", "适合聊天", "套餐划算", "深夜营业"), "cores": ("桂香里", "梧桐小馆", "沪味食社", "弄堂面馆", "江畔烤肉", "青团茶室", "海派咖啡", "蟹粉面庄", "四季砂锅", "白玉兰小馆"), "suffixes": ("", "·新店", "·江景店", "·老街店", "·旗舰店", "·社区店"), "indoor_probability": 0.92},
    "景点": {"business_hours": ("08:30-17:30", "09:00-18:00", "10:00-21:00", "全天开放"), "price_range": (0, 120), "durations": (45, 60, 75, 90, 120), "sub_categories": ("公园", "夜景", "滨江", "历史街区", "城市漫步"), "tags": ("免费", "城市漫步", "历史建筑", "夜景", "拍照出片", "亲子友好", "雨天可去", "需要预约", "人多拥挤", "低强度步行", "江边散步", "文化地标"), "highlights": ("视野开阔", "适合拍照", "步行友好", "历史感强", "夜景好看", "周边咖啡多"), "cores": ("滨江步道", "城市观景台", "艺术公园", "历史街区", "老码头展馆", "梧桐庭院", "天台花园", "海派影像馆", "亲水广场", "夜景长廊"), "suffixes": ("", "·东区", "·西岸", "·夜游线", "·城市更新点", "·慢行段"), "indoor_probability": 0.38},
    "娱乐": {"business_hours": ("10:00-22:00", "12:00-23:00", "14:00-02:00", "18:00-01:00"), "price_range": (48, 268), "durations": (50, 70, 90, 110, 130), "sub_categories": ("游玩", "沉浸体验", "演出", "手作体验", "夜生活"), "tags": ("朋友聚会", "沉浸体验", "夜生活", "适合情侣", "雨天可去", "需要预约", "互动强", "解压", "人多拥挤", "价格刺客", "新手友好", "音乐现场"), "highlights": ("互动强", "氛围热闹", "夜间可去", "适合团建", "内容新鲜", "雨天稳定"), "cores": ("沉浸剧场", "Livehouse", "桌游社", "脱口秀剧场", "密室工坊", "复古电玩馆", "爵士酒吧", "陶艺实验室", "城市攀岩馆", "光影体验馆"), "suffixes": ("", "·二店", "·夜场", "·青年空间", "·主题馆", "·实验场"), "indoor_probability": 0.96},
    "购物": {"business_hours": ("10:00-21:30", "10:00-22:00", "11:00-22:00"), "price_range": (35, 320), "durations": (45, 60, 75, 90, 120), "sub_categories": ("逛街", "商场", "买手店", "市集", "伴手礼"), "tags": ("品牌集合", "亲子友好", "地铁方便", "餐饮丰富", "室内好逛", "潮流买手店", "停车方便", "雨天可去", "人多拥挤", "价格刺客", "伴手礼", "设计感强"), "highlights": ("动线清晰", "品牌丰富", "雨天友好", "餐饮选择多", "适合买礼物", "可逛可吃"), "cores": ("生活广场", "潮流中心", "里弄市集", "买手街区", "百货公馆", "亲子商业街", "奥莱天地", "设计师集合店", "滨江商场", "社区Mall"), "suffixes": ("", "·北座", "·南区", "·城市店", "·旗舰馆", "·精选馆"), "indoor_probability": 0.98},
    "文化": {"business_hours": ("09:00-17:00", "10:00-18:00", "10:00-21:00", "13:00-22:00"), "price_range": (0, 150), "durations": (45, 60, 75, 90, 120), "sub_categories": ("展览", "书店", "美术馆", "影像空间", "人文空间"), "tags": ("展览", "书店", "建筑可看", "安静", "需要预约", "雨天可去", "亲子友好", "小众", "人文气质", "拍照出片", "讲解友好"), "highlights": ("展陈清晰", "适合慢逛", "安静好坐", "建筑有特色", "内容密度高", "适合亲子学习"), "cores": ("城市书房", "当代艺术馆", "影像中心", "建筑档案馆", "小剧场", "公共阅读馆", "设计展厅", "社区美术馆", "海派文化站", "独立书店"), "suffixes": ("", "·策展空间", "·夜间展", "·公共客厅", "·实验馆"), "indoor_probability": 0.94},
    "运动": {"business_hours": ("06:30-22:00", "08:00-22:00", "10:00-23:00", "全天开放"), "price_range": (0, 180), "durations": (40, 50, 60, 75, 90), "sub_categories": ("夜跑", "骑行", "健身", "球类", "轻运动"), "tags": ("低强度步行", "骑行友好", "亲子友好", "夜跑", "需要预约", "淋浴方便", "户外", "雨天可去", "人少", "新手友好", "江边散步"), "highlights": ("活动强度可控", "适合晨间", "路线开阔", "设备新", "休息区充足", "适合轻运动"), "cores": ("滨江跑步站", "城市瑜伽房", "攀岩馆", "综合球馆", "骑行驿站", "轻健身房", "社区运动场", "亲子运动营", "夜跑公园", "水岸健走线"), "suffixes": ("", "·晨练点", "·夜跑线", "·体验馆", "·社区店"), "indoor_probability": 0.55},
}

TRANSIT_LINES = ("地铁 2 号线", "地铁 4 号线", "地铁 8 号线", "地铁 10 号线", "地铁 12 号线", "公交接驳", "步行友好", "停车方便")
NOISY_TAGS = ("排队过久", "服务差", "环境闷", "动线复杂", "噪音大", "停车困难", "儿童设施少", "价格刺客")
PREFERENCE_TAGS = ("少排队", "江景", "小众", "性价比高", "夜景", "亲子友好", "雨天可去", "拍照出片", "安静", "地铁方便", "文化地标", "低强度步行")
OPENINGS = ("{time}去了{name}", "{time}顺路打卡{name}", "{time}和朋友到{name}", "{time}临时决定去{name}", "{time}按路线来到{name}")
VISIT_TIMES = ("工作日中午", "周五晚上", "周末下午", "雨天傍晚", "节假日前一天", "平日早些时候", "晚饭后", "午后两点")
QUEUE_TEXT: dict[Sentiment, tuple[str, ...]] = {"positive": ("排队不到10分钟，取号和入场提示都很清楚。", "几乎不用排队，工作人员会主动分流，节奏挺顺。", "排队大约一刻钟，队伍移动稳定。", "提前预约后基本不用排队，到店核销很快。"), "neutral": ("排队约20分钟，现场动线还算能接受。", "排队时间比预想长一点，大概半小时。", "入口处人流交汇，第一次来容易找错。", "取号后可以在附近逛一圈再回来。"), "negative": ("排队接近40分钟，入口提示不够醒目。", "排队时间明显偏长，现场插队提醒不及时。", "等位区座位少，带老人小孩会比较辛苦。", "排队和核销分成两段，整体效率一般。")}
SERVICE_TEXT: dict[Sentiment, tuple[str, ...]] = {"positive": ("服务很主动，会根据人数和预算给建议。", "服务响应快，临时改时间也帮忙协调。", "服务人员熟悉流程，问路线和项目差异都能讲清楚。", "态度温和，拍照时还提醒哪里光线更好。"), "neutral": ("服务态度正常，忙起来回复会慢一点。", "服务没有明显槽点，只是高峰期需要自己多问。", "流程标准化不错，不过个别环节稍显机械。", "愿意帮忙，但建议提前确认细节。"), "negative": ("服务响应偏慢，价格和规则解释不够完整。", "工作人员忙不过来，催了两次才处理预约问题。", "缺少主动提醒，容易踩小坑。", "前台和现场说法不一致，体验被拉低。")}
ENVIRONMENT_TEXT: dict[Sentiment, tuple[str, ...]] = {"positive": ("环境干净明亮，座位和通道距离合适。", "环境很有上海街区感，灯光和背景音乐舒服。", "维护得不错，动线清楚，拍照和休息都自在。", "比预期安静，空气流通好。"), "neutral": ("整体整洁，只是热门时段有点嘈杂。", "布置有特色，但空间不大。", "氛围不错，休息区还可以再加强。", "灯光偏暗，想细看内容会费眼。"), "negative": ("有设计感但偏挤，噪音明显。", "清洁度一般，角落堆物较多。", "通风普通，人多时会觉得闷。", "出口和收银区挤在一起，离场体验一般。")}
SUMMARY_TEXT: dict[Sentiment, tuple[str, ...]] = {"positive": ("整体超出预期，下次会带朋友再来。", "如果行程不想太赶，这里是很稳的停留点。", "适合放进下午到晚上的路线。"), "neutral": ("整体中规中矩，错峰会舒服很多。", "如果顺路经过，可以作为补充安排。", "期待值放平会更合适。"), "negative": ("除非特别顺路，否则会先考虑其他同类选择。", "不建议把它放进行程核心位置。", "更适合低峰期尝试。")}


def build_faker() -> Any | None:
    if Faker is None:
        return None
    Faker.seed(RANDOM_SEED)
    fake = Faker("zh_CN")
    fake.seed_instance(RANDOM_SEED)
    return fake


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def district_location(district: str, preferred_sub_area: str | None = None) -> tuple[str, Location]:
    config = DISTRICTS[district]
    lat_min, lat_max, lng_min, lng_max = config["bbox"]
    anchors = {name: (lat, lng) for name, lat, lng in config["anchors"]}
    if preferred_sub_area and preferred_sub_area in anchors:
        sub_area = preferred_sub_area
        anchor_lat, anchor_lng = anchors[sub_area]
        lat_sigma = 0.0048
        lng_sigma = 0.0056
    else:
        sub_area, anchor_lat, anchor_lng = random.choice(config["anchors"])
        lat_sigma = 0.0075
        lng_sigma = 0.0085
    lat = clamp(random.gauss(anchor_lat, lat_sigma), lat_min + 0.001, lat_max - 0.001)
    lng = clamp(random.gauss(anchor_lng, lng_sigma), lng_min + 0.001, lng_max - 0.001)
    return sub_area, {"lat": round(lat, 6), "lng": round(lng, 6)}


def make_name(category: Category, district: str, sub_area: str, index: int) -> str:
    cfg = CATEGORY_CONFIG[category]
    patterns = (
        f"{district}·{random.choice(cfg['cores'])}{random.choice(cfg['suffixes'])}",
        f"{random.choice(cfg['cores'])}{district}{random.choice(cfg['suffixes'])}",
        f"{sub_area}{random.choice(cfg['cores'])}{random.choice(cfg['suffixes'])}",
        f"{district}{sub_area}·{random.choice(cfg['cores'])}",
    )
    return random.choice(patterns) or f"{district}精选地点{index:03d}"


def make_address(district: str, sub_area: str, index: int) -> str:
    street = random.choice(DISTRICTS[district]["streets"])
    number = 20 + (index * 17 + random.randint(0, 59)) % 780
    return f"上海市{district}区{sub_area}片区{street}{number}号"


def choose_tags(category: Category, district: str) -> tuple[list[str], int, int, bool]:
    cfg = CATEGORY_CONFIG[category]
    tags = set(random.sample(list(cfg["tags"]), k=random.randint(3, 6)))
    if district in {"杨浦", "徐汇", "静安", "黄浦", "浦东"} and random.random() < 0.35:
        tags.add("地铁方便")
    queue_level = random.randint(3, 5) if "人多拥挤" in tags else random.randint(1, 4)
    crowd_level = random.randint(4, 5) if "人多拥挤" in tags else random.randint(1, 5)
    reservation_required = "需要预约" in tags or random.random() < 0.22
    if queue_level <= 2:
        tags.add("少排队")
    return sorted(tags), crowd_level, queue_level, reservation_required


def choose_sub_category_and_duration(category: Category) -> tuple[str, int]:
    cfg = CATEGORY_CONFIG[category]
    sub_category = random.choice(cfg["sub_categories"])
    duration_overrides: dict[str, tuple[int, ...]] = {
        "美食": (45, 55, 65, 75),
        "咖啡甜品": (40, 50, 60),
        "夜宵": (45, 60, 75),
        "本帮菜": (50, 60, 75, 90),
        "轻晚餐": (45, 55, 70),
        "公园": (60, 75, 90, 120),
        "夜景": (45, 60, 75),
        "滨江": (50, 70, 90),
        "历史街区": (60, 75, 90),
        "城市漫步": (60, 75, 90),
        "游玩": (60, 75, 90),
        "沉浸体验": (75, 90, 110),
        "演出": (90, 110, 130),
        "手作体验": (60, 75, 90),
        "夜生活": (60, 75, 90),
        "逛街": (45, 60, 75),
        "商场": (60, 75, 90, 120),
        "买手店": (50, 65, 80),
        "市集": (45, 60, 75),
        "伴手礼": (40, 50, 60),
        "展览": (60, 75, 90),
        "书店": (45, 60, 75),
        "美术馆": (60, 75, 90),
        "影像空间": (50, 65, 80),
        "人文空间": (50, 65, 80),
        "夜跑": (45, 60, 75),
        "骑行": (60, 75, 90),
        "健身": (45, 60, 75),
        "球类": (60, 75, 90),
        "轻运动": (40, 50, 60),
    }
    duration_choices = duration_overrides.get(sub_category, cfg["durations"])
    return sub_category, random.choice(duration_choices)


def choose_business_hours(category: Category, sub_category: str) -> str:
    cfg = CATEGORY_CONFIG[category]
    hours = list(cfg["business_hours"])
    if category == "景点" and sub_category in {"夜景", "滨江", "城市漫步", "公园"}:
        hours.extend(["17:30-22:30", "18:00-23:00", "全天开放"])
    if category == "文化" and sub_category in {"书店", "影像空间", "人文空间"}:
        hours.extend(["11:00-21:30", "13:00-22:00"])
    if category == "娱乐" and sub_category in {"夜生活", "演出"}:
        hours.extend(["18:00-01:00", "19:00-02:00"])
    if category == "餐饮" and sub_category in {"夜宵", "轻晚餐", "美食"}:
        hours.extend(["17:30-23:30", "18:00-01:00"])
    return random.choice(hours)


def anchor_names(district: str) -> list[str]:
    return [name for name, *_ in DISTRICTS[district]["anchors"]]


def extra_anchor_category(anchor_index: int) -> Category:
    return ("景点", "娱乐", "文化", "运动")[anchor_index % 4]


def plan_poi_slots(count: int = POI_COUNT) -> list[tuple[str, str, Category]]:
    slots: list[tuple[str, str, Category]] = []
    district_category_counts = {district: {category: 0 for category in CATEGORIES} for district in DISTRICTS}
    anchor_category_counts: dict[tuple[str, str], dict[Category, int]] = {
        (district, name): {category: 0 for category in CATEGORIES}
        for district, config in DISTRICTS.items()
        for name, *_ in config["anchors"]
    }
    district_totals = {district: 0 for district in DISTRICTS}
    global_counts = {category: 0 for category in CATEGORIES}

    def append_slot(district: str, sub_area: str, category: Category) -> None:
        if len(slots) >= count:
            return
        slots.append((district, sub_area, category))
        district_category_counts[district][category] += 1
        anchor_category_counts[(district, sub_area)][category] += 1
        district_totals[district] += 1
        global_counts[category] += 1

    for district, config in DISTRICTS.items():
        for anchor_index, (sub_area, _, _) in enumerate(config["anchors"]):
            append_slot(district, sub_area, "餐饮")
            append_slot(district, sub_area, "购物")
            append_slot(district, sub_area, extra_anchor_category(anchor_index))

    for district in DISTRICTS:
        anchors = anchor_names(district)
        for category in CATEGORIES:
            while district_category_counts[district][category] < 2 and len(slots) < count:
                best_sub_area = min(
                    anchors,
                    key=lambda area: (
                        anchor_category_counts[(district, area)][category],
                        sum(anchor_category_counts[(district, area)].values()),
                        anchors.index(area),
                    ),
                )
                append_slot(district, best_sub_area, category)

    target_counts = {"餐饮": 52, "购物": 52, "景点": 34, "娱乐": 34, "文化": 34, "运动": 34}
    districts = list(DISTRICTS)
    while len(slots) < count:
        category = min(
            CATEGORIES,
            key=lambda cat: (
                global_counts[cat] / target_counts[cat],
                global_counts[cat],
                CATEGORIES.index(cat),
            ),
        )
        district = min(
            districts,
            key=lambda name: (
                district_category_counts[name][category],
                district_totals[name],
                districts.index(name),
            ),
        )
        anchors = anchor_names(district)
        best_sub_area = min(
            anchors,
            key=lambda area: (
                anchor_category_counts[(district, area)][category],
                sum(anchor_category_counts[(district, area)].values()),
                anchors.index(area),
            ),
        )
        append_slot(district, best_sub_area, category)

    return slots


def generate_pois(count: int = POI_COUNT) -> list[PoiRecord]:
    pois: list[PoiRecord] = []
    used_names: set[str] = set()
    for index, (district, sub_area, category) in enumerate(plan_poi_slots(count), start=1):
        _, location = district_location(district, sub_area)
        name = make_name(category, district, sub_area, index)
        retry = 0
        while name in used_names:
            retry += 1
            name = f"{make_name(category, district, sub_area, index)}·{retry:02d}"
        used_names.add(name)
        cfg = CATEGORY_CONFIG[category]
        price_min, price_max = cfg["price_range"]
        sub_category, stay_time_min = choose_sub_category_and_duration(category)
        tags, crowd_level, queue_level, reservation_required = choose_tags(category, district)
        merged_tags = [sub_category] + [tag for tag in tags if tag != sub_category]
        tags = merged_tags[:8]
        highlights = sorted(set(random.sample(list(cfg["highlights"]), k=random.randint(2, 4))))
        rating_hint = round(clamp(random.gauss(4.1, 0.45) - (queue_level - 2) * 0.08, 2.6, 4.9), 1)
        pois.append({
            "poi_id": f"P_{index:04d}",
            "name": name,
            "category": category,
            "sub_category": sub_category,
            "district": district,
            "sub_area": sub_area,
            "address": make_address(district, sub_area, index),
            "location": location,
            "business_hours": choose_business_hours(category, sub_category),
            "avg_price_rmb": random.randint(price_min, price_max),
            "stay_time_min": stay_time_min,
            "recommended_duration_min": stay_time_min,
            "tags": tags,
            "highlights": highlights,
            "crowd_level": crowd_level,
            "queue_level": queue_level,
            "reservation_required": reservation_required,
            "indoor": random.random() < cfg["indoor_probability"],
            "transit": random.choice(TRANSIT_LINES),
            "rating_hint": rating_hint,
        })
    return pois


def random_rating(poi: PoiRecord) -> float:
    base = poi["rating_hint"] - (poi["queue_level"] - 2) * 0.05 - (poi["crowd_level"] - 3) * 0.04
    return round(clamp(random.gauss(base, 0.55), 1.0, 5.0) * 2) / 2


def sentiment_from_rating(rating: float) -> Sentiment:
    if rating >= 4.0:
        return "positive"
    if rating >= 3.0:
        return "neutral"
    return "negative"


def make_review_content(poi: PoiRecord, rating: float) -> str:
    sentiment = sentiment_from_rating(rating)
    district_sentence = f"位置确实在{poi['district']}区{poi['sub_area']}附近，导航到经纬度点位没有偏差。"
    detail = f"这类{poi['sub_category']}的特点是{random.choice(poi['highlights'])}，{random.choice(poi['tags'])}这一点比较明显。"
    pieces = [random.choice(OPENINGS).format(time=random.choice(VISIT_TIMES), name=poi["name"]) + "。", district_sentence, "排队体验：" + random.choice(QUEUE_TEXT[sentiment]), "服务方面，" + random.choice(SERVICE_TEXT[sentiment]), "环境方面，" + random.choice(ENVIRONMENT_TEXT[sentiment]), detail, random.choice(SUMMARY_TEXT[sentiment])]
    content = "".join(pieces)
    if len(content) > 220:
        content = "".join(pieces[:5] + [random.choice(SUMMARY_TEXT[sentiment])])
    return content[:240].rstrip("，。；、 ") + "。"


def random_visit_time(fake: Any | None = None) -> str:
    now = datetime.now(tz=SHANGHAI_TZ).replace(microsecond=0)
    if fake is not None:
        start = now - timedelta(days=900)
        end = now - timedelta(days=1)
        return fake.date_time_between_dates(datetime_start=start, datetime_end=end, tzinfo=SHANGHAI_TZ).replace(microsecond=0).isoformat()
    delta = timedelta(days=random.randint(1, 900), hours=random.randint(0, 23), minutes=random.randint(0, 59))
    return (now - delta).isoformat()


def generate_user_profiles(count: int = USER_COUNT) -> list[UserProfileRecord]:
    profiles: list[UserProfileRecord] = []
    paces: tuple[TravelPace, ...] = ("特种兵", "适中", "慢节奏")
    districts = list(DISTRICTS)
    for index in range(1, count + 1):
        profiles.append({"user_id": f"U_{index:03d}", "username": f"user{index:03d}", "display_name": f"体验官{index:02d}", "travel_pace": random.choice(paces), "preferred_categories": random.sample(list(CATEGORIES), k=random.randint(2, 4)), "preference_tags": random.sample(list(PREFERENCE_TAGS), k=random.randint(3, 6)), "aversion_tags": random.sample(list(NOISY_TAGS), k=random.randint(2, 4)), "preferred_districts": random.sample(districts, k=random.randint(2, 4)), "budget_rmb": random.choice((120, 180, 260, 350, 500, 800))})
    return profiles


def generate_ugcs(pois: Sequence[PoiRecord], profiles: Sequence[UserProfileRecord], count: int = UGC_COUNT, fake: Any | None = None) -> list[UgcRecord]:
    ugcs: list[UgcRecord] = []
    for index in range(1, count + 1):
        poi = random.choice(list(pois))
        profile = random.choice(list(profiles))
        rating = random_rating(poi)
        sentiment = sentiment_from_rating(rating)
        ugcs.append({"review_id": f"R_{index:05d}", "poi_id": poi["poi_id"], "user_id": profile["user_id"], "rating": rating, "content": make_review_content(poi, rating), "visit_time": random_visit_time(fake), "sentiment": sentiment, "tags": random.sample(poi["tags"], k=min(len(poi["tags"]), random.randint(2, 4)))})
    return ugcs


def haversine_km(a: Location, b: Location) -> float:
    radius = 6371.0
    lat1, lon1 = math.radians(a["lat"]), math.radians(a["lng"])
    lat2, lon2 = math.radians(b["lat"]), math.radians(b["lng"])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    value = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return radius * 2 * math.asin(math.sqrt(value))


def validate_data(pois: Sequence[PoiRecord], ugcs: Sequence[UgcRecord], user_profiles: Sequence[UserProfileRecord]) -> None:
    poi_ids = {poi["poi_id"] for poi in pois}
    if len(pois) < 150:
        raise ValueError("mock_pois.json must contain at least 150 records.")
    if len(ugcs) < 1000:
        raise ValueError("mock_ugcs.json must contain at least 1000 records.")
    if len(user_profiles) < 20:
        raise ValueError("mock_user_profiles.json must contain at least 20 records.")
    if len(poi_ids) != len(pois):
        raise ValueError("POI IDs must be unique.")
    district_counts = {district: 0 for district in DISTRICTS}
    category_counts = {category: 0 for category in CATEGORIES}
    district_category_counts = {(district, category): 0 for district in DISTRICTS for category in CATEGORIES}
    anchor_points = {
        district: {name: {"lat": lat, "lng": lng} for name, lat, lng in config["anchors"]}
        for district, config in DISTRICTS.items()
    }
    anchor_required_counts: defaultdict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"餐饮": 0, "购物": 0})
    for poi in pois:
        district = poi["district"]
        lat_min, lat_max, lng_min, lng_max = DISTRICTS[district]["bbox"]
        if not (lat_min <= poi["location"]["lat"] <= lat_max and lng_min <= poi["location"]["lng"] <= lng_max):
            raise ValueError(f"{poi['poi_id']} location is outside {district}: {poi['location']}")
        if district not in poi["name"] and poi["sub_area"] not in poi["name"]:
            raise ValueError(f"{poi['poi_id']} name does not expose district/sub-area consistency.")
        if not poi["sub_category"]:
            raise ValueError(f"{poi['poi_id']} must contain a sub-category.")
        if not (35 <= poi["stay_time_min"] <= 150):
            raise ValueError(f"{poi['poi_id']} stay_time_min out of range.")
        if not (3 <= len(poi["tags"]) <= 8):
            raise ValueError(f"{poi['poi_id']} must contain 3-8 tags.")
        if poi["sub_area"] not in anchor_points[district]:
            raise ValueError(f"{poi['poi_id']} sub-area is unknown for {district}: {poi['sub_area']}")
        if haversine_km(poi["location"], anchor_points[district][poi["sub_area"]]) > 3.5:
            raise ValueError(f"{poi['poi_id']} drifts too far away from anchor {poi['sub_area']}: {poi['location']}")
        district_counts[district] += 1
        category_counts[poi["category"]] += 1
        district_category_counts[(district, poi["category"])] += 1
        if poi["category"] in {"餐饮", "购物"}:
            anchor_required_counts[(district, poi["sub_area"])][poi["category"]] += 1
    if min(district_counts.values()) < 10:
        raise ValueError(f"Every district should have at least 10 POIs: {district_counts}")
    if min(category_counts.values()) < 30:
        raise ValueError(f"Every category should have at least 30 POIs: {category_counts}")
    if min(district_category_counts.values()) < 2:
        raise ValueError(f"Every district/category pair should have at least 2 POIs: {district_category_counts}")
    for district, config in DISTRICTS.items():
        for sub_area, *_ in config["anchors"]:
            counts = anchor_required_counts[(district, sub_area)]
            if counts["餐饮"] < 1 or counts["购物"] < 1:
                raise ValueError(f"Anchor {district}-{sub_area} must contain both dining and shopping POIs: {counts}")
    for review in ugcs:
        if review["poi_id"] not in poi_ids:
            raise ValueError(f"UGC references unknown POI: {review['review_id']}")
        if not (1.0 <= review["rating"] <= 5.0):
            raise ValueError(f"Rating out of range: {review['review_id']}")
        for keyword in ("排队", "服务", "环境"):
            if keyword not in review["content"]:
                raise ValueError(f"Review missing keyword '{keyword}': {review['review_id']}")
    yangpu_points = [poi for poi in pois if poi["district"] == "杨浦"]
    yangpu_center: Location = {"lat": 31.295, "lng": 121.525}
    if not yangpu_points or max(haversine_km(poi["location"], yangpu_center) for poi in yangpu_points) > 8.5:
        raise ValueError("Yangpu coordinates are not conservative enough.")


def write_json(path: Path, records: Sequence[object]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(records, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main() -> None:
    random.seed(RANDOM_SEED)
    fake = build_faker()
    profiles = generate_user_profiles()
    pois = generate_pois()
    ugcs = generate_ugcs(pois, profiles, fake=fake)
    validate_data(pois, ugcs, profiles)
    output_dir = Path(__file__).resolve().parent
    mirror_dir = output_dir.parent / "server" / "backend" / "app" / "data"
    for target_dir in (output_dir, mirror_dir):
        target_dir.mkdir(parents=True, exist_ok=True)
        write_json(target_dir / "mock_pois.json", pois)
        write_json(target_dir / "mock_ugcs.json", ugcs)
        write_json(target_dir / "mock_user_profiles.json", profiles)
    print(f"Generated {len(pois)} POIs -> {output_dir / 'mock_pois.json'}")
    print(f"Generated {len(ugcs)} UGC reviews -> {output_dir / 'mock_ugcs.json'}")
    print(f"Generated {len(profiles)} user profiles -> {output_dir / 'mock_user_profiles.json'}")
    print(f"Mirrored JSON into {mirror_dir}")
    print("District coverage:", {district: sum(1 for poi in pois if poi["district"] == district) for district in DISTRICTS})


if __name__ == "__main__":
    main()
