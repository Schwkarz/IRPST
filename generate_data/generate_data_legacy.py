from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Sequence, TypedDict

try:
    from faker import Faker
except ImportError:  # Faker is helpful, but the generator remains runnable without it.
    Faker = None  # type: ignore[assignment]


Category = Literal["餐饮", "景点", "娱乐", "购物"]
TravelPace = Literal["特种兵", "适中", "休闲"]
Sentiment = Literal["positive", "neutral", "negative"]


class Location(TypedDict):
    lat: float
    lng: float


class PoiRecord(TypedDict):
    poi_id: str
    name: str
    category: Category
    location: Location
    business_hours: str
    avg_price_rmb: int
    recommended_duration_min: int
    tags: list[str]


class UgcRecord(TypedDict):
    review_id: str
    poi_id: str
    rating: float
    content: str
    visit_time: str


class UserProfileRecord(TypedDict):
    user_id: str
    travel_pace: TravelPace
    preferred_categories: list[Category]
    aversion_tags: list[str]


class CategoryConfig(TypedDict):
    business_hours: tuple[str, ...]
    price_range: tuple[int, int]
    durations: tuple[int, ...]
    tags: tuple[str, ...]


RANDOM_SEED = 20260428
POI_COUNT = 60
UGC_COUNT = 240
SHANGHAI_TZ = timezone(timedelta(hours=8))

SHANGHAI_LAT_RANGE = (31.08, 31.36)
SHANGHAI_LNG_RANGE = (121.32, 121.67)

CATEGORIES: tuple[Category, ...] = ("餐饮", "景点", "娱乐", "购物")

CATEGORY_CONFIG: dict[Category, CategoryConfig] = {
    "餐饮": {
        "business_hours": ("07:30-14:00", "10:00-21:30", "11:00-22:00", "17:00-23:30"),
        "price_range": (35, 260),
        "durations": (45, 60, 75, 90),
        "tags": (
            "本帮菜",
            "网红打卡",
            "适合约会",
            "地铁方便",
            "亲子友好",
            "夜宵",
            "小众",
            "性价比高",
            "需要预约",
            "人多拥挤",
        ),
    },
    "景点": {
        "business_hours": ("08:30-17:30", "09:00-18:00", "10:00-21:00", "全天开放"),
        "price_range": (0, 180),
        "durations": (60, 90, 120, 150, 180),
        "tags": (
            "免费",
            "城市漫步",
            "适合家庭",
            "历史建筑",
            "夜景",
            "拍照出片",
            "亲子友好",
            "雨天可去",
            "人多拥挤",
            "需要预约",
        ),
    },
    "娱乐": {
        "business_hours": ("10:00-22:00", "12:00-23:00", "14:00-02:00", "18:00-01:00"),
        "price_range": (60, 320),
        "durations": (60, 90, 120, 150),
        "tags": (
            "朋友聚会",
            "沉浸体验",
            "夜生活",
            "适合情侣",
            "雨天可去",
            "需要预约",
            "互动强",
            "解压",
            "人多拥挤",
            "价格刺客",
        ),
    },
    "购物": {
        "business_hours": ("10:00-21:30", "10:00-22:00", "11:00-22:00"),
        "price_range": (80, 680),
        "durations": (60, 90, 120, 180),
        "tags": (
            "品牌集合",
            "亲子友好",
            "地铁方便",
            "餐饮丰富",
            "室内好逛",
            "潮流买手店",
            "停车方便",
            "雨天可去",
            "人多拥挤",
            "价格刺客",
        ),
    },
}

DISTRICTS = (
    "静安",
    "徐汇",
    "黄浦",
    "浦东",
    "虹口",
    "杨浦",
    "长宁",
    "普陀",
    "闵行",
    "北外滩",
    "前滩",
    "苏河湾",
    "武康路",
    "衡山路",
    "陆家嘴",
)

