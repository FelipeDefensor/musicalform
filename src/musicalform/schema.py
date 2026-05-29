"""Generate the JSON Schema and UI vocabulary for structured annotation labels.

Both artifacts are derived **entirely from the enums** in :mod:`musicalform.enums`
and the dataclass shapes in :mod:`musicalform.core`, so they can never drift from
the source of truth. The JS UI consumes the exported JSON:

    musicalform export schema -o schema.json
    musicalform export vocab  -o vocab.json

The schema validates the dict produced by ``AnnotationLabel.to_dict()`` (and accepted
by ``AnnotationLabel.from_dict()``); the vocab drives the form controls.
"""

from __future__ import annotations

from musicalform.enums import (
    MAIN_TO_SUBTYPES,
    CertaintyName,
    MainType,
    MaterialOperator,
    PlaceholderName,
    ReferenceSentinel,
    SpecificFunctionName,
    SubType,
    UnitName,
)

# Operator symbols the *string* grammar can write (EBNF: MaterialOperators ::= [!*~^°+]+).
# Operators outside this set are structured-only — expressible in YAML/JSON but not in
# the legacy DSL string. The UI uses this to warn when the string preview would be lossy.
_GRAMMAR_OPERATOR_SYMBOLS = set("!*~^°+")


def _members(enum_cls) -> list:
    """Canonical members only (FancyStrEnum iteration already excludes aliases)."""
    return list(enum_cls)


def _names(enum_cls) -> list[str]:
    return [m.name for m in _members(enum_cls)]


def _entry(member) -> dict:
    """One vocabulary row: canonical name + display abbreviation + all aliases."""
    abbrevs = type(member).get_abbreviations().get(member.name, [])
    return {"name": member.name, "abbr": member.alias, "aliases": abbrevs}


# ---------------------------------------------------------------------------
# Vocabulary (drives the UI form controls)
# ---------------------------------------------------------------------------


def vocab() -> dict:
    """UI-facing controlled vocabulary, grouped by role.

    Specific-vs-generic is conveyed by *which group* a function name lives in, not by a
    stored flag — matching the data model, where specificity is derived from the name.
    """
    operators = []
    for m in _members(MaterialOperator):
        row = _entry(m)
        row["symbol"] = m.alias
        row["string_writable"] = m.alias in _GRAMMAR_OPERATOR_SYMBOLS
        operators.append(row)

    return {
        "functions": {
            "specific": [_entry(m) for m in _members(SpecificFunctionName)],
            "generic_units": [_entry(m) for m in _members(UnitName)],
        },
        "cardinalities": list(range(1, 10)),  # 1st .. 9th
        "types": {
            "main": [
                {**_entry(m), "subtypes": sorted(s.name for s in MAIN_TO_SUBTYPES.get(m, set()))}
                for m in _members(MainType)
            ],
            "subtypes": [_entry(m) for m in _members(SubType)],
            "subtypes_by_main": {main.name: sorted(s.name for s in subs) for main, subs in MAIN_TO_SUBTYPES.items()},
        },
        "operators": operators,
        "certainty": _names(CertaintyName),
        "placeholders": [_entry(m) for m in _members(PlaceholderName)],
        "reference_sentinel": ReferenceSentinel.previous.name,
    }


# ---------------------------------------------------------------------------
# JSON Schema (validates AnnotationLabel.to_dict() output)
# ---------------------------------------------------------------------------


