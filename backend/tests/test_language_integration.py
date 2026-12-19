
"""Integration tests for the AgriVibe multilingual chat service."""

import asyncio

from langchain_core.messages import AIMessage, HumanMessage

from agrivibe.service.chatting import ChatService


# ============================================================
# TEST DOUBLES
# ============================================================
# These fake classes replace real external dependencies.
# They allow us to test predictable scenarios without making
# actual API calls or consuming OpenAI credits.


class FakeTranslator:
    """Simulates the real LLM-based translator."""

    def __init__(self, english, sinhala):
        # Predefined translations returned during testing.
        self.english = english
        self.sinhala = sinhala

        # Store translation calls so we can verify them later.
        self.calls = []

    async def translate(self, text, target_language, config=None):
        # Record the original text and requested language.
        self.calls.append((text, target_language))

        # Simulate Sinhala-to-English translation.
        if target_language == "en":
            return self.english

        # Simulate English-to-Sinhala translation.
        return self.sinhala


class FakeOrchestrator:
    """Simulates the existing multi-agent orchestrator."""

    def __init__(self, answer):
        # Predefined English answer from the orchestrator.
        self.answer = answer

        # Track messages received by the orchestrator.
        self.calls = []

    async def ainvoke(self, inputs, config=None, context=None):
        # Extract the latest user message.
        message = inputs["messages"][-1]["content"]

        # Record the message for later verification.
        self.calls.append(message)

        # Return a response matching the structure expected
        # by the real ChatService.
        return {
            "messages": [
                HumanMessage(content=message),
                AIMessage(content=self.answer),
            ],
            "requirements": None,
            "findings": {},
        }


class FailingTranslator(FakeTranslator):
    """Simulates a translation service that raises an exception."""

    def __init__(self, fail_on):
        # Initialize the parent FakeTranslator class.
        super().__init__(
            english="Will it rain today?",
            sinhala="වර්ෂාපතනය 20 mm",
        )

        # Specify which translation direction should fail.
        # "en" = input translation failure.
        # "si" = output translation failure.
        self.fail_on = fail_on

    async def translate(self, text, target_language, config=None):
        # Deliberately simulate an API or service failure.
        if target_language == self.fail_on:
            raise RuntimeError("Simulated translation failure")

        # Otherwise, use the normal fake translator behaviour.
        return await super().translate(
            text,
            target_language,
            config,
        )


# ============================================================
# TEST 1: SUCCESSFUL SINHALA WORKFLOW
# ============================================================

def test_sinhala_translation_success():
    """Verify the complete Sinhala translation pipeline."""

    # Arrange: prepare the fake dependencies.
    translator = FakeTranslator(
        english="Will it rain today?",
        sinhala="වර්ෂාපතනය 20 mm",
    )

    orchestrator = FakeOrchestrator("Rainfall is 20 mm")

    # Inject fake dependencies into the real ChatService.
    service = ChatService(
        orchestrator,
        translator=translator,
    )

    # Act: execute the asynchronous chat method.
    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # Assert: verify the expected behaviour.
    assert response.language == "si"
    assert response.answer == "වර්ෂාපතනය 20 mm"

    # Verify that the orchestrator received English input.
    assert orchestrator.calls == ["Will it rain today?"]

    # Verify that both input and output translations occurred.
    assert len(translator.calls) == 2


# ============================================================
# TEST 2: INVALID OUTPUT TRANSLATION
# ============================================================

def test_invalid_translation_fallback():
    """Verify English fallback when translation changes a number."""

    # Deliberately change the rainfall value from 20 to 200.
    translator = FakeTranslator(
        english="Will it rain today?",
        sinhala="වර්ෂාපතනය 200 mm",
    )

    orchestrator = FakeOrchestrator("Rainfall is 20 mm")

    service = ChatService(
        orchestrator,
        translator=translator,
    )

    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # The detected input language remains Sinhala.
    assert response.language == "si"

    # The original English answer must be returned.
    assert "Rainfall is 20 mm" in response.answer

    # The incorrect translated value must not reach the farmer.
    assert "200 mm" not in response.answer

    # Verify that the integrity failure was recorded.
    assert "translation_integrity_failed" in response.guardrails


# ============================================================
# TEST 3: ENGLISH BYPASSES TRANSLATION
# ============================================================