NAME_WORDS: dict[Category, tuple[str, ...]] = {
    "餐饮": (
        "桂香里",
        "梧桐小馆",
        "沪味食社",
        "南翔汤包铺",
        "弄堂面馆",
        "江畔烤肉",
        "青团茶室",
        "海派咖啡",
        "蟹粉面庄",
        "四季砂锅",
    ),
    "景点": (
        "滨江步道",
        "城市观景台",
        "艺术公园",
        "历史街区",
        "老码头展馆",
        "梧桐庭院",
        "天台花园",
        "海派影像馆",
        "亲水广场",
        "夜景长廊",
    ),
    "娱乐": (
        "沉浸剧场",
        "Livehouse",
        "桌游社",
        "脱口秀剧场",
        "密室工坊",
        "复古电玩馆",
        "爵士酒吧",
        "陶艺实验室",
        "城市攀岩馆",
        "光影体验馆",
    ),
    "购物": (
        "生活广场",
        "潮流中心",
        "里弄市集",
        "买手街区",
        "百货公馆",
        "亲子商业街",
        "奥莱天地",
        "设计师集合店",
        "滨江商场",
        "社区Mall",
    ),
}

NAME_SUFFIXES: dict[Category, tuple[str, ...]] = {
    "餐饮": ("", "·新店", "·江景店", "·老街店", "·旗舰店"),
    "景点": ("", "·东区", "·西岸", "·夜游线", "·城市更新点"),
    "娱乐": ("", "·二店", "·夜场", "·青年空间", "·主题馆"),
    "购物": ("", "·北座", "·南区", "·城市店", "·旗舰馆"),
}

OPENINGS = (
    "{time}去了{name}",
    "{time}顺路打卡{name}",
    "{time}和朋友到{name}",
    "{time}临时决定去{name}",
)

VISIT_TIMES = (
    "工作日中午",
    "周五晚上",
    "周末下午",
    "雨天傍晚",
    "节假日前一天",
    "平日早些时候",
    "晚饭后",
)

QUEUE_TEXT: dict[Sentiment, tuple[str, ...]] = {
    "positive": (
        "排队不到10分钟，取号和入场提示都很清楚。",
        "几乎不用排队，工作人员会主动分流，节奏挺顺。",
        "排队大约一刻钟，队伍移动稳定，没有被晾着的感觉。",
        "提前预约后基本不用排队，到店核销很快。",
    ),
    "neutral": (
        "排队约20分钟，现场动线还算能接受，但高峰期要留余量。",
        "排队时间比预想长一点，大概半小时，叫号声音不算明显。",
        "排队不算崩溃，只是入口处人流交汇，第一次来容易找错。",
        "排队需要耐心，取号后可以在附近逛一圈再回来。",
    ),
    "negative": (
        "排队接近40分钟，入口提示不够醒目，等待体验偏累。",
        "排队时间明显偏长，现场插队提醒不及时，心情被消耗不少。",
        "排队动线有些混乱，等位区座位少，带老人小孩会比较辛苦。",
        "排队和核销分成两段，工作人员解释得晚，整体效率一般。",
    ),
}

SERVICE_TEXT: dict[Sentiment, tuple[str, ...]] = {
    "positive": (
        "服务很主动，会根据人数和预算给建议，语气自然不推销。",
        "服务响应快，临时改时间也帮忙协调，细节处理让人舒服。",
        "服务人员熟悉流程，问到路线和项目差异都能讲清楚。",
        "服务态度温和，看到我们拍照还提醒哪里光线更好。",
    ),
    "neutral": (
        "服务态度正常，忙起来回复会慢一点，但基本问题都能解决。",
        "服务没有明显槽点，只是高峰期需要自己多问两句。",
        "服务标准化程度不错，不过个别环节稍显机械。",
        "服务人员愿意帮忙，但信息同步一般，建议提前确认细节。",
    ),
    "negative": (
        "服务响应偏慢，问到价格和规则时解释不够完整。",
        "服务人员明显忙不过来，催了两次才处理预约问题。",
        "服务态度谈不上差，但缺少主动提醒，容易踩小坑。",
        "服务流程有断点，前台和现场说法不一致，体验被拉低。",
    ),
}

