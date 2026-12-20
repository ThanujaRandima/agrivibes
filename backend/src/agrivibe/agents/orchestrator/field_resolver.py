"""Resolves farmer-provided field names against registered fields."""

import json
import re

from pydantic import BaseModel

from agrivibe.core.mcp import FieldSat, pick_tools


class RegisteredField(BaseModel):
    """A field returned by the FieldSat server."""

    id: str
    name: str
    crop: str


class RegisteredFieldList(BaseModel):
    """Validates the complete FieldSat field list."""

    fields: list[RegisteredField]


async def load_registered_fields(
    fieldsat: FieldSat,
) -> list[RegisteredField]:
    """Retrieves and validates registered fields from FieldSat."""

    # Retrieve the existing MCP tool.
    list_fields = pick_tools(
        fieldsat.tools,
        "list_fields",
    )[0]

    # Execute the tool asynchronously.
    result = await list_fields.ainvoke({})

    # Check that the MCP response has the expected structure.
    if not isinstance(result, list):
        raise ValueError("Unexpected FieldSat response format")

    # Find the text block containing the JSON response.
    for block in result:

        if not isinstance(block, dict):
            continue

        if block.get("type") != "text":
            continue

        # Convert the JSON string into a Python dictionary.
        data = json.loads(block["text"])

        # Validate the returned fields using Pydantic.
        validated = RegisteredFieldList.model_validate(data)

        return validated.fields

    raise ValueError("FieldSat returned no field data")


def normalize(value: str) -> str:
    """Normalizes text for case-insensitive field matching."""

    return " ".join(
        re.findall(r"\w+", value.casefold())
    )

def normalize_field_name(value: str) -> str:
    """Removes generic words from field names for matching."""

    generic_words = {
        "my",
        "the",
        "field",
        "fields",
        "paddy",
        "farm",
        "farms",
    }

    words = normalize(value).split()

    return " ".join(
        word
        for word in words
        if word not in generic_words
    )

def resolve_field(
    field_reference: str | None,
    fields: list[RegisteredField],
) -> RegisteredField | None:
    """Returns a uniquely matching registered field."""

    if not field_reference:
        return None

    reference = normalize(field_reference)

    if not reference:
        return None

    # First, check exact field IDs and registered names.
    exact_matches = [
        field
        for field in fields
        if reference in (
            normalize(field.id),
            normalize(field.name),
        )
    ]

    if len(exact_matches) == 1:
        return exact_matches[0]

    if len(exact_matches) > 1:
        return None

    # Remove generic agricultural words.
    simplified_reference = normalize_field_name(
        field_reference
    )

    # Generic references such as "my field" are insufficient.
    if not simplified_reference:
        return None

    # Compare simplified field names.
    matching_fields = [
        field
        for field in fields
        if (
            f" {simplified_reference} "
            in f" {normalize_field_name(field.name)} "
        )
    ]

    # Accept only a unique match.
    if len(matching_fields) == 1:
        return matching_fields[0]

    # Reject unknown or ambiguous references.
    return None