from pathlib import Path

import pytest

import schemas.events, schemas.expenses, schemas.itineraries, schemas.polls, schemas.users  # noqa: E401, F401
from core.config import Settings
from core.docs import TAGS
from main import app
from pydantic import BaseModel

SPEC = app.openapi()
ROUTES = [(f"{method.upper()} {path}", route) for path, methods in SPEC["paths"].items() for method, route in methods.items()]


def all_models(model=BaseModel):
    for child in model.__subclasses__():
        yield child
        yield from all_models(child)


EXAMPLES = [
    (model, example)
    for model in {m for m in all_models() if m.__module__.startswith("schemas.")}
    for example in (model.model_config.get("json_schema_extra") or {}).get("examples", [])
]


def test_every_route_has_a_written_summary_and_a_known_tag():
    known = {tag["name"] for tag in TAGS}
    for name, route in ROUTES:
        # without one, FastAPI makes it from the function name: "Get Event Details"
        assert not route["summary"].istitle(), f"{name} needs a summary"
        assert set(route["tags"]) <= known, name


def test_every_request_body_has_an_example():
    bodies = [route["requestBody"]["content"]["application/json"]["schema"] for _, route in ROUTES if "requestBody" in route]
    for body in bodies:
        name = (body.get("$ref") or body["items"]["$ref"]).rsplit("/", 1)[1]
        assert SPEC["components"]["schemas"][name].get("examples"), f"{name} needs an example"


@pytest.mark.parametrize("model, example", EXAMPLES, ids=lambda value: getattr(value, "__name__", ""))
def test_examples_are_valid(model, example):
    model.model_validate(example)


def test_env_example_can_be_copied(monkeypatch):
    """`cp .env.example .env` is the first setup step, so it has to load."""
    settings = Settings(_env_file=Path(__file__).parent.parent / ".env.example")
    assert settings.CORS_ORIGINS


def test_response_amounts_have_an_example():
    for schema, field in [("ExpenseRead", "amount"), ("ShareRead", "amount_owed"), ("BalanceRead", "balance"), ("TransferRead", "amount")]:
        assert SPEC["components"]["schemas"][schema]["properties"][field]["examples"] == ["10.00"]