def test_english_bypasses_translation():
    """Verify that English requests do not require translation."""

    translator = FakeTranslator(
        english="Unused",
        sinhala="Unused",
    )

    orchestrator = FakeOrchestrator("Rainfall is 20 mm")

    service = ChatService(
        orchestrator,
        translator=translator,
    )

    response = asyncio.run(
        service.chat("Will it rain today?", "farmer-001")
    )

    assert response.language == "en"
    assert response.answer == "Rainfall is 20 mm"

    # No translation calls should have occurred.
    assert translator.calls == []

    # The original English message should reach the orchestrator.
    assert orchestrator.calls == ["Will it rain today?"]


# ============================================================
# TEST 4: INVALID INPUT TRANSLATION
# ============================================================

def test_invalid_input_translation():
    """Prevent agent execution when input translation is incorrect."""

    # The original question contains 20 hours.
    # The fake translator incorrectly changes it to 200 hours.
    translator = FakeTranslator(
        english="Will it rain in 200 hours?",
        sinhala="Unused",
    )

    orchestrator = FakeOrchestrator("Unused")

    service = ChatService(
        orchestrator,
        translator=translator,
    )

    response = asyncio.run(
        service.chat(
            "ඉදිරි පැය 20 තුළ වැසි වැටේද?",
            "farmer-001",
        )
    )

    assert response.language == "si"

    # Invalid input must not reach the orchestrator.
    assert orchestrator.calls == []

    # No specialist tools should be called.
    assert response.tools_called == []

    # Verify that the integrity failure was recorded.
    assert "translation_integrity_failed" in response.guardrails


# ============================================================
# TEST 5: INPUT TRANSLATION API FAILURE
# ============================================================

def test_input_translation_exception():
    """Stop execution when input translation is unavailable."""

    # Simulate a failure during Sinhala-to-English translation.
    translator = FailingTranslator(fail_on="en")

    orchestrator = FakeOrchestrator("Unused")

    service = ChatService(
        orchestrator,
        translator=translator,
    )

    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # The orchestrator must not receive untranslated input.
    assert orchestrator.calls == []
    assert response.tools_called == []

    # Verify that the translation error was recorded.
    assert "translation_error" in response.guardrails

    # The farmer should receive a helpful fallback message.
    assert "Please ask in English" in response.answer


# ============================================================
# TEST 6: OUTPUT TRANSLATION API FAILURE
# ============================================================

def test_output_translation_exception():
    """Return the English answer if output translation fails."""

    # Input translation succeeds, but output translation fails.
    translator = FailingTranslator(fail_on="si")

    orchestrator = FakeOrchestrator("Rainfall is 20 mm")

    service = ChatService(
        orchestrator,
        translator=translator,
    )

    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # Preserve the original English answer.
    assert "Rainfall is 20 mm" in response.answer

    # Verify that the translation error was recorded.
    assert "translation_error" in response.guardrails

    # The orchestrator should have executed exactly once.
    assert len(orchestrator.calls) == 1


# ============================================================
# TEST 7: MODERATION BLOCKS INPUT
# ============================================================

def test_moderation_blocks_translation():
    """Verify that flagged input is blocked before translation."""

    async def fake_moderation(message):
        # True represents a message flagged by moderation.
        # This simulates the moderation result regardless of
        # whether the actual test message is harmful.
        return True

    translator = FakeTranslator("Unused", "Unused")
    orchestrator = FakeOrchestrator("Unused")

    service = ChatService(
        orchestrator,
        translator=translator,
        moderate=fake_moderation,
    )

    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # Flagged messages must not reach the translator.
    assert translator.calls == []

    # Flagged messages must not reach the orchestrator.
    assert orchestrator.calls == []

    # Verify that the moderation event was recorded.
    assert "input_flagged" in response.guardrails


# ============================================================
# TEST 8: MODERATION SERVICE FAILURE
# ============================================================

def test_moderation_exception():
    """Verify fail-closed behaviour when moderation is unavailable."""

    async def failing_moderation(message):
        # Simulate an unavailable moderation API.
        raise RuntimeError("Moderation unavailable")

    translator = FakeTranslator("Unused", "Unused")
    orchestrator = FakeOrchestrator("Unused")

    service = ChatService(
        orchestrator,
        translator=translator,
        moderate=failing_moderation,
    )

    response = asyncio.run(
        service.chat("අද වැසි වැටේද?", "farmer-001")
    )

    # Stop processing because the input could not be moderated.
    assert translator.calls == []
    assert orchestrator.calls == []

    # Verify that the moderation failure was recorded.
    assert "moderation_unavailable" in response.guardrails
