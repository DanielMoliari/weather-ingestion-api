import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_committed_openapi_is_up_to_date() -> None:
    spec = importlib.util.spec_from_file_location("export", ROOT / "scripts" / "export_api_docs.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert (ROOT / "docs" / "openapi.json").read_text() == module.render_openapi(), (
        "rode `make api-docs` depois de mudar as rotas"
    )
