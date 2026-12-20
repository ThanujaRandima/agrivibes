"""Integration tests for the Case 5 clarification workflow."""

import pytest

from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from agrivibe.agents.orchestrator.clarification import (
    QuestionAnalysis,
)

from agrivibe.agents.orchestrator.clarification_middleware import (
    ClarificationMiddleware,
)

from agrivibe.agents.orchestrator.memory import (
    AgriVibeState,
    FarmerContext,
)

from agrivibe.service.chatting import ChatService

from tests.fakes import (
    ScriptedChatModel,
    load_fake_fieldsat,
)


class FakeAnalyser:
    """Returns predictable analysis results without an API call."""

    def __init__(self, results):
        self.results = iter(results)
        self.received = []

    async def analyse(
        self,
        message,
        saved_field=None,
        pending=None,
        config=None,
    ):

        # Record the information received by the analyser.
        self.received.append({
            "message": message,
            "saved_field": saved_field,
            "pending": pending,
        })

        result = next(self.results)

        # Simulate an analyser failure when required.
        if isinstance(result, Exception):
            raise result

        return result


async def build_test_service(results):
    """Creates an isolated chat service for testing the gate."""

    fieldsat = await load_fake_fieldsat()

    analyser = FakeAnalyser(results)

    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="Normal workflow completed."
            )
        ]
    )

    store = InMemoryStore()

    agent = create_agent(
        model=model,
        tools=[],
        middleware=[
            ClarificationMiddleware(
                analyser,
                fieldsat,
            )
        ],
        state_schema=AgriVibeState,
        context_schema=FarmerContext,
        checkpointer=InMemorySaver(),
        store=store,
    )

    service = ChatService(agent)

    return service, model, analyser, store


# -----------------------------------------
# Test 1: Complete clarification workflow
# -----------------------------------------

@pytest.mark.anyio
async def test_complete_clarification_workflow():

    service, model, analyser, _ = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="SL-PADDY-MINNERIYA",
            problem="Leaf blast",
        ),
    ])

    first = await service.chat(
        "Should I spray?",
        "farmer-001",
    )

    assert first.status == "needs_clarification"
    assert first.answer == "Which field is this about?"
    assert first.tools_called == []
    assert model.calls == 0

    second = await service.chat(
        "Minneriya",
        "farmer-001",
        first.thread_id,
    )

    assert second.status == "needs_clarification"
    assert second.answer == (
        "What problem are you experiencing with your crop?"
    )
    assert second.tools_called == []
    assert model.calls == 0

    third = await service.chat(
        "Leaf blast",
        "farmer-001",
        first.thread_id,
    )

    assert third.status == "answered"
    assert model.calls == 1

    assert third.requirements["field_id"] == (
        "SL-PADDY-MINNERIYA"
    )

    assert third.requirements["problem"] == "Leaf blast"

    assert first.thread_id == second.thread_id
    assert second.thread_id == third.thread_id

    # Verify that the original question was preserved.
    pending = analyser.received[2]["pending"]

    assert pending["original_question"] == "Should I spray?"
    assert pending["field_id"] == "SL-PADDY-MINNERIYA"


# -----------------------------------------
# Test 2: Maximum two clarification questions
# -----------------------------------------

@pytest.mark.anyio
async def test_clarification_limit():

    service, model, _, _ = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
        ),
    ])

    first = await service.chat(
        "Should I spray?",
        "farmer-002",
    )

    second = await service.chat(
        "Minneriya",
        "farmer-002",
        first.thread_id,
    )

    third = await service.chat(
        "I don't know",
        "farmer-002",
        first.thread_id,
    )

    assert first.status == "needs_clarification"
    assert second.status == "needs_clarification"

    assert third.status == "answered"

    assert "enough information" in third.answer

    assert third.tools_called == []

    # The normal orchestrator never executed.
    assert model.calls == 0


# -----------------------------------------
# Test 3: General knowledge bypasses clarification
# -----------------------------------------

@pytest.mark.anyio
async def test_knowledge_bypasses_clarification():

    service, model, _, _ = await build_test_service([
        QuestionAnalysis(
            question_type="knowledge",
        ),
    ])

    response = await service.chat(
        "What are the two paddy cultivation seasons?",
        "farmer-003",
    )

    assert response.status == "answered"
    assert model.calls == 1


# -----------------------------------------
# Test 4: Saved farmer field is reused
# -----------------------------------------

