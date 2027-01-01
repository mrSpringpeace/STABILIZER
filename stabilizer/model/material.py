"""Materiály: pevnosti a modul v MPa, tloušťka polotovaru v mm, zdroj hodnot."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FORMS = ("sheet", "extrusion", "bar", "forging", "steel")
CLADS = ("", "1230", "7072", "6053")           # plátování: žádné, 2024, 7075, 2014
DEFAULT_N = 20.0                               # Niu, str. 457: když tvar křivky není znám


@dataclass(frozen=True)
class Material:
    name: str
    form: str
    clad: str
    low: float                                 # tloušťka polotovaru od, do [mm]; 0 = bez meze
    high: float
    e: float
    nu: float
    ftu: float
    fty: float
    fcy: float
    fsu: float
    core: float                                # Fcy jádra plátovaného plechu, jinak stejné jako fcy
    n: float = DEFAULT_N                       # exponent Ramberga a Osgooda v tlaku
    source: str = ""
    n_source: str = ""                         # prázdné = n není z křivky

    @property
    def span(self) -> str:
        if not self.high:
            return f"> {self.low:g} mm" if self.low else ""
        return f"{self.low:g}–{self.high:g} mm" if self.low else f"≤ {self.high:g} mm"

    @property
    def title(self) -> str:
        return f"{self.name}, {self.span}" if self.span else self.name

    @property
    def steel(self) -> bool:
        return self.form == "steel"


def material_from(data: dict) -> Material:
    known = {k: data[k] for k in Material.__dataclass_fields__}
    texts = ("name", "form", "clad", "source", "n_source")
    if not all(isinstance(known[k], str) for k in texts) or known["form"] not in FORMS or known["clad"] not in CLADS:
        raise ValueError("material")
    for key, value in known.items():
        if key in texts:
            continue
        if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < 1e6 or (
                value == 0 and key not in ("low", "high")):
            raise ValueError("material")
        known[key] = float(value)
    if known["nu"] >= 0.5 or known["n"] < 1 or known["fty"] > known["ftu"]:
        raise ValueError("material")
    return Material(**known)


@lru_cache(maxsize=1)
def library() -> tuple[Material, ...]:
    path = Path(__file__).parents[1] / "data" / "materials.json"
    return tuple(material_from(m) for m in json.loads(path.read_text(encoding="utf-8")))


GAP = 0.013                                    # mezera mezi rozsahy: tabulky mají palce na tři místa, t se k nim zaokrouhlí


def stock(material: Material, thickness: float) -> Material | None:
    """Týž materiál pro tloušťku nad mezí jeho polotovaru; None, když ho knihovna nemá."""
    if not material.high or thickness <= material.high + GAP:
        return material
    same = (m for m in library() if (m.name, m.form, m.clad) == (material.name, material.form, material.clad))
    return next((m for m in same if m.low - GAP <= thickness and (not m.high or thickness <= m.high + GAP)), None)


def find(name: str, thickness: float) -> Material:
    """Materiál knihovny, jehož polotovar má danou tloušťku."""
    return next(m for m in library() if m.name == name and m.low - 0.05 <= thickness and (not m.high or thickness <= m.high + GAP))
