from app.models.schemas import Intent, RouteStop
from app.services.router import human_time_window


class GuideWriter:
    async def write(
        self,
        *,
        user_message: str,
        intent: Intent,
        stops: list[RouteStop],
        total_time_min: int,
        total_cost_rmb: int,
    ) -> tuple[str, str, bool]:
        if not stops:
            return (
                "抱歉，这个条件下没有找到完全匹配的地点。我建议放宽时间、预算或排队限制后再试一次。",
                "暂无可用路线",
                False,
            )

        return (
            self._structured_message(intent, stops, total_time_min, total_cost_rmb),
            self._summary(intent, stops, total_time_min, total_cost_rmb),
            False,
        )

    def _summary(self, intent: Intent, stops: list[RouteStop], total_time_min: int, total_cost_rmb: int) -> str:
        categories = "、".join(dict.fromkeys(stop.category for stop in stops))
        return (
            f"{len(stops)} 站 {categories}路线，约 {total_time_min // 60} 小时 {total_time_min % 60} 分钟，"
            f"预计人均 {total_cost_rmb} 元。"
        )

    def _structured_message(
        self,
        intent: Intent,
        stops: list[RouteStop],
        total_time_min: int,
        total_cost_rmb: int,
    ) -> str:
        areas = [stop.sub_area for stop in stops if stop.sub_area]
        area_label = "、".join(dict.fromkeys(areas[:2])) if areas else "附近"
        district_label = "、".join(dict.fromkeys(stop.district for stop in stops if stop.district)) or "当前区域"
        categories = " + ".join(dict.fromkeys(stop.category for stop in stops))
        lines = [
            "行程总结",
            f"今晚 {intent.start_time} 起，在{district_label}{area_label and '的' + area_label if area_label != '附近' else ''}安排 {len(stops)} 站 {categories} 路线，预计 {human_time_window(intent.start_time, total_time_min)} 完成，人均约 {total_cost_rmb} 元。",
            "",
        ]
        for index, stop in enumerate(stops, 1):
            lines.extend(
                [
                    f"第{index}站｜{stop.name}",
                    f"📍 {self._location_line(stop)}",
                    f"🕐 {stop.arrival_time} 开始，停留约 {stop.stay_minutes} 分钟 ｜ 建议预留 {stop.estimated_spend_rmb or stop.avg_price_rmb} 元",
                    f"推荐理由：{self._reason_line(stop)}",
                    "",
                ]
            )
        return "\n".join(lines).strip()

    def _location_line(self, stop: RouteStop) -> str:
        parts = [part for part in [stop.district, stop.sub_area, stop.address] if part]
        return " · ".join(parts) if parts else stop.name

    def _reason_line(self, stop: RouteStop) -> str:
        highlights = "、".join(stop.highlights[:2])
        tags = "、".join(stop.tags[:3])
        spend = stop.estimated_spend_rmb or stop.avg_price_rmb
        parts = [stop.reason]
        if highlights:
            parts.append(f"亮点有 {highlights}")
        if tags:
            parts.append(f"标签偏向 {tags}")
        if stop.transit:
            parts.append(f"交通上 {stop.transit}")
        if stop.review_highlight:
            parts.append(f"用户评价里提到：{stop.review_highlight}")
        parts.append(f"这站建议预留 {spend} 元。")
        return "，".join(part for part in parts if part)
