import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any


@dataclass
class RagMatch:
    poi: dict[str, Any]
    score: float
    reason: str
    review_highlight: str | None


class LocalRagEngine:
    def __init__(self, pois: list[dict[str, Any]], reviews: list[dict[str, Any]]) -> None:
        self.pois = pois
        self.reviews_by_poi: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for review in reviews:
            self.reviews_by_poi[review["poi_id"]].append(review)
        self._documents = {poi["poi_id"]: self._document_for(poi) for poi in pois}
        self._doc_vectors = {poi_id: Counter(self._tokenize(text)) for poi_id, text in self._documents.items()}
        self._idf = self._compute_idf(self._doc_vectors.values())

    def retrieve(
        self,
        *,
        query: str,
        candidates: list[dict[str, Any]],
        preferences: list[str],
        aversions: list[str],
        top_k: int,
    ) -> list[RagMatch]:
        query_text = " ".join([query, *preferences, *aversions])
        query_vector = Counter(self._tokenize(query_text))
        matches: list[RagMatch] = []
        for poi in candidates:
            score = self._cosine(query_vector, self._doc_vectors[poi["poi_id"]])
            score += self._tag_bonus(poi, preferences)
            score -= self._aversion_penalty(poi, aversions)
            score += self._rating_bonus(poi["poi_id"])
            highlight = self._best_review(poi["poi_id"], query_vector)
            reason = self._reason_for(poi, preferences, highlight)
            matches.append(RagMatch(poi=poi, score=round(max(score, 0.0), 4), reason=reason, review_highlight=highlight))
        matches.sort(key=lambda item: item.score, reverse=True)
        return matches[:top_k]

    def _document_for(self, poi: dict[str, Any]) -> str:
        reviews = " ".join(review["content"] for review in self.reviews_by_poi.get(poi["poi_id"], []))
        return " ".join(
            [
                poi["name"],
                poi["category"],
                str(poi.get("district", "")),
                str(poi.get("sub_area", "")),
                str(poi.get("address", "")),
                str(poi.get("transit", "")),
                poi["business_hours"],
                " ".join(poi.get("tags", [])),
                " ".join(poi.get("highlights", [])),
                reviews,
            ]
        )

    def _compute_idf(self, vectors: list[Counter[str]]) -> dict[str, float]:
        df: Counter[str] = Counter()
        for vector in vectors:
            df.update(vector.keys())
        total = max(len(vectors), 1)
        return {term: math.log((total + 1) / (count + 1)) + 1 for term, count in df.items()}

    def _tokenize(self, text: str) -> list[str]:
        normalized = text.lower()
        words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", normalized)
        chinese = "".join(re.findall(r"[\u4e00-\u9fff]", normalized))
        bigrams = [chinese[index : index + 2] for index in range(max(len(chinese) - 1, 0))]
        phrases = re.findall(r"[\u4e00-\u9fff]{2,6}", normalized)
        return words + bigrams + phrases

    def _cosine(self, query: Counter[str], document: Counter[str]) -> float:
        if not query or not document:
            return 0.0
        numerator = 0.0
        query_norm = 0.0
        doc_norm = 0.0
        terms = set(query) | set(document)
        for term in terms:
            idf = self._idf.get(term, 1.0)
            q_value = query.get(term, 0) * idf
            d_value = document.get(term, 0) * idf
            numerator += q_value * d_value
            query_norm += q_value * q_value
            doc_norm += d_value * d_value
        if query_norm == 0 or doc_norm == 0:
            return 0.0
        return numerator / math.sqrt(query_norm * doc_norm)

    def _tag_bonus(self, poi: dict[str, Any], preferences: list[str]) -> float:
        tags = set(poi.get("tags", []))
        name = poi["name"]
        bonus = 0.0
        for preference in preferences:
            if preference in tags or preference in name:
                bonus += 0.18
            elif any(part and part in " ".join(tags) for part in self._tokenize(preference)):
                bonus += 0.08
        return bonus

    def _aversion_penalty(self, poi: dict[str, Any], aversions: list[str]) -> float:
        text = self._documents[poi["poi_id"]]
        tags = set(poi.get("tags", []))
        penalty = 0.0
        for aversion in aversions:
            if aversion in tags:
                penalty += 0.32
            if aversion in text:
                penalty += 0.18
        if "排队过久" in aversions and any(token in text for token in ["排队半小时", "排队很久", "人多拥挤"]):
            penalty += 0.25
        if "价格刺客" in aversions and poi.get("avg_price_rmb", 0) >= 350:
            penalty += 0.18
        return penalty

    def _rating_bonus(self, poi_id: str) -> float:
        reviews = self.reviews_by_poi.get(poi_id, [])
        if not reviews:
            return 0.0
        avg_rating = sum(float(review["rating"]) for review in reviews) / len(reviews)
        return max(0.0, (avg_rating - 3.6) * 0.08)

    def _best_review(self, poi_id: str, query_vector: Counter[str]) -> str | None:
        reviews = self.reviews_by_poi.get(poi_id, [])
        if not reviews:
            return None
        best_review = max(
            reviews,
            key=lambda review: self._cosine(query_vector, Counter(self._tokenize(review["content"])))
            + float(review["rating"]) * 0.03,
        )
        content = best_review["content"].strip()
        return content[:90] + ("..." if len(content) > 90 else "")

    def _reason_for(self, poi: dict[str, Any], preferences: list[str], highlight: str | None) -> str:
        matched_tags = [tag for tag in poi.get("tags", []) if tag in preferences]
        if matched_tags:
            return f"匹配偏好：{'、'.join(matched_tags[:3])}"
        if highlight:
            return "UGC 评价与当前需求相近"
        return f"{poi['category']}类候选中综合评分较高"
