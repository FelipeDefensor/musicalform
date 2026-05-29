"""Round-trip tests: string -> objects -> dict -> objects -> string.

Confirms that ``to_dict``/``from_dict`` are lossless with respect to both the structured
dict and the rendered label, and that every produced dict validates against the exported
JSON Schema. The expressions cover the full structural range of the grammar.
"""

from __future__ import annotations

import warnings

import pytest

from musicalform import AnnotationLabel
from musicalform.schema import json_schema

# Curated, grammar-valid expressions spanning every structural feature.
EXPRESSIONS = [
    "bi",  # bare specific function
    "a: bi",  # named
    "a2: bi [a*]",  # name + material ref + operator
    "theme|pd",  # generic function + formal type
    "1st section|repeated_section",  # cardinality + repeated_<unit> type
    "2nd section|repeated_section",
    "theme|sent",
    "A: theme|sent",
    "ant|sent",
    "cons|sent",
    "theme|hybrid4",
    "theme|ternary.da_capo",  # main type + subtype
    "%",  # placeholder
    "cons - tr",  # alternatives
    "seq",
    "mod",
    "bi!",  # shorthand -> previous + repetition
    "bi°",  # shorthand -> previous + adaptation
    "seq*~ > cad",  # transformation + source material (previous, ops)
    "seq > cad",  # transformation, no material
    "seq > cad [a*]",  # transformation + overriding material
    "pcad > rtr",  # transformation, both sides empty
    "ant [B']",  # apostrophe / prime reference name
    "cad [a'*]",  # prime + operator
    "cad [end!]",  # multi-char reference name + operator
]


def _parse(expr: str) -> AnnotationLabel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AnnotationLabel.from_string(expr)


@pytest.mark.parametrize("expr", EXPRESSIONS)
def test_dict_roundtrip_is_lossless(expr: str):
    original = _parse(expr)
    d = original.to_dict()
    rebuilt = AnnotationLabel.from_dict(d)

    # dict is stable under a second pass
    assert rebuilt.to_dict() == d
    # rendered label is preserved, both abbreviated and full
    assert rebuilt.to_label(abbreviate=True) == original.to_label(abbreviate=True)
    assert rebuilt.to_label(abbreviate=False) == original.to_label(abbreviate=False)


@pytest.mark.parametrize("expr", EXPRESSIONS)
def test_dict_validates_against_schema(expr: str):
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(json_schema())
    d = _parse(expr).to_dict()
    errors = sorted(validator.iter_errors(d), key=lambda e: list(e.path))
    assert not errors, [e.message for e in errors]
