import json
from pathlib import Path
from typing import Any

from weather_api.app import create_app
from weather_api.config import Settings

DOCS = Path(__file__).resolve().parents[1] / "docs"


def render_openapi() -> str:
    app = create_app(Settings(log_format="text", log_level="ERROR"))
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    openapi = render_openapi()
    (DOCS / "openapi.json").write_text(openapi)
    spec = json.loads(openapi)

    bodies: dict[tuple[str, str], dict[str, Any]] = {
        ("post", "/api/v1/locations"): {"city": "São Paulo,BR"},
        ("post", "/api/v1/ingestions"): {},
        ("post", "/api/v1/locations/{location_id}/air-quality/backfill"): {"days": 7},
    }
    queries = {
        "/api/v1/geocoding/direct": [("q", "Curitiba,BR"), ("limit", "5")],
        "/api/v1/geocoding/reverse": [("lat", "-23.5505"), ("lon", "-46.6333")],
        "/api/v1/geocoding/zip": [("zip_code", "01310"), ("country", "BR")],
        "/api/v1/locations/{location_id}/weather": [("limit", "100")],
        "/api/v1/locations/{location_id}/weather/daily": [("start_date", ""), ("end_date", "")],
    }
    folders: dict[str, list[dict[str, Any]]] = {}
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            tag = op["tags"][0]
            raw_path = path.replace("{location_id}", "{{locationId}}").replace(
                "{run_id}", "{{runId}}"
            )
            q = queries.get(path, [])
            url: dict[str, Any] = {
                "raw": "{{baseUrl}}"
                + raw_path
                + ("?" + "&".join(f"{k}={v}" for k, v in q) if q else ""),
                "host": ["{{baseUrl}}"],
                "path": raw_path.strip("/").split("/"),
            }
            if q:
                url["query"] = [{"key": k, "value": v, "disabled": v == ""} for k, v in q]
            item: dict[str, Any] = {
                "name": op["summary"],
                "request": {"method": method.upper(), "header": [], "url": url},
            }
            if (method, path) in bodies:
                item["request"]["header"].append(
                    {"key": "Content-Type", "value": "application/json"}
                )
                item["request"]["body"] = {
                    "mode": "raw",
                    "raw": json.dumps(bodies[(method, path)], ensure_ascii=False, indent=2),
                }
            if method in ("post", "delete"):
                item["request"]["auth"] = {
                    "type": "bearer",
                    "bearer": [{"key": "token", "value": "{{adminToken}}", "type": "string"}],
                }
            folders.setdefault(tag, []).append(item)

    collection = {
        "info": {
            "name": "Weather Ingestion API",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "baseUrl", "value": "http://localhost:8000"},
            {"key": "adminToken", "value": ""},
            {"key": "locationId", "value": "1"},
            {"key": "runId", "value": "1"},
        ],
        "item": [{"name": name, "item": items} for name, items in folders.items()],
    }
    (DOCS / "postman_collection.json").write_text(
        json.dumps(collection, ensure_ascii=False, indent=2) + "\n"
    )
    print(sum(len(v) for v in folders.values()), "requisições;", list(folders))


if __name__ == "__main__":
    main()
