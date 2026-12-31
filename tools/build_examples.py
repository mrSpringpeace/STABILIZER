"""Zapíše příklady do složky examples."""
from pathlib import Path

from stabilizer.io.stabfile import save
from stabilizer.model.material import Material, find
from stabilizer.model.project import Case, Panel, Plate, Profile, Project, Web

ROOT = Path(__file__).resolve().parents[1]
KSI, INCH = 6.894757293168, 25.4
FLOW = KSI * INCH


def book(name: str, e: float, fcy: float, n: float, clad: str, page: str) -> Material:
    """Materiál tak, jak ho zadává kniha; pevnosti, které příklad nepotřebuje, jsou z MIL-HDBK-5J."""
    return Material(name, "sheet", clad, 0.0, 0.0, e * 1000 * KSI, 0.33, 59 * KSI, 39 * KSI, fcy * KSI, 37 * KSI, fcy * KSI, n,
                    f"Niu, {page}", "")


def niu() -> Project:
    thin = book("Al, E = 10·10⁶ psi", 10, 39, 20, "", "p. 462")
    clad = book("2024-T3 Alclad (Niu)", 10.5, 39, 17, "1230", "p. 463")

    def case(name: str, *loads: float) -> Case:
        return Case(name, tuple(round(v * FLOW, 4) for v in loads))
    small = dict(material=thin, a=8 * INCH, b=6 * INCH, t=round(0.04 * INCH, 4), onset="ultimate")
    large = dict(material=clad, a=9 * INCH, b=3 * INCH, t=round(0.125 * INCH, 4), onset="ultimate")
    return Project((
        Plate(name="Str. 462: deska 8 × 6 × 0,04 in", cases=(
            case("tlak", 0.05, 0, 0, 0), case("smyk", 0, 0, 0, 0.1), case("ohyb v rovině", 0, 0.3, 0, 0)), **small),
        Plate(name="Str. 463: deska 9 × 3 × 0,125 in", cases=(
            case("tlak", 3, 0, 0, 0), case("smyk", 0, 0, 0, 1), case("tlak a smyk", 3, 0, 0, 1)), **large)), "Niu")


def fields() -> Project:
    return Project((
        Plate(name="Pole potahu", material=find("2024-T3 Alclad", 0.8), a=250.0, b=100.0, t=0.8, onset="limit",
              reason="hladkost povrchu křídla", cases=(Case("Stav 1", (6.0, 0.0, 0.0, 3.0)), Case("Stav 2", (2.0, 0.0, -1.0, 6.0)))),
        Plate(name="Pole stojiny", material=find("2024-T3", 1.0), a=180.0, b=120.0, t=1.0, onset="ultimate",
              reason="stojina bez diagonálního tahu",
              cases=(Case("Stav 1", (0.0, 8.0, 0.0, 30.0)), Case("Stav 2", (4.0, 20.0, 0.0, 12.0)))),
        Plate(name="Příruba s volným okrajem", material=find("2024-T3", 1.6), a=300.0, b=22.0, t=1.6, edges="SSSF", onset="ultimate",
              reason="příruba nese tlak i po vyboulení stojiny", cases=(Case("Stav 1", (150.0, 0.0, 0.0, 0.0)),))), "Potah")


def profiles() -> Project:
    bar = Material("7075-T6 (Niu)", "extrusion", "", 0.0, 0.0, 10500 * KSI, 0.33, 78 * KSI, 70 * KSI, 70 * KSI, 41 * KSI, 70 * KSI, 20,
                   "Niu, p. 445", "")
    zed = tuple(tuple(round(v * INCH, 4) for v in w) for w in ((-0.83, 1.34, -0.83, 1.8, 0.1), (-0.83, 1.8, 0, 1.8, 0.08),
                                                              (0, 1.8, 0, 0, 0.1), (0, 0, 1.05, 0, 0.16)))
    return Project((
        Profile(name="Sloupek U s lemy", material=find("2024-T3", 1.0), shape="U", h=60.0, b1=40.0, c1=10.0, c2=10.0, tw=1.0, length=600.0,
                onset="limit", reason="bez viditelných vln v provozu",
                cases=(Case("Stav 1", (8000.0, 0.0, 0.0)), Case("Stav 2", (4000.0, 60.0, 0.0)))),
        Profile(name="Str. 445: protlačované Z", material=bar, shape="own", h=50.0, b1=25.0, tw=2.0, walls=zed, length=300.0,
                onset="ultimate", cases=(Case("tlak", (90000.0, 0.0, 0.0)),)),
        Profile(name="Klobouková výztuha", material=find("2024-T3", 1.2), shape="H", h=30.0, b1=28.0, b2=16.0, tw=1.2, length=450.0,
                onset="ultimate", reason="výztuha drží okraj potahu",
                cases=(Case("Stav 1", (9000.0, 0.0, 0.0)), Case("Stav 2", (5000.0, 40.0, 0.0)))),
    ), "Profily")