@pytest.mark.anyio
async def test_saved_field_is_reused():

    service, model, analyser, store = (
        await build_test_service([
            QuestionAnalysis(
                question_type="decision",
                field_id="SL-PADDY-MINNERIYA",
                problem="Leaf blast",
            ),
        ])
    )

    # Simulate an existing farmer record.
    store.put(
        ("farmers", "farmer-004"),
        "farm",
        {
            "field_id": "SL-PADDY-MINNERIYA",
            "crop": "paddy",
        },
    )

    response = await service.chat(
        "Should I spray for leaf blast?",
        "farmer-004",
    )

    assert response.status == "answered"

    assert model.calls == 1

    assert analyser.received[0]["saved_field"] == (
        "SL-PADDY-MINNERIYA"
    )


# -----------------------------------------
# Test 5: Unknown field must not be accepted
# -----------------------------------------

@pytest.mark.anyio
async def test_unknown_field_blocks_execution():

    service, model, _, _ = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
            field_id="Unknown field",
            problem="Leaf blast",
        ),
    ])

    response = await service.chat(
        "Should I spray for leaf blast in Unknown field?",
        "farmer-005",
    )

    assert response.status == "needs_clarification"
    assert response.tools_called == []
    assert response.requirements is None
    assert model.calls == 0


# -----------------------------------------
# Test 6: Analyser failure
# -----------------------------------------

@pytest.mark.anyio
async def test_analyser_failure_blocks_execution():

    service, model, _, _ = await build_test_service([
        RuntimeError("Simulated analyser failure"),
    ])

    response = await service.chat(
        "Should I spray?",
        "farmer-006",
    )

    assert response.status == "answered"

    assert "couldn't safely check" in response.answer

    assert "clarification_error" in response.guardrails

    assert response.tools_called == []
    assert model.calls == 0


    # -----------------------------------------
# Test 7: FieldSat service failure
# -----------------------------------------

@pytest.mark.anyio
async def test_fieldsat_failure_blocks_execution(monkeypatch):

    async def failing_fieldsat(*args, **kwargs):
        raise RuntimeError("FieldSat unavailable")

    # Simulate an unavailable FieldSat server.
    monkeypatch.setattr(
        "agrivibe.agents.orchestrator."
        "clarification_middleware.load_registered_fields",
        failing_fieldsat,
    )

    service, model, _, _ = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
            problem="Leaf blast",
        ),
    ])

    response = await service.chat(
        "Should I spray for leaf blast in Minneriya?",
        "farmer-007",
    )

    assert response.status == "answered"
    assert "couldn't safely check" in response.answer
    assert "clarification_error" in response.guardrails
    assert response.tools_called == []
    assert response.requirements is None
    assert model.calls == 0


# -----------------------------------------
# Test 8: Clarification state is cleared
# -----------------------------------------

@pytest.mark.anyio
async def test_clarification_state_is_cleared():

    service, model, analyser, _ = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
        ),
        QuestionAnalysis(
            question_type="decision",
            field_id="Minneriya",
        ),
        QuestionAnalysis(
            question_type="knowledge",
        ),
    ])

    first = await service.chat(
        "Should I spray?",
        "farmer-008",
    )

    await service.chat(
        "Minneriya",
        "farmer-008",
        first.thread_id,
    )

    third = await service.chat(
        "I don't know",
        "farmer-008",
        first.thread_id,
    )

    assert third.status == "answered"

    fourth = await service.chat(
        "What are the two cultivation seasons?",
        "farmer-008",
        first.thread_id,
    )

    # The previous incomplete request must be cleared.
    assert analyser.received[3]["pending"] is None

    assert fourth.status == "answered"
    assert fourth.requirements is None
    assert model.calls == 1


# -----------------------------------------
# Test 9: Saved field with missing problem
# -----------------------------------------

@pytest.mark.anyio
async def test_saved_field_only_asks_for_problem():

    service, model, _, store = await build_test_service([
        QuestionAnalysis(
            question_type="decision",
            field_id="SL-PADDY-MINNERIYA",
        ),
    ])

    store.put(
        ("farmers", "farmer-009"),
        "farm",
        {
            "field_id": "SL-PADDY-MINNERIYA",
            "crop": "paddy",
        },
    )

    response = await service.chat(
        "Should I spray?",
        "farmer-009",
    )

    assert response.status == "needs_clarification"

    assert response.answer == (
        "What problem are you experiencing with your crop?"
    )

    assert response.tools_called == []
    assert model.calls == 0