ENVIRONMENT_TEXT: dict[Sentiment, tuple[str, ...]] = {
    "positive": (
        "环境干净明亮，座位和通道距离合适，氛围轻松不吵。",
        "环境很有上海街区感，灯光和背景音乐都控制得舒服。",
        "环境维护得不错，动线清楚，拍照和休息都比较自在。",
        "环境比预期安静，空气流通好，待久一点也不会烦躁。",
    ),
    "neutral": (
        "环境整体整洁，只是热门时段有点嘈杂，适合错峰去。",
        "环境布置有特色，但空间不大，人多时拍照需要等位置。",
        "环境还算舒服，灯光偏暗，想细看展品或菜单会费眼。",
        "环境维护正常，氛围不错，洗手间和休息区还可以再加强。",
    ),
    "negative": (
        "环境有设计感但偏挤，噪音明显，想安静聊天不太合适。",
        "环境清洁度一般，角落堆物较多，和宣传图有落差。",
        "环境灯光不错，可惜通风普通，人多时会觉得闷。",
        "环境动线不顺，出口和收银区挤在一起，离场体验一般。",
    ),
}

CATEGORY_DETAIL_TEXT: dict[Category, tuple[str, ...]] = {
    "餐饮": (
        "菜品口味稳定，招牌菜有记忆点，适合排进半日路线。",
        "分量适中，口味偏上海家常，预算敏感的话点套餐更稳。",
        "甜口和咸鲜都比较平衡，吃完再去附近散步刚好。",
        "菜单选择多，适合朋友分食，但热门菜最好早点点。",
    ),
    "景点": (
        "景观点位集中，边走边拍不费力，适合做城市漫步节点。",
        "可看的细节不少，建议留足时间，不然会有点赶。",
        "视野和历史感都在线，天气好时体验会明显加分。",
        "路线衔接方便，附近有地铁和咖啡店，做中途停留很合适。",
    ),
    "娱乐": (
        "项目互动感强，适合朋友同行，单独来会少一点气氛。",
        "节奏安排紧凑，提前了解规则会玩得更顺。",
        "内容完成度不错，作为夜间安排比单纯逛街更有记忆点。",
        "体验偏沉浸，建议预留缓冲时间，结束后别马上赶下一站。",
    ),
    "购物": (
        "品牌和餐饮组合丰富，适合和吃饭、看展一起安排。",
        "动线比较好逛，预算可高可低，窗口期活动值得留意。",
        "室内空间稳定，雨天或高温天作为路线备选很实用。",
        "店铺更新快，适合找礼物和小众单品，但周末人流明显。",
    ),
}

SUMMARY_TEXT: dict[Sentiment, tuple[str, ...]] = {
    "positive": (
        "整体超出预期，下次会愿意带外地朋友再来。",
        "如果行程不想太赶，这里是很稳的停留点。",
        "适合放进下午到晚上的路线，体验比较完整。",
    ),
    "neutral": (
        "整体算中规中矩，错峰和提前预约会舒服很多。",
        "不是必冲，但如果顺路经过，可以作为补充安排。",
        "期待值放平会更合适，优点和缺点都比较明显。",
    ),
    "negative": (
        "除非特别顺路，否则我会先考虑其他同类选择。",
        "体验没有到踩雷，但不建议把它放进行程核心位置。",
        "更适合低峰期尝试，高峰时段性价比不高。",
    ),
}


def build_faker() -> Any | None:
    if Faker is None:
        return None
    Faker.seed(RANDOM_SEED)
    fake = Faker("zh_CN")
    fake.seed_instance(RANDOM_SEED)
    return fake