def curved() -> Project:
    clad = book("2024-T3 Alclad (Niu)", 10.5, 39, 17, "1230", "p. 463")
    return Project((
        Plate(name="Str. 468: deska R = 50 in", material=clad, a=9 * INCH, b=3 * INCH, t=round(0.125 * INCH, 4), radius=50 * INCH,
              onset="ultimate", cases=(Case("tlak", (round(3 * FLOW, 4), 0.0, 0.0, 0.0)),
                                       Case("smyk", (0.0, 0.0, 0.0, round(2 * FLOW, 4))))),
        Plate(name="Potah trupu", material=find("2024-T3 Alclad", 1.0), a=400.0, b=150.0, t=1.0, radius=900.0, rivets="countersunk",
              pitch=18.0, onset="limit", reason="hladkost povrchu trupu",
              cases=(Case("Stav 1", (12.0, 0.0, 0.0, 9.0)), Case("Stav 2", (-10.0, 0.0, -30.0, 20.0)))),
    ), "Křivé desky")


def panels() -> Project:
    def metal(name: str, form: str, e: float, n: float) -> Material:      # tabulka cripplingu na str. 636 počítá s Fcy 67 ksi
        return Material(name, form, "", 0.0, 0.0, e * 1000 * KSI, 0.33, 80 * KSI, 70 * KSI, 67 * KSI, 45 * KSI, 67 * KSI, n,
                        "Niu, p. 633, 636", "")
    stringer = ((-1.01, 0, 0, 0, 0.108), (0, 0, 1.01, 0, 0.108), (0, 0, 0, 1.888, 0.096), (0, 1.888, -0.75, 1.888, 0.096))
    return Project((
        Panel(name="Str. 633: panel s výztuhou J", material=metal("7075-T6 (Niu)", "extrusion", 10.7, 22),
              skin=metal("7075-T651 (Niu)", "sheet", 10.5, 12), shape="own", h=50.0, b1=50.0, tw=2.4,
              walls=tuple(tuple(round(v * INCH, 4) for v in w) for w in stringer), length=30 * INCH, t=0.155 * INCH, b=5.08 * INCH, c=1.5,
              rivets="countersunk", pitch=round(0.94 * INCH, 3), d=round(0.1875 * INCH, 4), offset=round(0.57 * INCH, 3), pull=5836.0,
              onset="ultimate", reason="kniha počátek boulení potahu nepředepisuje",
              cases=(Case("N = 10 000 lb/in", (round(10 * FLOW, 3), 0.0, 0.0)),
                     Case("N = 9 000 lb/in, w = 50 lb/in", (round(9 * FLOW, 3), 0.0, round(50 / 5.08 * KSI, 2))))),
        Panel(name="Panel křídla, výztuha Z", material=find("7075-T6", 1.6), skin=find("2024-T3", 1.6), shape="Z", h=32.0, b1=16.0, b2=18.0,
              tw=1.6, length=350.0, t=1.6, b=90.0, pitch=20.0, d=4.0, pull=2000.0, onset="limit",
              reason="potah se v provozu smí vlnit až nad provozním zatížením",
              cases=(Case("Stav 1", (200.0, 20.0, -20.0)), Case("Stav 2", (-250.0, 25.0, 30.0)))),
        Panel(name="Panel trupu, klobouk", material=find("2024-T3", 1.0), skin=find("2024-T3", 1.0), shape="H", h=25.0, b1=20.0, b2=14.0,
              tw=1.0, length=500.0, t=1.0, b=130.0, pitch=18.0, d=4.0, pull=1500.0, onset="percent", percent=40.0,
              reason="potah smí po vyboulení nést dál", cases=(Case("Stav 1", (170.0, 0.0, 0.0)), Case("Stav 2", (30.0, 12.0, -40.0)))),
    ), "Panely")


def webs() -> Project:
    return Project((
        Web(name="Str. 536: lemované otvory", material=find("7075-T6", 1.016), h=round(2.7 * INCH, 3), t=1.016, b=76.2, d=38.1,
            onset="percent", percent=70.0, reason="kniha počátek boulení neposuzuje",
            cases=(Case("q = 350 lb/in", (round(0.35 * FLOW, 4),)),)),
        Web(name="Žebro s prolisovanými otvory", material=find("2024-T3 Alclad", 0.8), h=110.0, t=0.8, b=90.0, hole="beaded", d=36.0,
            onset="limit", reason="bez viditelných vln v provozu", cases=(Case("Stav 1", (10.0,)), Case("Stav 2", (-8.0,)))),
        Web(name="Výřez pro táhlo", material=find("2024-T3", 1.6), h=180.0, t=1.6, b=260.0, hole="rect", d=110.0, height=80.0, radius=15.0,
            row=False, onset="ultimate", reason="výřez nemá lem ani výztuhu", cases=(Case("Stav 1", (18.0,)),)),
    ), "Stojiny")


EXAMPLES = {"niu_plates.stab": niu, "skin_fields.stab": fields, "curved.stab": curved, "profiles.stab": profiles, "webs.stab": webs,
            "panels.stab": panels}

if __name__ == "__main__":
    (ROOT / "examples").mkdir(exist_ok=True)
    for name, build in EXAMPLES.items():
        save(ROOT / "examples" / name, build())
