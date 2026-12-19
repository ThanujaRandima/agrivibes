import pytest

from agrivibe.core.language import (
    detect_language,
    load_glossary,
    validate_translation,
)


# Language detection tests

@pytest.mark.parametrize(
    "message, expected",
    [
        ("Will it rain today?", "en"),
        ("අද වැසි වැටේද?", "si"),
        ("මගේ Minneriya field එක", "si"),
        ("12345", "en"),
        ("???", "en"),
        ("", "en"),
    ],
)
def test_detect_language(message, expected):
    assert detect_language(message) == expected


# Agricultural glossary test

def test_glossary():
    glossary = load_glossary()

    assert len(glossary) >= 10
    assert glossary["urea"] == "යූරියා"
    assert glossary["rainfall"] == "වර්ෂාපතනය"


# Translation integrity tests

@pytest.mark.parametrize(
    "original, translated, expected",
    [
        # Correct numerical value
        ("Rainfall is 20 mm", "වර්ෂාපතනය 20 mm", True),

        # Changed numerical value
        ("Rainfall is 20 mm", "වර්ෂාපතනය 200 mm", False),

        # Changed measurement unit
        ("Rainfall is 20 mm", "වර්ෂාපතනය 20 kg", False),

        # Missing numerical value
        ("Rainfall is 20 mm", "වර්ෂාපතනය", False),

        # Preserved decimal
        ("Rainfall is 12.7 mm", "වර්ෂාපතනය 12.7 mm", True),

        # Changed negative value
        ("NDVI changed by -5.3%", "NDVI 5.3%", False),

        # Preserved field ID
        (
            "Field SL-PADDY-MINNERIYA",
            "කුඹුර SL-PADDY-MINNERIYA",
            True,
        ),

        # Changed field ID
        (
            "Field SL-PADDY-MINNERIYA",
            "කුඹුර SL-PADDY-KALA-WEWA",
            False,
        ),

        # Preserved citation
        (
            "Apply fertilizer [paddy-cultivation-guide-a377ad-0]",
            "පොහොර යොදන්න [paddy-cultivation-guide-a377ad-0]",
            True,
        ),

        # Changed citation
        (
            "Apply fertilizer [paddy-cultivation-guide-a377ad-0]",
            "පොහොර යොදන්න [paddy-fertilizer-guide-a377ad-0]",
            False,
        ),

        # Preserved redaction
        (
            "Contact [REDACTED_PHONE]",
            "අමතන්න [REDACTED_PHONE]",
            True,
        ),

        # Removed redaction
        (
            "Contact [REDACTED_PHONE]",
            "අමතන්න",
            False,
        ),

        # Empty translation
        ("Apply fertilizer", "", False),
    ],
)
def test_validate_translation(original, translated, expected):
    assert validate_translation(original, translated) == expected