def json_schema() -> dict:
    """JSON Schema (draft 2020-12) for a structured annotation label."""
    specific = _names(SpecificFunctionName)
    units = _names(UnitName)
    function_names = sorted(set(specific) | set(units))

    # sub-by-main: each main with subtypes constrains `sub`; mains without force null.
    mains_with_subs = {m.name: sorted(s.name for s in subs) for m, subs in MAIN_TO_SUBTYPES.items()}
    type_constraints = []
    for main_name, subs in mains_with_subs.items():
        type_constraints.append(
            {
                "if": {"properties": {"main": {"const": main_name}}, "required": ["main"]},
                "then": {"properties": {"sub": {"enum": [*subs, None]}}},
            }
        )
    type_constraints.append(
        {
            "if": {"properties": {"main": {"not": {"enum": list(mains_with_subs)}}}, "required": ["main"]},
            "then": {"properties": {"sub": {"const": None}}},
        }
    )

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://musicalform.github.io/schema/annotation-label.json",
        "title": "LCMA annotation label",
        "$comment": "Generated from musicalform.enums — do not edit by hand.",
        "type": "object",
        "additionalProperties": False,
        "required": ["forms"],
        "properties": {
            "name": {"type": ["string", "null"]},
            "forms": {
                "type": "array",
                "minItems": 1,
                "items": {"$ref": "#/$defs/form_entry"},
            },
        },
        "$defs": {
            "form_entry": {"oneOf": [{"$ref": "#/$defs/form_label"}, {"$ref": "#/$defs/placeholder_label"}]},
            "form_label": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "function"],
                "properties": {
                    "kind": {"const": "form"},
                    "function": {"$ref": "#/$defs/function"},
                    "type": {"anyOf": [{"$ref": "#/$defs/formal_type"}, {"type": "null"}]},
                    "material": {"anyOf": [{"$ref": "#/$defs/material"}, {"type": "null"}]},
                    "certainty": {"enum": _names(CertaintyName)},
                },
            },
            "placeholder_label": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "name"],
                "properties": {
                    "kind": {"const": "placeholder"},
                    "name": {"enum": _names(PlaceholderName)},
                    "material": {"anyOf": [{"$ref": "#/$defs/material"}, {"type": "null"}]},
                },
            },
            "function": {"oneOf": [{"$ref": "#/$defs/single_function"}, {"$ref": "#/$defs/transformation"}]},
            "single_function": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name"],
                "properties": {
                    "name": {"enum": function_names},
                    "cardinality": {"type": ["integer", "null"], "minimum": 1, "maximum": 9},
                    "notional": {"type": "boolean"},
                    "crossing_rightward": {"type": "boolean"},
                },
                # cardinality is only meaningful for generic (unit) functions
                "allOf": [
                    {
                        "if": {"required": ["cardinality"], "properties": {"cardinality": {"type": "integer"}}},
                        "then": {"properties": {"name": {"enum": units}}},
                    }
                ],
            },
            "transformation": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "target"],
                "properties": {
                    "source": {"$ref": "#/$defs/single_function"},
                    "target": {"$ref": "#/$defs/single_function"},
                },
            },
            "formal_type": {
                "type": "object",
                "additionalProperties": False,
                "required": ["main"],
                "properties": {
                    "main": {"enum": _names(MainType)},
                    "sub": {"anyOf": [{"enum": _names(SubType)}, {"type": "null"}]},
                    "notional": {"type": "boolean"},
                },
                "allOf": type_constraints,
            },
            "material": {
                "oneOf": [
                    {"$ref": "#/$defs/material_references"},
                    {"$ref": "#/$defs/transformational_references"},
                ]
            },
            "material_references": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "refs"],
                "properties": {
                    "kind": {"const": "references"},
                    "unordered": {"type": "boolean"},
                    "refs": {"type": "array", "items": {"$ref": "#/$defs/single_reference"}},
                },
            },
            "transformational_references": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind"],
                "properties": {
                    "kind": {"const": "transformational"},
                    "source": {"anyOf": [{"$ref": "#/$defs/material_references"}, {"type": "null"}]},
                    "target": {"anyOf": [{"$ref": "#/$defs/material_references"}, {"type": "null"}]},
                },
            },
            "single_reference": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ref"],
                "properties": {
                    "ref": {"type": "string"},
                    "operators": {"type": "array", "items": {"enum": _names(MaterialOperator)}},
                },
            },
        },
    }
