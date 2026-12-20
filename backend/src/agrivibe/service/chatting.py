
"""Chat service with multilingual support, safety checks and observability."""

from collections.abc import Awaitable, Callable
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableConfig

from agrivibe.agents.orchestrator.memory import FarmerContext
from agrivibe.core.guardrails import (
    REFUSAL,
    record,
    redact_phones,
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
    """Extract the names of tools called by the orchestrator."""

    # Only AI messages contain model-generated tool calls.
    # Return tool names in their original execution-request order.
    return [
        call["name"]
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]


class ChatService:
    """Process farmer messages through the multilingual agent pipeline."""

    def __init__(
        self,
        orchestrator,
        tracer: BaseCallbackHandler | None = None,
        observability: Observability | None = None,
        tags: list[str] | None = None,
        translator: Translator | None = None,
        moderate: Callable[[str], Awaitable[bool]] | None = None,
    ):
        # Dependencies are injected rather than created internally.
        # This supports modularity and allows fake dependencies
        # to be supplied during automated testing.

        self.orchestrator = orchestrator

        # Langfuse tracing and observability dependencies.
        self.tracer = tracer
        self.observability = observability
        self.tags = tags or []

        # Optional multilingual translation and moderation services.
        self.translator = translator
        self.moderate = moderate

    # ========================================================
    # INPUT PREPARATION: SINHALA TO ENGLISH
    # ========================================================

    async def prepare_message(
        self,
        message: str,
        config: RunnableConfig | None = None,
    ) -> tuple[str, str | None]:
        """Moderate, redact and translate a Sinhala message."""

        # Return format:
        # (translated_message, None) when successful.
        # ("", error_message) when preparation fails.

        # Moderate the original message before sending it
        # to the translation model.
        if self.moderate is not None:
            try:
                flagged = await self.moderate(message)

            except Exception:  # noqa: BLE001 - fail closed when moderation is unavailable
                # Fail closed if the moderation service is unavailable.
                # Do not continue with unverified input.
                record(
                    "moderation_unavailable",
                    "Pre-translation moderation failed",
                )

                return "", (
                    "Safety checks are temporarily unavailable. "
                    "Please try again."
                )

            if flagged:
                # Block flagged input before translation
                # or specialist agent execution.
                record(
                    "input_flagged",
                    "Original message flagged before translation",
                )

                return "", REFUSAL

        # Remove phone numbers before sending the message
        # to the translation model.
        safe_message = redact_phones(message)

        # Handle missing translator dependency.
        if self.translator is None:
            record(
                "translation_error",
                "Translator unavailable",
            )

            return "", (
                "Translation is unavailable. "
                "Please ask in English."
            )

        try:
            # Translate Sinhala input into English so that the
            # existing English-based agents can remain unchanged.
            translated = await self.translator.translate(
                safe_message,
                "en",
                config=config,
            )

            # Verify protected values such as numbers, measurements,
            # field IDs, citations and phone-redaction placeholders.
            # Also reject output that still contains Sinhala characters.
            if (
                not validate_translation(safe_message, translated)
                or detect_language(translated) != "en"
            ):
                record(
                    "translation_integrity_failed",
                    "Input translation failed validation",
                )

                # Do not send an invalid translation to the agents.
                return "", (
                    "Unable to translate your question safely. "
                    "Please ask in English."
                )

            # Redact again in case translation introduced
            # a phone number matching the redaction pattern.
            return redact_phones(translated), None

        except Exception:  # noqa: BLE001 - prevent processing unverified translations
            # Record a controlled error without exposing raw
            # exception details or sensitive data in debug logs.
            record(
                "translation_error",
                "Input translation failed",
            )

            return "", (
                "Translation is temporarily unavailable. "
                "Please ask in English."
            )

    # ========================================================
    # OUTPUT TRANSLATION: ENGLISH TO SINHALA
    # ========================================================

    async def translate_answer(
        self,
        answer: str,
        config: RunnableConfig | None = None,
    ) -> str:
        """Translate an English answer into Sinhala with a safe fallback."""

        # Redact phone numbers before translating the answer.
        safe_answer = redact_phones(answer)

        # Preserve the original English answer as a fallback.
        # This avoids returning an unverified Sinhala translation.
        fallback = (
            safe_answer
            + "\n\n[English response: Sinhala translation "
            "could not be safely verified.]"
        )

        if self.translator is None:
            record(
                "translation_error",
                "Translator unavailable",
            )

            return fallback

        try:
            # Translate the orchestrator's English answer into Sinhala.
            translated = await self.translator.translate(
                safe_answer,
                "si",
                config=config,
            )

            # Check that protected values have been preserved
            # and that the output contains Sinhala characters.
            if (
                not validate_translation(safe_answer, translated)
                or detect_language(translated) != "si"
            ):
                record(
                    "translation_integrity_failed",
                    "Output translation failed validation",
                )

                # Reject the incorrect translation and return
                # the original English answer with a short notice.
                return fallback

            # Apply a final phone-redaction check before responding.
            return redact_phones(translated)

        except Exception:  # noqa: BLE001 - preserve the original answer on translation failure
            # Translation failures must not discard the original
            # answer that was successfully generated by the agents.
            record(
                "translation_error",
                "Output translation failed",
            )

            return fallback

    # ========================================================
    # MAIN CHAT PIPELINE
    # ========================================================

    async def chat(
        self,
        message: str,
        user_id: str,
        thread_id: str | None = None,
    ) -> ChatResponse:
        """Process a farmer's message and return a structured response."""

        # Reuse an existing conversation thread when provided.
        # Otherwise, generate a unique ID for a new conversation.
        thread_id = thread_id or str(uuid4())

        trace_id, tracer = None, self.tracer

        # Create a shared Langfuse trace for this request.
        # Input translation, agent execution and output translation
        # reuse the same tracing callback.
        if self.observability is not None:
            trace_id, tracer = self.observability.new_trace()

        # Initialize request-specific guardrail event recording.
        events = start_recording()

        # Detect the language of the original farmer message.
        # English is the default when Sinhala is not detected.
        language = detect_language(message)

        # English messages can proceed without translation.
        processed_message = message

        # ----------------------------------------------------
        # STAGE 1: INPUT TRANSLATION
        # ----------------------------------------------------

        if language == "si":
            processed_message, error = await self.prepare_message(
                message,
                config=run_config(
                    "translate-input",
                    thread_id,
                    tracer,
                    user_id,
                    self.tags,
                ),
            )

            # Stop processing if moderation or translation fails.
            # No orchestrator or specialist tools should execute.
            if error is not None:
                if (
                    self.observability is not None
                    and trace_id is not None
                ):
                    self.observability.record_events(
                        trace_id,
                        events,
                    )

                # Return a structured error response while
                # preserving the conversation and language metadata.
                return ChatResponse(
                    message=message,
                    user_id=user_id,
                    thread_id=thread_id,
                    answer=error,
                    language=language,
                    tools_called=[],
                    requirements=None,
                    findings={},
                    trace_id=trace_id,
                    guardrails=sorted(
                        {name for name, _ in events}
                    ),
                )

        # ----------------------------------------------------
        # STAGE 2: ORCHESTRATOR EXECUTION
        # ----------------------------------------------------

        # Send the processed English message to the existing
        # orchestrator without modifying its specialist agents.
        result = await self.orchestrator.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": processed_message,
                    }
                ],
                "findings": {},
                "status": "answered",
            },
            run_config(
                "chat",
                thread_id,
                tracer,
                user_id,
                self.tags,
            ),

            # Provide farmer identity for user-specific context
            # and saved farmer information.
            context=FarmerContext(user_id=user_id),
        )

        # Extract the final answer generated by the orchestrator.
        answer = result["messages"][-1].text

        # Identify safety-related events that should prevent
        # further LLM-based translation of refusals or warnings.
        safety_blocked = any(
            name in {"input_flagged", "dose_out_of_range"}
            for name, _ in events
        )

        # ----------------------------------------------------
        # STAGE 3: OUTPUT TRANSLATION
        # ----------------------------------------------------

        # Translate the answer only when the original input
        # was Sinhala and no recognized safety block occurred.
        if language == "si" and not safety_blocked:
            answer = await self.translate_answer(
                answer,
                config=run_config(
                    "translate-output",
                    thread_id,
                    tracer,
                    user_id,
                    self.tags,
                ),
            )

        # ----------------------------------------------------
        # STAGE 4: OBSERVABILITY
        # ----------------------------------------------------

        # Record guardrail events in Langfuse, including
        # moderation and translation integrity failures.
        if self.observability is not None and trace_id is not None:
            self.observability.record_events(
                trace_id,
                events,
            )

        # ----------------------------------------------------
        # STAGE 5: STRUCTURED API RESPONSE
        # ----------------------------------------------------

        return ChatResponse(
            # Preserve the original farmer message.
            message=message,

            # Conversation and farmer identification.
            user_id=user_id,
            thread_id=thread_id,

            # Final translated answer or English fallback.
            answer=answer,

            # Language detected from the original input.
            language=language,

            # Include only tool calls from the current turn,
            # rather than previous conversation turns.
            tools_called=tools_called(
                current_turn(result["messages"])
            ),

            # Preserve the existing orchestrator response data.
            requirements=result.get("requirements"),
            findings=result.get("findings") or {},

            # Shared Langfuse trace identifier.
            trace_id=trace_id,

            # Extract unique guardrail event names.
            guardrails=sorted(
                {name for name, _ in events}
            ),

            status=result.get("status", "answered"),
        )
