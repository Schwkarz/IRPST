from fastapi import APIRouter, Query

from app.models.schemas import Poi
from app.services.data_loader import load_pois

router = APIRouter()


@router.get("/pois", response_model=list[Poi])
async def list_pois(category: str | None = Query(default=None)) -> list[Poi]:
    pois = [Poi.model_validate(item) for item in load_pois()]
    if category:
        pois = [poi for poi in pois if poi.category == category]
    return pois

