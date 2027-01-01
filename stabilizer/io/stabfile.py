"""Soubor projektu ``.stab`` (JSON)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

from ..model.material import material_from
from ..model.project import KINDS, ONSETS, Case, Part, Project

FORMAT, VERSION = "stabilizer", 10
ADDED = {2: {"plate": {"radius": 0.0, "rivets": "", "pitch": 0.0}},   # co přibylo ve které verzi souboru a co to znamenalo dřív
         3: {"panel": {"cm": 2.0, "cs": 3.5}},
         4: {"panel": {"rib": 0.0}},
         5: {"girder": {"crush": 0.0, "modulus": 0.0, "end": "", "bay": 0.0, "bay_t": 0.0, "bay_h": 0.0, "post": 0.0, "post_out": 0.0,
                        "post_in": 0.0, "post_w": 0.0, "post_crush": 0.0}},
         6: {"plate": {"jx": 0.0, "ix": 0.0, "jy": 0.0, "iy": 0.0, "shared": True}},
         7: {"panel": {"radius": 0.0, "floating": False, "hoop": 0.0}},
         8: {"girder": {"hole": "", "d": 0.0, "ring": 0.0, "ring_t": 0.0, "hold": 0.0}},
         9: {"profile": {"bow": 0.0}},
         10: {}}
LOADED = {3: {"panel": 2}, 5: {"girder": 1}, 10: {"plate": 1}}           # kolik složek zatížení přibylo na konci, dřív byly nulové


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
        if not data["parts"]:
            raise ValueError("parts")
        return Project(**_plain(data, Project, {"parts"}), parts=tuple(_part(_upgraded(p, data["version"])) for p in data["parts"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise FileError("Soubor je poškozený.") from None


def _upgraded(data: dict, version: int) -> dict:
    """Díl ze starší verze souboru s hodnotami, které tehdy platily."""
    for added, kinds in ADDED.items():
        if version < added:
            data = {**kinds.get(data["kind"], {}), **data}
            more = LOADED.get(added, {}).get(data["kind"], 0)
            if added == 5 and data["kind"] == "girder":
                data = {"chord": data["material"], **data}            # pásnice materiál neměly; bez cripplingu se neposoudí
            data["cases"] = [{**c, "loads": [*c["loads"], *[0.0] * more]} for c in data["cases"]]
    return data


def _part(data: dict) -> Part:
    kind = KINDS[data["kind"]]
    cases = tuple(Case(**_plain(c, Case, {"loads"}), loads=tuple(_number(v) for v in c["loads"])) for c in data["cases"])
    if not cases or any(len(c.loads) != len(kind.LOADS) for c in cases):
        raise ValueError("loads")
    materials = {f.name: material_from(data[f.name]) for f in fields(kind) if str(f.type) == "Material"}
    part = kind(**_plain(data, kind, {"cases", *materials}), **materials, cases=cases)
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