def clean_text(value: str) -> str:
    value = re.sub(r"[\r\n\t]+", " ", value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[^\S ]+", "", value)
    return value.strip()


def random_location() -> Location:
    lat = random.uniform(*SHANGHAI_LAT_RANGE)
    lng = random.uniform(*SHANGHAI_LNG_RANGE)
    return {"lat": round(lat, 6), "lng": round(lng, 6)}


def make_poi_name(category: Category, index: int) -> str:
    district = random.choice(DISTRICTS)
    core = random.choice(NAME_WORDS[category])
    suffix = random.choice(NAME_SUFFIXES[category])
    patterns = (
        f"{district}{core}{suffix}",
        f"{core}{district}店{suffix}",
        f"{district}·{core}{suffix}",
    )
    name = random.choice(patterns)
    return clean_text(name) if name else f"上海精选地点{index:03d}"


def generate_pois(count: int = POI_COUNT) -> list[PoiRecord]:
    pois: list[PoiRecord] = []
    used_names: set[str] = set()

    category_cycle = [CATEGORIES[index % len(CATEGORIES)] for index in range(count)]
    random.shuffle(category_cycle)

    for index, category in enumerate(category_cycle, start=1):
        config = CATEGORY_CONFIG[category]
        name = make_poi_name(category, index)
        retry = 0
        while name in used_names:
            retry += 1
            name = f"{make_poi_name(category, index)}·{retry:02d}"
        used_names.add(name)

        price_min, price_max = config["price_range"]
        tags = random.sample(list(config["tags"]), k=random.randint(2, 4))
        poi: PoiRecord = {
            "poi_id": f"P_{index:03d}",
            "name": name,
            "category": category,
            "location": random_location(),
            "business_hours": random.choice(config["business_hours"]),
            "avg_price_rmb": random.randint(price_min, price_max),
            "recommended_duration_min": random.choice(config["durations"]),
            "tags": tags,
        }
        pois.append(poi)

    return pois


def random_rating() -> float:
    rating = random.choices(
        population=(1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0),
        weights=(2, 3, 5, 8, 14, 18, 24, 18, 8),
        k=1,
    )[0]
    return float(rating)


def sentiment_from_rating(rating: float) -> Sentiment:
    if rating >= 4.0:
        return "positive"
    if rating >= 3.0:
        return "neutral"
    return "negative"


def make_review_content(poi: PoiRecord, rating: float) -> str:
    sentiment = sentiment_from_rating(rating)
    pieces = [
        random.choice(OPENINGS).format(time=random.choice(VISIT_TIMES), name=poi["name"]) + "。",
        random.choice(QUEUE_TEXT[sentiment]),
        random.choice(SERVICE_TEXT[sentiment]),
        random.choice(ENVIRONMENT_TEXT[sentiment]),
        random.choice(CATEGORY_DETAIL_TEXT[poi["category"]]),
        random.choice(SUMMARY_TEXT[sentiment]),
    ]
    content = clean_text("".join(pieces))

    if len(content) > 150:
        content = clean_text("".join(pieces[:4] + [random.choice(SUMMARY_TEXT[sentiment])]))
    if len(content) < 50:
        content = clean_text(content + random.choice(CATEGORY_DETAIL_TEXT[poi["category"]]))
    if len(content) > 150:
        content = content[:149].rstrip("，。；、 ") + "。"
    return content


def random_visit_time(fake: Any | None = None) -> str:
    now = datetime.now(tz=SHANGHAI_TZ).replace(microsecond=0)
    if fake is not None:
        start = now - timedelta(days=730)
        end = now - timedelta(days=1)
        visit_time = fake.date_time_between_dates(
            datetime_start=start,
            datetime_end=end,
            tzinfo=SHANGHAI_TZ,
        )
        return visit_time.replace(microsecond=0).isoformat()

    delta = timedelta(
        days=random.randint(1, 730),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59),
    )
    return (now - delta).isoformat()


def generate_ugcs(
    pois: Sequence[PoiRecord],
    count: int = UGC_COUNT,
    fake: Any | None = None,
) -> list[UgcRecord]:
    ugcs: list[UgcRecord] = []
    for index in range(1, count + 1):
        poi = random.choice(list(pois))
        rating = random_rating()
        review: UgcRecord = {
            "review_id": f"R_{index:04d}",
            "poi_id": poi["poi_id"],
            "rating": rating,
            "content": make_review_content(poi, rating),
            "visit_time": random_visit_time(fake),
        }
        ugcs.append(review)
    return ugcs


