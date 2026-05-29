"""musicalform export / migrate — emit UI artifacts and migrate legacy string labels.

``export`` writes the artifacts the structured UI consumes (all derived from the enums,
so they never drift):

    musicalform export schema -o schema.json   # JSON Schema for a structured label
    musicalform export vocab  -o vocab.json    # controlled vocabulary for form controls
    musicalform export corpus -c test_cases.csv -o corpus.json
                                               # {string, dict, label_*} conformance fixture

``migrate`` converts existing TiLiA string labels into structured YAML sidecars and reports
any labels that fail to parse (the data-cleanup list):

    musicalform migrate -j analysis.json       # writes analysis.form.yaml
    musicalform migrate -d corpus_dir/         # one .form.yaml per JSON
"""

from __future__ import annotations

import csv
import json
import warnings
from pathlib import Path
from typing import Optional

from musicalform.core import AnnotationLabel
from musicalform.schema import json_schema, vocab
from musicalform.tilia import iter_timeline_components

HIERARCHY = "HIERARCHY_TIMELINE"


def _write_json(data: object, output: Optional[str], default_name: str) -> Path:
    path = Path(output) if output else Path(default_name)
    if path.is_dir():
        path = path / default_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {path}")
    return path


def export_corpus_rows(csv_file: str | Path) -> list[dict]:
    """Build the conformance fixture from passing rows of a test_cases-style CSV.

    Each row: ``{string, dict, label_abbrev, label_full}``. Used by the JS app to pin its
    TypeScript ``toLabel`` / YAML round-trip to the Python source of truth.
    """
    rows: list[dict] = []
    seen: set[str] = set()
    with open(csv_file, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            exp = (row.get("expression") or "").strip()
            if not exp or exp in seen:
                continue
            if (row.get("passing") or "").strip().lower() != "true":
                continue
            seen.add(exp)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                label = AnnotationLabel.from_string(exp)
            rows.append(
                {
                    "string": exp,
                    "dict": label.to_dict(),
                    "label_abbrev": label.to_label(abbreviate=True),
                    "label_full": label.to_label(abbreviate=False),
                }
            )
    return rows


def export(target: str, output: Optional[str] = None, csv_file: Optional[str] = None) -> Path:
    if target == "schema":
        return _write_json(json_schema(), output, "schema.json")
    if target == "vocab":
        return _write_json(vocab(), output, "vocab.json")
    if target == "corpus":
        if not csv_file:
            raise ValueError("export corpus requires -c/--csv pointing at a test_cases CSV.")
        return _write_json(export_corpus_rows(csv_file), output, "corpus.json")
    raise ValueError(f"Unknown export target {target!r}. Choose from: schema, vocab, corpus.")


def migrate_json_file(json_path: str | Path, output: Optional[str] = None) -> Optional[Path]:
    """Convert one TiLiA JSON's HIERARCHY labels into a structured ``.form.yaml`` sidecar.

    Returns the written path, or None if the file has no HIERARCHY timeline. Labels that
    fail to parse are recorded with ``structured: null`` and an ``error`` message.
    """
    import yaml  # lazy: only migration needs YAML output

    json_path = Path(json_path)
    timelines_out: list[dict] = []
    failures: list[tuple[str, str]] = []

    for tl_props, _media, df in iter_timeline_components(json_path, kinds={HIERARCHY}):
        labels = []
        for _, comp in df.iterrows():
            raw = comp.get("label")
            raw = "" if raw is None else str(raw)
            entry: dict = {
                "raw": raw,
                "start": _num(comp.get("start")),
                "end": _num(comp.get("end")),
                "level": _int(comp.get("level")),
                "start_measure": _int(comp.get("start_measure")),
                "end_measure": _int(comp.get("end_measure")),
                "structured": None,
                "error": None,
            }
            if raw.strip():
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        entry["structured"] = AnnotationLabel.from_string(raw).to_dict()
                except Exception as e:  # noqa: BLE001 — record and continue
                    entry["error"] = f"{type(e).__name__}: {e}"
                    failures.append((raw, entry["error"]))
            labels.append(entry)
        timelines_out.append({"timeline": tl_props.get("name"), "labels": labels})

    if not timelines_out:
        return None

    doc = {"source": json_path.name, "timelines": timelines_out}
    out_path = _resolve_yaml_path(json_path, output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)

    n = sum(len(t["labels"]) for t in timelines_out)
    print(f"Wrote {out_path}  ({n} labels, {len(failures)} unparseable)")
    for raw, err in failures:
        print(f"    ! {raw!r}: {err}")
    return out_path


def migrate(
    json_file: Optional[str] = None,
    json_dir: Optional[str] = None,
    output: Optional[str] = None,
    verbose: bool = False,
) -> list[Path]:
    if not json_file and not json_dir:
        raise ValueError("migrate requires -j/--json or -d/--directory.")
    written: list[Path] = []
    targets: list[Path] = []
    if json_file:
        targets.append(Path(json_file))
    if json_dir:
        targets.extend(sorted(Path(json_dir).rglob("*.json")))
    for path in targets:
        if path.name.endswith(".form.yaml"):
            continue
        try:
            result = migrate_json_file(path, output=output)
        except Exception as e:  # noqa: BLE001
            print(f"Failed to migrate {path}: {e}")
            continue
        if result is not None:
            written.append(result)
        elif verbose:
            print(f"Skipping {path}: no HIERARCHY_TIMELINE.")
    return written


def _resolve_yaml_path(json_path: Path, output: Optional[str]) -> Path:
    default_name = json_path.stem + ".form.yaml"
    if output is None:
        return json_path.with_name(default_name)
    out = Path(output)
    if out.suffix in {".yaml", ".yml"}:
        return out
    return out / default_name


def _num(value) -> Optional[float]:
    try:
        if value is None:
            return None
        f = float(value)
        return None if f != f else f  # drop NaN
    except (TypeError, ValueError):
        return None


def _int(value) -> Optional[int]:
    f = _num(value)
    return None if f is None else int(f)
