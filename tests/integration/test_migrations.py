import pytest
from alembic import command
from alembic.script import ScriptDirectory

from tests.integration.conftest import alembic_config

pytestmark = pytest.mark.integration


def test_models_and_migrations_agree(migrated: None) -> None:
    command.check(alembic_config())


def test_single_head() -> None:
    script = ScriptDirectory.from_config(alembic_config())

    assert len(script.get_heads()) == 1
