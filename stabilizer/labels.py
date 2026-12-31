"""Názvy stavů a psaní čísel, společné pro okno i protokol."""
from __future__ import annotations

import math

from .calc.result import BAD, BEYOND, OK, ONSET, OPEN, ULTIMATE
from .i18n import tr

STATES = {OK: "vyhovuje", BAD: "nevyhovuje", BEYOND: "mimo platnost metody", OPEN: "neposouzeno"}
MARKS = {OK: "●", BAD: "●", BEYOND: "◆", OPEN: "○"}
TRACKS = {ONSET: "Počátek boulení", ULTIMATE: "Konečné porušení"}
FORMS = {"sheet": "plech a deska", "extrusion": "protlačovaný profil", "bar": "tyč", "forging": "výkovek", "steel": "ocel"}
ONSETS = {"": "nezvoleno", "ultimate": "početního zatížení", "limit": "provozního zatížení", "percent": "podílu provozního zatížení"}
EDGES = {"S": "kloub", "C": "vetknutí", "F": "volný", "E": "výztuha"}
SECTIONS = {"U": "U, i s lemy", "Z": "Z, i s lemy", "L": "L", "T": "T", "I": "I", "H": "klobouk", "O": "obdélníková trubka",
            "own": "vlastní"}
HOLES = {"flanged": "kruhový s lemem 45°", "beaded": "kruhový s prolisem", "round": "kruhový bez lemu", "slot": "podlouhlý bez lemu",
         "rect": "obdélníkový bez lemu"}
RIVETS = {"": "nejsou", "universal": "univerzální hlava", "brazier": "nízká půlkulatá hlava", "countersunk": "zapuštěná hlava"}
GAP = "\u202f"


def source_texts() -> list[str]:
    return [t for group in (STATES, TRACKS, FORMS, ONSETS, EDGES, SECTIONS, HOLES, RIVETS) for t in group.values()]


def rf_text(rf: float | None) -> str:
    """Dvě desetinná místa dolů, aby 0,998 nevypadalo jako 1,00."""
    if rf is None:
        return "–"
    return "> 99" if rf >= 100 else f"{math.floor(rf * 100 + 1e-9) / 100:.2f}"


def state_text(state: str) -> str:
    return tr(STATES[state])
