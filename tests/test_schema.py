"""Tests for the generated JSON Schema and UI vocabulary.

Covers schema well-formedness, vocabulary shape, negative controls (malformed docs must
be rejected), and the structured-dict features that are hard or impossible to express as
a legacy string: notional quoting, the ``/`` connector, unordered material sets, the
``movement`` name collision, and operators beyond the string grammar's reach.
"""

from __future__ import annotations

import pytest

from musicalform import AnnotationLabel, GenericFunction, MaterialOperator, SpecificFunction
from musicalform.enums import MainType, SpecificFunctionName, SubType, UnitName
from musicalform.schema import json_schema, vocab

jsonschema = pytest.importorskip("jsonschema")


@pytest.fixture(scope="module")
def validator():
    schema = json_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def _valid(validator, doc) -> bool:
    return not list(validator.iter_errors(doc))


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------


def test_vocab_counts_match_enums():
    v = vocab()
    assert len(v["functions"]["specific"]) == len(list(SpecificFunctionName))
    assert len(v["functions"]["generic_units"]) == len(list(UnitName))
    assert len(v["types"]["main"]) == len(list(MainType))
    assert len(v["operators"]) == len(list(MaterialOperator))
    assert v["cardinalities"] == list(range(1, 10))
    assert v["reference_sentinel"] == "previous"


def test_vocab_entries_have_name_and_abbreviation():
    bi = next(e for e in vocab()["functions"]["specific"] if e["name"] == "basic_idea")
    assert bi["abbr"] == "bi"
    assert "bi" in bi["aliases"]


def test_vocab_string_writable_operators():
    writable = {o["name"] for o in vocab()["operators"] if o["string_writable"]}
    # exactly the EBNF set [!*~^°+]
    assert writable == {"repetition", "partial", "ornamentation", "transposition", "adaptation", "extension"}


def test_vocab_subtypes_by_main():
    by_main = vocab()["types"]["subtypes_by_main"]
    assert set(by_main["ternary"]) == {"da_capo", "through_composed"}
    assert by_main["simple_binary"] == ["balanced"]


# ---------------------------------------------------------------------------
# Positive: structured-only features round-trip and validate
# ---------------------------------------------------------------------------


def test_structured_only_operator_roundtrips(validator):
    # 'augmentation' has no symbol in the string grammar, but is valid structured data.
    doc = {
        "forms": [
            {
                "kind": "form",
                "function": {"name": "basic_idea"},
                "material": {"kind": "references", "refs": [{"ref": "a", "operators": ["augmentation", "inversion"]}]},
            }
        ]
    }
    assert _valid(validator, doc)
    rebuilt = AnnotationLabel.from_dict(doc)
    ops = rebuilt.form_labels[0].material.references[0].operators
    assert ops == {MaterialOperator.augmentation, MaterialOperator.inversion}
    assert rebuilt.to_dict() == doc


def test_notional_and_crossing_roundtrip(validator):
    doc = {
        "forms": [
            {
                "kind": "form",
                "function": {"name": "basic_idea", "notional": True, "crossing_rightward": True},
                "type": {"main": "period", "notional": True},
            }
        ]
    }
    assert _valid(validator, doc)
    assert AnnotationLabel.from_dict(doc).to_dict() == doc


def test_unordered_material_roundtrip(validator):
    doc = {
        "forms": [
            {
                "kind": "form",
                "function": {"name": "presentation"},
                "material": {
                    "kind": "references",
                    "unordered": True,
                    "refs": [{"ref": "a", "operators": []}, {"ref": "b", "operators": []}],
                },
            }
        ]
    }
    assert _valid(validator, doc)
    assert AnnotationLabel.from_dict(doc).to_dict() == doc


def test_movement_collision_resolution():
    # bare 'movement' -> specific; with cardinality -> generic unit.
    specific = AnnotationLabel.from_dict({"forms": [{"kind": "form", "function": {"name": "movement"}}]})
    assert isinstance(specific.form_labels[0].function, SpecificFunction)
    assert specific.form_labels[0].function.name is SpecificFunctionName.movement

    generic = AnnotationLabel.from_dict(
        {"forms": [{"kind": "form", "function": {"name": "movement", "cardinality": 2}}]}
    )
    fn = generic.form_labels[0].function
    assert isinstance(fn, GenericFunction)
    assert fn.name is UnitName.movement and fn.cardinality == 2


# ---------------------------------------------------------------------------
# Negative controls: malformed documents must be rejected
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "doc",
    [
        {"forms": []},  # minItems violation
        {"name": "x"},  # missing forms
        {"forms": [{"kind": "form", "function": {"name": "NOT_A_FUNCTION"}}]},  # bad enum
        {"forms": [{"kind": "form", "function": {"name": "basic_idea", "cardinality": 2}}]},  # cardinality on specific
        {"forms": [{"kind": "form", "function": {"name": "theme"}, "type": {"main": "period", "sub": "da_capo"}}]},
        {"forms": [{"kind": "form", "function": {"name": "basic_idea"}, "extra": 1}]},  # additionalProperties
        {"forms": [{"kind": "bogus", "function": {"name": "basic_idea"}}]},  # bad discriminator
    ],
)
def test_malformed_documents_rejected(validator, doc):
    assert not _valid(validator, doc)


def test_enum_lists_use_canonical_names():
    # subtype constraint references canonical names, not aliases
    schema = json_schema()
    main_enum = schema["$defs"]["formal_type"]["properties"]["main"]["enum"]
    assert "period" in main_enum and "pd" not in main_enum
    assert SubType.da_capo.name in schema["$defs"]["formal_type"]["properties"]["sub"]["anyOf"][0]["enum"]
