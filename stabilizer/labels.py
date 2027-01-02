"""Názvy stavů a psaní čísel, společné pro okno i protokol."""
from __future__ import annotations

import math

from .calc.result import BAD, BEYOND, OK, ONSET, OPEN, ULTIMATE
from .i18n import N_, Note, tr
from .model.project import ROUNDED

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
    return "> 99" if rf >= 100 else f"{math.floor(rf / ROUNDED * 100 + 1e-9) / 100:.2f}"


def state_text(state: str) -> str:
    return tr(STATES[state])


# Co program neumí poznat ze zadání a musí ověřit člověk; prázdný klíč platí pro všechny díly.
ASSUMED: dict[str, tuple[Note, ...]] = {
    "plate": (N_("Podepřené okraje zůstanou rovné a vetknuté se nenatočí. Co je drží, posuďte zvlášť."),
              N_("Přetlak u zakřivené desky v daném stavu opravdu působí. Stav bez přetlaku posuďte zvlášť.")),
    "profile": (N_("Prut není prohnutý víc, než je zadané, a síla působí v těžišti. Prohnutí o 1/500 délky ubere štíhlému prutu i pětinu "
                   "únosnosti."),
                N_("Konce s c nad 1 drží v natočení, zkroucení i deplanaci. Když to není jisté, zadejte c = 1."),
                N_("Trubka je po délce uzavřená. Řídce nýtovaný nebo bodovaný podélný šev to nezaručí.")),
    "web": (N_("Ohyb nosníku nesou pásnice. Ve stojině, která se s nimi ohýbá, přijde boulení dřív."),
            N_("Lem a prolis mají rozměry podle výpočtového listu a nejsou prasklé."),
            N_("Nýty v pásnicích program neposuzuje. U otvorů s lemem je smykový tok, který musí unést, ve výpočtovém listu.")),
    "girder": (N_("Do výztuh nevstupují síly z kování, závěsů a podpor. Přičtěte je a výztuhu posuďte zvlášť."),
               N_("Diagonální tah má na všech stranách pole o co se opřít. Přerušená pásnice, spoj nebo výřez vedle pole to mění.")),
    "panel": (N_("Zatížení je rozdělené mezi potah a výztuhy podle tuhosti. U konce výztuhy a u spoje nese potah víc, posuďte ho zvlášť."),
              N_("Nýty přenesou do výztuhy její podíl síly. Jejich střih program neposuzuje."),
              N_("Výztuhy i pole se pravidelně opakují a žebra nebo přepážky zůstanou na místě.")),
    "": (N_("Každá tloušťka je jeden plech. Tloušťky snýtovaných plechů nesčítejte, dva volné plechy se pružně boulí nejvýš "
            "při čtvrtině zatížení."),
         N_("Tloušťka je nejmenší skutečná. Rovná deska o 5 % tenčí unese do pružného vyboulení o 14 % menší tok, plátovaná ještě méně."),
         N_("Výpočet nezahrnuje teplotu, vnitřní pnutí z výroby, únavu ani opakované boulení.")),
}
