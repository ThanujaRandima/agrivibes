
from collections.abc import Awaitable, Callable
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage

from agrivibe.agents.orchestrator.memory import FarmerContext
from agrivibe.core.guardrails import (
    REFUSAL,
    redact_phones,
    record,
    start_recording,
)
from agrivibe.core.language import (
    Translator,
    detect_language,
    validate_translation,
)
from agrivibe.core.tracing import Observability, run_config
from agrivibe.models.chat import ChatResponse
from agrivibe.service.answering import current_turn


def tools_called(messages: list[BaseMessage]) -> list[str]:
    """Lists the tools the orchestrator called, in order.

    Args:
        messages: The orchestrator's messages for one turn.

    Returns:
        The tool names. A specialist's own tool calls are not here:
        they stay inside the specialist's run.
    """
    return [
        call["name"]
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]


class ChatService:
    """Runs the farmer's messages through the orchestrator."""

    def __init__(
        self,
        orchestrator,
        tracer: BaseCallbackHandler | None = None,
        observability: Observability | None = None,
        tags: list[str] | None = None,
        translator: Translator | None = None,
        moderate: Callable[[str], Awaitable[bool]] | None = None,
    ):
        self.orchestrator = orchestrator
        self.tracer = tracer
        self.observability = observability
        self.tags = tags or []
        self.translator = translator
        self.moderate = moderate

    async def prepare_message(
        self,
        message: str,
    ) -> tuple[str, str | None]:
        """Moderate, redact and translate a Sinhala message."""

        if self.moderate is not None:
            try:
                flagged = await self.moderate(message)
            except Exception:
                record(
                    "moderation_unavailable",
                    "Pre-translation moderation failed"
                )
                return "", "Safety checks are temporarily unavailable. Please try again."

            if flagged:
                record(
                    "input_flagged",
                    "Original message flagged before translation"
                )
                return "", REFUSAL

        safe_message = redact_phones(message)

        if self.translator is None:
            return "", "Translation is unavailable. Please ask in English."

        try:
            translated = await self.translator.translate(
                safe_message,
                "en"
            )

            if not validate_translation(safe_message, translated):
                record(
                    "translation_integrity_failed",
                    "Input translation failed validation"
                )

                return "", "Unable to translate your question safely. Please ask in English."

            return translated, None

        except Exception:
            record(
                "translation_error",
                "Input translation failed"
            )

            return "", "Translation is temporarily unavailable. Please ask in English."

    async def chat(
        self,
        message: str,
        user_id: str,
        thread_id: str | None = None,
    ) -> ChatResponse:
        """Sends one message to the orchestrator and returns its reply.

        Args:
            message: What the farmer wrote.
            user_id: Who wrote it. Keys the farmer's long-term memory.
            thread_id: The conversation to continue.
                A new one is started when empty.

        Returns:
            The reply, the tools the orchestrator called for it,
            and the saved requirements and findings.
        """

        thread_id = thread_id or str(uuid4())
        trace_id, tracer = None, self.tracer

        if self.observability is not None:
            trace_id, tracer = self.observability.new_trace()

        # Guardrails and tool errors append here during the run.
        events = start_recording()

        result = await self.orchestrator.ainvoke(
            # Empty findings clear the last question's evidence.
            {
                "messages": [
                    {"role": "user", "content": message}
                ],
                "findings": {},
            },
            run_config(
                "chat",
                thread_id,
                tracer,
                user_id,
                self.tags
            ),
            context=FarmerContext(user_id=user_id),
        )

        if self.observability is not None and trace_id is not None:
            self.observability.record_events(trace_id, events)

        return ChatResponse(
            message=message,
            user_id=user_id,
            thread_id=thread_id,
            answer=result["messages"][-1].text,
            tools_called=tools_called(
                current_turn(result["messages"])
            ),
            requirements=result.get("requirements"),
            findings=result.get("findings") or {},
            trace_id=trace_id,
            guardrails=sorted({name for name, _ in events}),
        )
