"""Soubor projektu ``.stab`` (JSON)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

from ..model.material import material_from
from ..model.project import KINDS, ONSETS, Case, Part, Project

FORMAT, VERSION = "stabilizer", 1


class FileError(ValueError):
    """Důvod je text k překladu."""


def to_text(project: Project) -> str:
    data = asdict(project)
    data["parts"] = [{"kind": p.KIND, **asdict(p)} for p in project.parts]
    return json.dumps({"format": FORMAT, "version": VERSION, **data}, ensure_ascii=False, indent=1) + "\n"


def save(path: Path, project: Project) -> None:
    """Zapíše vedle a přejmenuje, takže při chybě zůstane původní soubor."""
    draft = path.with_name(path.name + ".tmp")
    text = to_text(project)
    try:
        from_data(json.loads(text))
    except FileError:
        raise FileError("Zadání obsahuje hodnotu, kterou by program znovu neotevřel.") from None
    try:
        draft.write_text(text, encoding="utf-8")
        os.replace(draft, path)
    except OSError:
        draft.unlink(missing_ok=True)
        raise


def load(path: Path) -> Project:
    if path.stat().st_size > 200_000_000:
        raise FileError("Není to soubor programu STABILIZER.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise FileError("Není to soubor programu STABILIZER.") from None
    return from_data(data)


def from_data(data: object) -> Project:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise FileError("Není to soubor programu STABILIZER.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise FileError("Soubor je z novější verze programu.")
    try:
        return Project(**_plain(data, Project, {"parts"}), parts=tuple(_part(p) for p in data["parts"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise FileError("Soubor je poškozený.") from None


def _part(data: dict) -> Part:
    kind = KINDS[data["kind"]]
    cases = tuple(Case(**_plain(c, Case, {"loads"}), loads=tuple(_number(v) for v in c["loads"])) for c in data["cases"])
    if any(len(c.loads) != len(kind.LOADS) for c in cases):
        raise ValueError("loads")
    part = kind(**_plain(data, kind, {"material", "cases"}), material=material_from(data["material"]), cases=cases)
    if part.onset not in ONSETS or not part.is_sound():
        raise ValueError("part")
    return part


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not abs(value) <= 1e12:
        raise ValueError("number")
    return float(value)


def _plain(data: dict, kind: type, skip: set[str]) -> dict:
    """Jednoduché hodnoty se zkontrolovaným typem."""
    out = {}
    for f in fields(kind):
        if f.name in skip:
            continue
        value = data[f.name]                         # tichá výchozí hodnota by mohla změnit výsledek
        if str(f.type) == "float":
            value = _number(value)
        elif str(f.type) == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f.name)
        elif str(f.type).startswith("tuple"):
            if any(len(row) != 5 for row in value):
                raise ValueError(f.name)
            value = tuple(tuple(_number(v) for v in row) for row in value)
        elif not isinstance(value, {"str": str, "bool": bool}[str(f.type)]):
            raise ValueError(f.name)
        out[f.name] = value
    return out
