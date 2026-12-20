"""Unit tests for Case 5 clarification rules and field resolution."""

import pytest

from agrivibe.agents.orchestrator.clarification import (
    missing_requirements,
    MAX_CLARIFICATIONS,
)

from agrivibe.agents.orchestrator.field_resolver import (
    RegisteredField,
    resolve_field,
    load_registered_fields,
)

from tests.fakes import load_fake_fieldsat


# Test data representing registered agricultural fields.
FIELDS = [
    RegisteredField(
        id="SL-PADDY-MINNERIYA",
        name="Minneriya Paddy Fields",
        crop="paddy",
    ),
    RegisteredField(
        id="SL-PADDY-POOR",
        name="Poor-quality verification field",
        crop="paddy",
    ),
    RegisteredField(
        id="SL-PADDY-SAT-FAIL",
        name="Satellite-failure verification field",
        crop="paddy",
    ),
]


# -----------------------------------------
# Mandatory requirement tests
# -----------------------------------------

def test_knowledge_requires_no_details():

    assert missing_requirements("knowledge") == []


def test_field_state_requires_field():

    assert missing_requirements("field_state") == [
        "field_id"
    ]


def test_field_state_with_known_field():

    assert missing_requirements(
        "field_state",
        field_id="SL-PADDY-MINNERIYA",
    ) == []


def test_decision_requires_field_and_problem():

    assert missing_requirements("decision") == [
        "field_id",
        "problem",
    ]


def test_decision_with_known_field():

    assert missing_requirements(
        "decision",
        field_id="SL-PADDY-MINNERIYA",
    ) == ["problem"]


def test_decision_with_known_problem():

    assert missing_requirements(
        "decision",
        problem="Leaf blast",
    ) == ["field_id"]


def test_decision_with_complete_details():

    assert missing_requirements(
        "decision",
        field_id="SL-PADDY-MINNERIYA",
        problem="Leaf blast",
    ) == []


def test_blank_details_are_missing():

    assert missing_requirements(
        "decision",
        field_id=" ",
        problem=" ",
    ) == ["field_id", "problem"]


def test_maximum_clarification_limit():

    assert MAX_CLARIFICATIONS == 2


# -----------------------------------------
# Field resolution tests
# -----------------------------------------

@pytest.mark.parametrize(
    "reference",
    [
        "Minneriya",
        "MINNERIYA",
        "Minneriya field",
        "Minneriya paddy field",
        "My Minneriya farm",
        "Minneriya Paddy Fields",
        "SL-PADDY-MINNERIYA",
    ],
)
def test_valid_field_references(reference):

    field = resolve_field(reference, FIELDS)

    assert field is not None
    assert field.id == "SL-PADDY-MINNERIYA"


@pytest.mark.parametrize(
    "reference",
    [
        None,
        "",
        " ",
        "Colombo",
        "My field",
        "verification field",
    ],
)
def test_invalid_or_ambiguous_references(reference):

    assert resolve_field(reference, FIELDS) is None


# -----------------------------------------
# FieldSat integration test
# -----------------------------------------

@pytest.mark.anyio
async def test_load_registered_fields():

    fieldsat = await load_fake_fieldsat()

    fields = await load_registered_fields(fieldsat)

    assert len(fields) == 5

    assert any(
        field.id == "SL-PADDY-MINNERIYA"
        for field in fields
    )