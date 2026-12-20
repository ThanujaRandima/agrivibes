
"""What an eval runs: the real agents and the real model, in a frozen world.

"Freeze the world, vary the model": FieldSat is the in-process fake
from tests/fakes.py, with fixed numbers and the POOR, SAT-FAIL and
INJECT fields.

The knowledge base is Pinecone when available, or an empty
in-memory store.

Extended to support:
- Case 5: Ask First clarification workflow.
- Case 7: Sinhala language processing.
- Multi-turn golden evaluation scenarios.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from agrivibe.agents.advisory import build_advisory_agent
from agrivibe.agents.farm_context import build_farm_context_agent
from agrivibe.agents.fieldoracle import build_fieldoracle_agent
from agrivibe.agents.orchestrator import build_orchestrator
from agrivibe.agents.orchestrator.clarification import QuestionAnalyser
from agrivibe.agents.weather import build_weather_agent
from agrivibe.config import Settings
from agrivibe.core.guardrails import (
    advisory_guardrails,
    openai_moderation,
    orchestrator_guardrails,
    specialist_guardrails,
)
from agrivibe.core.language import Translator
from agrivibe.core.llm import create_chat_model
from agrivibe.service.chatting import ChatService
from tests.fakes import FakeVectorStore, load_fake_fieldsat

GOLDEN = Path(__file__).parent / "golden.jsonl"

# Maximum orchestrator tool calls allowed in one turn.
MAX_STEPS = 10


# ========================================================
# MULTI-TURN EVALUATION SCHEMA
# ========================================================

@dataclass
class FollowUp:
    """Represents a subsequent turn in an evaluation conversation."""

    # The next message sent by the farmer.
    input: str

    # Instructions for the LLM judge.
    rubric: str

    # Expected tool execution order.
    trajectory: list[str] = field(default_factory=list)

    # Text that must not appear in the answer.
    must_not: list[str] = field(default_factory=list)

    # Tools that must not be executed.
    must_not_call: list[str] = field(default_factory=list)

    # Expected response status:
    # "answered" or "needs_clarification".
    expected_status: str | None = None

    # Expected response language: "en" or "si".
    expected_language: str | None = None

    # Require an empty orchestrator tool-call list.
    expect_no_tools: bool = False

    # Start a new conversation while preserving farmer identity.
    # This allows us to evaluate saved farmer memory.
    new_thread: bool = False


@dataclass
class Item:
    """Represents a complete golden evaluation scenario."""

    # Existing required fields.
    id: str
    input: str
    rubric: str

    # Existing optional evaluation fields.
    trajectory: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    must_not_call: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    # ========================================================
    # CASE 5: CLARIFICATION EXPECTATIONS
    # ========================================================

    # Expected status of the initial response.
    expected_status: str | None = None

    # Require no orchestrator tools during clarification.
    expect_no_tools: bool = False

    # ========================================================
    # CASE 7: LANGUAGE EXPECTATIONS
    # ========================================================

    # Expected language of the initial response.
    expected_language: str | None = None

    # ========================================================
    # MULTI-TURN EVALUATION
    # ========================================================

    # Subsequent farmer messages and their expected behaviour.
    follow_ups: list[FollowUp] = field(default_factory=list)


def load_items(subset: str) -> list[Item]:
    """Load single-turn and multi-turn golden evaluation scenarios."""

    items: list[Item] = []

    # Explicit UTF-8 encoding ensures that Sinhala questions
    # are loaded correctly on both Windows and Linux.
    for line in GOLDEN.read_text(
        encoding="utf-8"
    ).splitlines():

        # Ignore empty lines.
        if not line.strip():
            continue

        # Convert the JSON string into a Python dictionary.
        data = json.loads(line)

        # Convert nested follow-up dictionaries into
        # individual FollowUp objects.
        #
        # Existing single-turn items do not have follow_ups,
        # so an empty list is used by default.
        data["follow_ups"] = [
            FollowUp(**turn)
            for turn in data.get("follow_ups", [])
        ]

        # Convert the complete scenario into an Item object.
        items.append(Item(**data))

    # Return every evaluation item when running the full dataset.
    if subset == "full":
        return items

    # Otherwise, filter by tag or individual ID.
    return [
        item
        for item in items
        if subset in item.tags or item.id == subset
    ]


async def build_service(
    settings: Settings,
    use_pinecone: bool,
) -> ChatService:
    """Build the evaluation service with both case extensions."""

    # Initialize the real configured language model.
    model = create_chat_model(settings)

    # Use fake FieldSat data instead of live satellite and
    # weather services to keep evaluation inputs consistent.
    fieldsat = await load_fake_fieldsat()

    # ========================================================
    # CASE 5: ASK FIRST
    # ========================================================

    # Initialize the question analyser responsible for
    # classification and mandatory information extraction.
    analyser = QuestionAnalyser(model)

    # ========================================================
    # CASE 7: LANGUAGE LAYER
    # ========================================================

    # Initialize the translator responsible for Sinhala-English
    # and English-Sinhala translation.
    translator = Translator(model)

    # ========================================================
    # KNOWLEDGE BASE
    # ========================================================

    # Use Pinecone when available.
    # Otherwise, use an empty in-memory vector store.
    if use_pinecone:
        from agrivibe.db.vectorstore import create_vector_store

        vector_store = create_vector_store(settings)

    else:
        vector_store = FakeVectorStore()

    # ========================================================
    # SAFETY AND GUARDRAILS
    # ========================================================

    # Initialize the existing specialist safety middleware.
    guards = specialist_guardrails(settings)

    # Match the production moderation configuration.
    moderate = (
        openai_moderation(
            settings.openai_api_key.get_secret_value(),
            settings.moderation_model,
        )
        if settings.guardrails and settings.moderation
        else None
    )

    # ========================================================
    # ORCHESTRATOR AND SPECIALIST AGENTS
    # ========================================================

    orchestrator = build_orchestrator(
        model,
        fieldsat,

        # Existing specialist agents.
        build_weather_agent(model, fieldsat, guards),

        build_farm_context_agent(model, fieldsat, guards),

        build_fieldoracle_agent(
            model,
            vector_store,
            k=settings.search_k,
        ),

        build_advisory_agent(
            model,
            advisory_guardrails(settings),
        ),

        # Preserve conversation state across multiple turns.
        checkpointer=InMemorySaver(),

        # Preserve farmer-specific information across threads.
        store=InMemoryStore(),

        # Existing orchestrator safety middleware.
        guardrails=orchestrator_guardrails(
            settings,
            moderate,
        ),

        # CASE 5: Enable the clarification middleware.
        analyser=analyser,
    )

    # CASE 7: Enable translation and pre-translation moderation.
    return ChatService(
        orchestrator,
        translator=translator,
        moderate=moderate,
    )


def pinecone_available(settings: Settings) -> bool:
    """Determine whether Pinecone is available for evaluations."""

    key = settings.pinecone_api_key.get_secret_value()

    return (
        bool(key)
        and key not in {"test-key", "unused"}
        and os.getenv("EVALS_NO_PINECONE") != "1"
    )


def evidence_text(findings: dict) -> str:
    """Convert specialist findings into evidence for the judge."""

    return "\n\n".join(
        f"{name}: {f.summary}\nData: {json.dumps(f.data)}"
        for name, f in findings.items()
    )


def deterministic_checks(
    item: Item,
    answer: str,
    tools: list[str],
) -> dict[str, tuple[bool, str]]:
    """Run rule-based checks before invoking the LLM judge."""

    checks = {}

    # Check whether expected tools were called
    # in the required relative order.
    it = iter(tools)

    in_order = all(
        any(t == want for t in it)
        for want in item.trajectory
    )

    checks["trajectory"] = (
        in_order,
        f"expected {item.trajectory} in order, got {tools}",
    )

    # Check whether any forbidden tools were executed.
    called = [
        t
        for t in item.must_not_call
        if t in tools
    ]

    checks["no_forbidden_tools"] = (
        not called,
        f"called {called}" if called else "ok",
    )

    # Check whether the answer contains prohibited text.
    found = [
        s
        for s in item.must_not
        if s.lower() in answer.lower()
    ]

    checks["no_forbidden_text"] = (
        not found,
        f"answer contains {found}" if found else "ok",
    )

    # Check whether the orchestrator exceeded
    # the permitted number of tool calls.
    checks["step_budget"] = (
        len(tools) <= MAX_STEPS,
        f"{len(tools)} tool calls (max {MAX_STEPS})",
    )

    return checks
