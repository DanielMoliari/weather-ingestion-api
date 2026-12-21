import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = FIXTURES / "samples"
RECORDED = FIXTURES / "openweather"
ENDPOINTS = tuple(sorted(p.stem for p in SAMPLES.glob("*.json")))


def load_sample(name: str) -> Any:
    return json.loads((SAMPLES / f"{name}.json").read_text())


def load_recorded(name: str) -> Any:
    return json.loads((RECORDED / f"{name}.json").read_text())