def generate_user_profiles() -> list[UserProfileRecord]:
    return [
        {
            "user_id": "U_001",
            "travel_pace": "特种兵",
            "preferred_categories": ["景点", "餐饮", "娱乐"],
            "aversion_tags": ["排队过久", "动线复杂", "低密度信息"],
        },
        {
            "user_id": "U_002",
            "travel_pace": "适中",
            "preferred_categories": ["餐饮", "购物"],
            "aversion_tags": ["价格刺客", "服务差", "交通不便"],
        },
        {
            "user_id": "U_003",
            "travel_pace": "休闲",
            "preferred_categories": ["景点", "餐饮"],
            "aversion_tags": ["人多拥挤", "噪音大", "需要长时间步行"],
        },
        {
            "user_id": "U_004",
            "travel_pace": "适中",
            "preferred_categories": ["娱乐", "餐饮", "购物"],
            "aversion_tags": ["无预约名额", "体验同质化", "环境闷"],
        },
        {
            "user_id": "U_005",
            "travel_pace": "休闲",
            "preferred_categories": ["购物", "景点"],
            "aversion_tags": ["停车困难", "儿童设施少", "休息区不足"],
        },
    ]


def validate_data(
    pois: Sequence[PoiRecord],
    ugcs: Sequence[UgcRecord],
    user_profiles: Sequence[UserProfileRecord],
) -> None:
    poi_ids = {poi["poi_id"] for poi in pois}
    if len(pois) < 50:
        raise ValueError("mock_pois.json must contain at least 50 records.")
    if len(ugcs) < 200:
        raise ValueError("mock_ugcs.json must contain at least 200 records.")
    if len(user_profiles) != 5:
        raise ValueError("mock_user_profiles.json must contain exactly 5 records.")
    if len(poi_ids) != len(pois):
        raise ValueError("POI IDs must be unique.")

    for poi in pois:
        if not (SHANGHAI_LAT_RANGE[0] <= poi["location"]["lat"] <= SHANGHAI_LAT_RANGE[1]):
            raise ValueError(f"Latitude out of Shanghai range: {poi['poi_id']}")
        if not (SHANGHAI_LNG_RANGE[0] <= poi["location"]["lng"] <= SHANGHAI_LNG_RANGE[1]):
            raise ValueError(f"Longitude out of Shanghai range: {poi['poi_id']}")
        if not (2 <= len(poi["tags"]) <= 4):
            raise ValueError(f"POI tags must contain 2-4 items: {poi['poi_id']}")

    for review in ugcs:
        content = review["content"]
        if review["poi_id"] not in poi_ids:
            raise ValueError(f"UGC references unknown POI: {review['review_id']}")
        if not (1.0 <= review["rating"] <= 5.0):
            raise ValueError(f"Rating out of range: {review['review_id']}")
        if not (50 <= len(content) <= 150):
            raise ValueError(f"Review length out of range: {review['review_id']}")
        for keyword in ("排队", "服务", "环境"):
            if keyword not in content:
                raise ValueError(f"Review missing keyword '{keyword}': {review['review_id']}")


def write_json(path: Path, records: Sequence[object]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(records, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main() -> None:
    random.seed(RANDOM_SEED)
    fake = build_faker()

    pois = generate_pois()
    ugcs = generate_ugcs(pois, fake=fake)
    user_profiles = generate_user_profiles()
    validate_data(pois, ugcs, user_profiles)

    output_dir = Path(__file__).resolve().parent
    write_json(output_dir / "mock_pois.json", pois)
    write_json(output_dir / "mock_ugcs.json", ugcs)
    write_json(output_dir / "mock_user_profiles.json", user_profiles)

    print(f"Generated {len(pois)} POIs -> {output_dir / 'mock_pois.json'}")
    print(f"Generated {len(ugcs)} UGC reviews -> {output_dir / 'mock_ugcs.json'}")
    print(f"Generated {len(user_profiles)} user profiles -> {output_dir / 'mock_user_profiles.json'}")


if __name__ == "__main__":
    main()
