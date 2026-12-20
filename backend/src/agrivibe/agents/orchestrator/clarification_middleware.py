"""Prevents specialist execution until mandatory details are collected."""

from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, HumanMessage

from agrivibe.agents.orchestrator.clarification import (
    CLARIFICATION_QUESTIONS,
    MAX_CLARIFICATIONS,
    QuestionAnalyser,
    missing_requirements,
)
from agrivibe.agents.orchestrator.field_resolver import (
    load_registered_fields,
    resolve_field,
)
from agrivibe.agents.orchestrator.memory import (
    AgriVibeState,
    ClarificationState,
)
from agrivibe.core.guardrails import record, redact_phones
from agrivibe.core.mcp import FieldSat


class ClarificationMiddleware(AgentMiddleware):
    """Checks requirements before the orchestrator runs."""

    state_schema = AgriVibeState

    def __init__(
        self,
        analyser: QuestionAnalyser,
        fieldsat: FieldSat,
    ):
        super().__init__()

        self.analyser = analyser
        self.fieldsat = fieldsat

    @hook_config(can_jump_to=["end"])
    async def abefore_agent(
        self,
        state: AgriVibeState,
        runtime,
    ) -> dict[str, Any] | None:

        # Retrieve the latest farmer message.
        human_messages = [
            message
            for message in state["messages"]
            if isinstance(message, HumanMessage)
        ]

        if not human_messages:
            return None

        message = redact_phones(human_messages[-1].text)

        # Retrieve any incomplete clarification request.
        pending = state.get("clarification")

        # Retrieve the farmer's saved field from long-term memory.
        saved_field = None

        if runtime.store is not None:

            saved = runtime.store.get(
                ("farmers", runtime.context.user_id),
                "farm",
            )

            if saved is not None:
                saved_field = saved.value.get("field_id")

        try:

            # Classify the question and extract available details.
            analysis = await self.analyser.analyse(
                message=message,
                saved_field=saved_field,
                pending=pending,
            )

            field_id = None

            # Validate field references for field-related requests.
            if (
                analysis.question_type != "knowledge"
                and analysis.field_id
            ):

                fields = await load_registered_fields(
                    self.fieldsat
                )

                field = resolve_field(
                    analysis.field_id,
                    fields,
                )

                if field is not None:
                    field_id = field.id

        except Exception:  # noqa: BLE001 - fail closed if analysis or field validation fails

            # Do not continue if analysis or validation fails.
            record(
                "clarification_error",
                "Unable to analyse or validate requirements",
            )

            return {
                "messages": [
                    AIMessage(
                        content=(
                            "I couldn't safely check your request. "
                            "Please try again."
                        )
                    )
                ],
                "status": "answered",
                "clarification": None,
                "requirements": None,
                "jump_to": "end",
            }

        # Determine which mandatory details are missing.
        missing = missing_requirements(
            question_type=analysis.question_type,
            field_id=field_id,
            problem=analysis.problem,
        )

        # Continue normally when all requirements are satisfied.
        if not missing:

            update = {
                "status": "answered",
                "clarification": None,
                "requirements": None,
            }

            # Pass validated field information into the normal workflow.
            if field_id is not None:

                update["requirements"] = {
                    "field_id": field_id,
                    "crop": field.crop,
                    "problem": analysis.problem or message,
                    "timeframe": "now",
                }

            return update

        # Retrieve the number of questions already asked.
        questions_asked = (
            pending["questions_asked"]
            if pending is not None
            else 0
        )

        # Stop asking questions once the maximum is reached.
        if questions_asked >= MAX_CLARIFICATIONS:

            return {
                "messages": [
                    AIMessage(
                        content=(
                            "I don't have enough information to "
                            "give a safe recommendation. Please "
                            "provide your field and crop problem "
                            "in a new request."
                        )
                    )
                ],
                "status": "answered",
                "clarification": None,
                "requirements": None,
                "jump_to": "end",
            }

        # Preserve the original question during clarification.
        original_question = (
            pending["original_question"]
            if pending is not None
            else message
        )

        # Save the updated clarification state.
        clarification = ClarificationState(
            original_question=original_question,
            question_type=analysis.question_type,
            field_id=field_id,
            problem=analysis.problem,
            questions_asked=questions_asked + 1,
        )

        # Ask only the first missing requirement.
        question = CLARIFICATION_QUESTIONS[missing[0]]

        # Return immediately without executing specialists.
        return {
            "messages": [AIMessage(content=question)],
            "clarification": clarification,
            "status": "needs_clarification",
            "requirements": None,
            "jump_to": "end",
        }