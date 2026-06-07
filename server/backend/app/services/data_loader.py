import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import settings


def _candidate_paths(filename: str) -> list[Path]:
    here = Path(__file__).resolve()
    return [
        settings.data_dir / filename,
        here.parents[1] / "data" / filename,
        here.parents[4] / "generate_data" / filename,
    ]


def _load_json(filename: str) -> list[dict[str, Any]]:
    for path in _candidate_paths(filename):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    tried = ", ".join(str(path) for path in _candidate_paths(filename))
    raise FileNotFoundError(f"Cannot find {filename}. Tried: {tried}")


@lru_cache(maxsize=1)
def load_pois() -> list[dict[str, Any]]:
    return _load_json("mock_pois.json")


@lru_cache(maxsize=1)
def load_reviews() -> list[dict[str, Any]]:
    return _load_json("mock_ugcs.json")


@lru_cache(maxsize=1)
def load_profiles() -> list[dict[str, Any]]:
    return _load_json("mock_user_profiles.json")

