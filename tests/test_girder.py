"""Stojina s výztuhami: příklady a zkoušky z NACA TN 2661 a z Niua, kap. 12.4."""
from dataclasses import replace

import pytest

from stabilizer.calc import girder, panel
from stabilizer.calc import tension as dt
from stabilizer.calc.girder import Tensioned
from stabilizer.calc.result import BAD, BEYOND, OK, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import find
from stabilizer.model.project import Case, Girder, Panel, Plate, Project

KSI, INCH, KIP = 6.894757293168, 25.4, 4448.2216
RULES = Project(())


def beam(material="2024-T3", web="", **sizes) -> Girder:
    """Stojina s úhelníkem, rozměry v palcích."""
    plain = {k: v for k, v in sizes.items() if isinstance(v, bool | str) or k in ("cap", "stiff", "q")}
    size = {k: v * INCH for k, v in sizes.items() if k not in plain}
    q = plain.pop("q") * KIP / INCH
    plain["cap"] *= INCH ** 2
    plain["stiff"] *= INCH ** 4
    return Girder(name="N", material=find(material, size["tw"]), skin=find(web or material, size["t"]), cases=(Case("1", (q, 0.0)),),
                  chord=find(material, min(size["tf"], 3.0)), end="inner", shape="L", pitch=size["b"] / 8, **plain, **size)


# Zpráva dává plochu, poloměr setrvačnosti a ωd přímo. Rozměry úhelníku a pásnic jsou zvolené tak, aby vyšly stejně:
# A = 0,353 in², ρ = 0,351 in, ωd = 1,20. Nýty dvojice mají dohromady 4,65 kip.
FIRST = beam(double=True, q=30.3 / 41.4, h=0.7016, b1=0.625, tw=0.1706, t1=0.125, t=0.039, b=20.0, depth=41.4, length=38.6, clear=37.1,
             cap=20.0, stiff=17.4, tf=0.25)
FIRST = replace(FIRST, cut=4.65 * KIP * FIRST.pitch / FIRST.length)
SECOND = beam(q=34.5 / 11.58, h=0.625, b1=0.625, tw=0.1283, t=0.1043, b=7.0, depth=11.58, length=9.875, clear=9.875, cap=2.32, stiff=1.474,
              tf=0.375)
NIU = beam("7075-T6", q=2.483, h=1.0, b1=1.0, tw=0.125, t=0.085, b=8.0, depth=12.08, length=10.4, clear=9.7, cap=0.918, stiff=1.2,
           tf=0.156, twin=False)


def state(part: Girder) -> tuple[Tensioned, dict]:
    sheet = girder._start(part, part.cases[0].loads[0])
    q = min(girder.onset(sheet, part)[:2])
    return Tensioned(part, part.cases[0].loads[0], q), sheet.values


def test_first_naca_example():
    """Nosník I-40-4Da: oboustranné úhelníky, porušil se vzpěrem výztuhy."""
    now, v = state(FIRST)
    assert (v["R_h"], v["R_d"]) == pytest.approx((1.62, 1.62), abs=0.001)
    assert v["F_s"] / KSI == pytest.approx(0.416, rel=0.03)
    assert (now.area / INCH ** 2, now.radius / INCH) == pytest.approx((0.353, 0.351), rel=0.002)
    k, s = now.k(1), now.upright(1) / KSI
    assert k == pytest.approx(0.680, abs=0.005)
    assert s == pytest.approx(16.9, rel=0.025)
    assert now.top(1) / now.upright(1) == pytest.approx(1.14, abs=0.01)
    assert now.forced(1) / KSI == pytest.approx(24.0, rel=0.02)
    assert now.shear(1) / KSI == pytest.approx(19.2, rel=0.02)
    assert dt.allowed(FIRST.skin, k) / KSI == pytest.approx(22.0 * FIRST.skin.ftu / KSI / 62, rel=0.01)


def test_first_example_fails_as_a_column():
    """Zpráva: dovolené napětí 16,5 · 0,944 = 15,5 ksi, zkouška skončila při 16,9 ksi. RF při zatížení ze zkoušky nesmí být nad 1."""
    now, _ = state(FIRST)
    assert 8.56 < now.shearing(1) / KIP < 1.12 * 8.56            # náhradní úhelník má jiný statický moment, zpráva 8,56 kip
    assert now.column(1) / KSI == pytest.approx(16.5, rel=0.02) and now.split(1) == pytest.approx(0.944, abs=0.02)
    checks = {c.key: c for c in girder.check(FIRST, FIRST.cases[0].loads, RULES)}
    found = {k: c.rf for k, c in checks.items() if c.rf and k != "rivets"}                     # rozteč nýtů zpráva neuvádí
    assert min(found, key=found.get) == "column"
    assert 0.88 < found["column"] < 1 and checks["column"].state == BAD


def test_second_naca_example():
    """Nosník V-12-10S: jednostranný úhelník, stojina se vyboulí až v plasticitě."""
    now, v = state(SECOND)
    assert v["R_h"] == pytest.approx(0.93, abs=0.01) and v["R_d"] == pytest.approx(1.62, abs=0.001)
    assert v["F_s_el"] / KSI == pytest.approx(16.55, rel=0.02)
    assert now.effective / INCH ** 2 == pytest.approx(0.0497, rel=0.06)
    assert now.k(1) == pytest.approx(0.123, abs=0.015)
    assert now.upright(1) / KSI == pytest.approx(6.48, rel=0.12)
    assert now.forced(1) / KSI == pytest.approx(7.0, rel=0.08)


def test_niu_example():
    """Niu, str. 498–502. Kritické napětí bere kloubové okraje, proto se sem dosadí jeho hodnota."""
    now = Tensioned(NIU, 2.483 * KIP / INCH, 8.772 * KSI * NIU.t)
    assert now.area / INCH ** 2 == pytest.approx(0.234, rel=0.01)
    assert now.effective / INCH ** 2 == pytest.approx(0.104, rel=0.04)
    assert now.k(1) == pytest.approx(0.25, abs=0.01)
    assert now.upright(1) / KSI == pytest.approx(12.269, rel=0.08)
    assert now.forced(1) / KSI == pytest.approx(15.0, rel=0.04)
    assert now.shear(1) / KSI == pytest.approx(29.387, rel=0.01)
    assert dt.allowed(NIU.skin, 0.25) / NIU.skin.ftu == pytest.approx(29.7 / 72, rel=0.001)
    assert now.edge(1) == pytest.approx(2.740 * KIP / INCH, rel=0.01)


POST = dict(bay=80.0, bay_t=3.0, post=400.0, post_out=4e4, post_in=9e4, post_w=5e3, post_crush=200.0)


@pytest.mark.parametrize("end", ["post", "bay"])
@pytest.mark.parametrize("part", [FIRST, SECOND, NIU])
def test_rf_is_a_load_multiplier(part, end):
    """Se zatížením vynásobeným RF vyjde rezerva jedna."""
    part = replace(part, rivets="universal", seam=1e6, joint=1e9, pull=1e6, cut=1e6, crush=200.0, modulus=5000.0, end=end, **POST)
    q, m = part.cases[0].loads[0], 3000.0
    found = girder.check(part, (q, m), RULES)[1:]
    assert {"chord", "end"} <= {c.key for c in found}
    for check in found:
        again = next(c for c in girder.check(part, (q * check.rf, m * check.rf), RULES) if c.key == check.key)
        assert again.rf == pytest.approx(1, abs=1e-6), check.key


def test_limits():
    project = Project((FIRST,))
    load = FIRST.cases[0].loads
    for change, word in (({"skin": find("6061-T6", 1.0)}, "2024-T3"), ({"rivets": "countersunk"}, "zapuštěné"),
                         ({"b": 1200.0}, "b/he"), ({"stiff": 100.0}, "ωd")):
        checks = girder.check(replace(FIRST, **change), load, project)
        assert checks[-1].state == BEYOND, change
        text = checks[-1].reason
        assert word in text[0] or word in str(text[1])


def test_unbuckled_web_needs_no_tests():
    """Slabě zatížená stojina ze slitiny bez zkoušek se posoudí jen do vyboulení."""
    part = replace(FIRST, skin=find("6061-T6", 1.0), material=find("6061-T6", 3.0), t=3.0, tw=3.0, seam=100.0)
    checks = {c.key: c for c in girder.check(part, (10.0, 0.0), RULES)}
    assert set(checks) == {"onset", "web", "rivets", "chord"}
    assert checks["web"].rf <= checks["web"].sheet.values["x_cr"] and checks["web"].state == OK


def test_soft_uprights_do_not_hold():
    part = replace(FIRST, double=False, h=4.0, b1=6.0, tw=0.6, tf=6.0, skin=find("2024-T3", 0.99), t=0.99)
    checks = {c.key: c for c in girder.check(part, FIRST.cases[0].loads, RULES)}
    assert checks["general"].state == BAD and "crippling" not in checks


def test_rivets_stay_open_without_strength():
    checks = {c.key: c for c in girder.check(FIRST, FIRST.cases[0].loads, RULES)}
    assert checks["rivets"].state == BAD and checks["rivets"].rf < 1                            # plech se mezi nýty vyboulí i tak
    dense = {c.key: c for c in girder.check(replace(FIRST, pitch=25.4), FIRST.cases[0].loads, RULES)}
    assert dense["rivets"].state == OPEN
    weak = replace(FIRST, seam=1e6, joint=1e9, pull=1e6, cut=100.0)
    assert {c.key: c.rf for c in girder.check(weak, FIRST.cases[0].loads, RULES)}["column"] < checks["column"].rf


def test_load_sign_does_not_matter():
    q = SECOND.cases[0].loads[0]
    assert [c.rf for c in girder.check(SECOND, (q, 5.0), RULES)] == [c.rf for c in girder.check(SECOND, (-q, -5.0), RULES)]


# ── pásnice a konec stojiny ─────────────────────────────────────────────────

INLB = 4.4482216 * 25.4 / 1000                 # in·lb na N·m
CAP = replace(NIU, crush=62.898 * KSI, modulus=0.6 / (2.563 - 0.959) * INCH ** 3, chord=replace(NIU.chord, ftu=82 * KSI, fcy=74 * KSI))


def test_niu_beam_cap():
    """Niu, str. 504: ohyb 50 498 psi, tah 4 642 psi, místní ohyb 2 855 in·lb a 7 632 psi, rezerva 0,03. Vlastní k je 0,233 místo 0,25."""
    now, _ = state(CAP)
    share = now.k(1) / 0.25
    check = girder.chord(now, 560000 * INLB, RULES, True)
    v = check.sheet.values
    assert v["s_b"] / KSI == pytest.approx(50.498, rel=0.001)
    assert v["s_F"] / KSI == pytest.approx(4.642 * share, rel=0.06)
    assert v["M_F"] / INLB == pytest.approx(2855 * share, rel=0.06)
    assert v["s_l"] / v["M_F"] == pytest.approx(7632 * KSI / 1000 / (2855 * INLB), rel=0.001)
    assert check.rf == pytest.approx(1.03, abs=0.01)


def test_cap_bending_alone():
    """Bez smyku zbude jen ohyb: M/(he·A) proti cripplingu a boulení stojiny, která se ohýbá s nosníkem."""
    found = girder.check(CAP, (0.0, 560000 * INLB), RULES)
    assert [c.key for c in found] == ["onset", "rivets", "chord"]
    assert found[2].rf == pytest.approx(62.898 / 50.498, rel=0.001)


@pytest.mark.parametrize("flow", [0.0, 4.0])
def test_beam_bending_buckles_the_web(flow):
    """Stojina se do vyboulení ohýbá s pásnicemi; násobek musí odpovídat samostatné desce se stejným napětím."""
    part = Girder(name="N", material=find("2024-T3", 2.0), skin=find("2024-T3", 1.0), cases=(Case("1", (flow, 3e4)),),
                  shape="L", h=30.0, b1=30.0, tw=2.0, length=380.0, pitch=20.0, depth=400.0, clear=360.0, t=1.0, b=320.0, cap=500.0,
                  stiff=2e5, tf=3.0,
                  chord=find("7075-T6", 3.0), crush=200.0, modulus=5000.0, end="inner", onset="ultimate")
    found = {c.key: c for c in girder.check(part, (flow, 3e4), RULES)}
    bend = 3e7 * 180 / (2 * 500 * 200 ** 2 + 400 ** 3 / 12)
    plate = Plate(name="D", material=part.skin, a=320.0, b=360.0, t=1.0, flow=False, onset="ultimate",
                  cases=(Case("1", (0.0, bend, 0.0, flow)),))
    alone = solve_part(Project((plate,)), plate).cases[0].checks[0]
    assert found["onset"].state == BAD and found["onset"].rf == pytest.approx(alone.rf, rel=0.01)
    assert found["chord"].rf == pytest.approx(200 * 400 * 500 / 3e7, rel=1e-6)
    assert found["onset"].rf < girder.check(part, (4.0, 0.0), RULES)[0].rf / 10


def test_niu_end_bay():
    """Niu, str. 525: tah 709 lb/in, přídavný tok 1 427 lb/in, největší tok 3 910 lb/in."""
    part = replace(NIU, end="bay", bay=3 * INCH, bay_t=0.085 * INCH, post=400.0, post_out=4e4, post_crush=300.0)
    now, _ = state(part)
    share = now.k(1) / 0.25 * 0.88 / now.tangent(1)
    v = girder.end(now, RULES).sheet.values
    flow = KIP / INCH / 1000
    assert v["w_h"] / flow == pytest.approx(709 * share, rel=0.01)
    assert v["q_h"] / flow == pytest.approx(1427 * share, rel=0.01)
    assert v["q_m"] / flow == pytest.approx(2483 + 1427 * share, rel=0.005)
    assert v["F_s_el"] / KSI == pytest.approx(44.666, rel=0.03)
    assert v["P_p"] == pytest.approx(v["w_h"] * part.length ** 2 / 8 / part.bay)


def test_end_post_bends_as_a_simple_beam():
    part = replace(NIU, end="post", **POST)
    now, _ = state(part)
    v = girder.end(now, RULES).sheet.values
    assert v["M_p"] > v["w_h"] * part.length ** 2 / 8000 and v["M_p"] < 1.1 * v["w_h"] * part.length ** 2 / 8000


def test_weaker_ends_have_less_reserve():
    def rf(**changes) -> float:
        part = replace(NIU, **{**POST, "end": "bay", **changes})
        return {c.key: c for c in girder.check(part, part.cases[0].loads, RULES)}["end"].rf
    assert rf() > rf(bay_t=2.2) and rf(bay_h=100.0) >= rf()
    assert rf(end="post") > rf(end="post", post_w=3e3) and rf(post=40.0) < rf()


def test_open_until_decided():
    """Bez údajů pásnice nebo bez rozhodnutí o konci stojiny díl nezezelená."""
    ready = replace(SECOND, seam=1e6, joint=1e9, pull=1e6, crush=200.0, modulus=5000.0, end="inner")
    loads = (SECOND.cases[0].loads[0] / 2, 100.0)

    def states(**changes) -> dict:
        return {c.key: c.state for c in girder.check(replace(ready, **changes), loads, RULES)}
    assert states()["chord"] == OK
    assert states(crush=0.0)["chord"] == OPEN
    q = SECOND.cases[0].loads[0]
    for end in ("", "post", "bay"):
        found = {c.key: c.state for c in girder.check(replace(ready, end=end), (q, 100.0), RULES)}
        assert found["end"] == OPEN, end


# ── potah panelu po vyboulení ───────────────────────────────────────────────

def test_cylinder_in_torsion():
    """NACA TN 2661, kap. 13, příklad 1: napětí podélníku 20,6 ksi, změřeno 20,2 ksi. Úhel a k jsou ze zprávy, válec je zakřivený."""
    k, tan = 0.63, 0.535
    assert k * 11.36 / tan / (0.0925 / (7.87 * 0.0253) + 0.5 * (1 - k)) == pytest.approx(20.6, rel=0.005)
    assert dt.peak(7.87 / 15, k) == pytest.approx(1.16, abs=0.005)
    assert dt.forced(find("2024-T3", 1.0), k, 1.6, False) / KSI == pytest.approx(22.3, rel=0.02)


def test_niu_fuselage_panel():
    """Niu, str. 518 a 519: průměrné napětí podélníku 9 652 psi, podíl nejvyššího 1,22, dovolené 26 000 psi."""
    assert dt.peak(6 / 20, 0.63) == pytest.approx(1.22, abs=0.005)
    assert dt.forced(find("7075-T6", 1.6), 0.63, 0.063 / 0.05, False) / KSI == pytest.approx(26, rel=0.02)
    field = dt.Field(10.7e6, 0.33, 10.5e6, 10.5e6, 0.372, 0.196 / 0.3)
    assert field.tangent(0.63, 1.0, 0.35) == pytest.approx(0.97, abs=0.05)     # rovný potah, Niu má s poloměrem 0,91


def buckled(**changes) -> Panel:
    base = dict(name="P", material=find("2024-T3", 1.6), skin=find("2024-T3", 0.8), cases=(Case("1", (40.0, 40.0, 0.0)),), shape="Z",
                h=30.0, b1=18.0, tw=1.6, length=400.0, t=0.8, b=120.0, pitch=16.0, d=4.0, rib=300.0, pull=5000.0)
    return Panel(**{**base, **changes})


def run(part: Panel, *loads: float) -> dict:
    return {c.key: c for c in panel.check(part, loads, RULES)}


@pytest.mark.parametrize("loads", [(40.0, 40.0, 0.0), (0.0, 40.0, 0.0), (-60.0, 40.0, 0.0), (30.0, 30.0, 10.0)])
def test_panel_rf_is_a_load_multiplier(loads):
    part = buckled()
    found = run(part, *loads)
    assert found["onset"].sheet.values["x_cr"] < 1
    for key in ("shear", "skin"):
        again = run(part, *(v * found[key].rf for v in loads))
        assert again[key].rf == pytest.approx(1, abs=1e-4), key


def test_panel_shear_takes_from_compression():
    """Přidaný smyk sníží rezervu výztuhy, bez smyku zůstane jen tlak."""
    part = buckled()
    alone = min(c.rf for c in run(part, 40.0, 0.0, 0.0).values() if c.rf and c.key not in ("onset", "stringer"))
    rf = [run(part, 40.0, q, 0.0)["shear"].rf for q in (20.0, 40.0, 80.0)]
    assert alone > rf[0] > rf[1] > rf[2]


def test_panel_needs_a_rib_and_known_alloy():
    assert run(buckled(rib=0.0), 40.0, 40.0, 0.0)["shear"].state == OPEN
    assert run(buckled(pull=0.0), 0.0, 40.0, 0.0)["ties"].state == OPEN
    assert run(buckled(rivets="countersunk"), 0.0, 40.0, 0.0)["shear"].state == BEYOND
    assert run(buckled(skin=find("6061-T6", 0.8)), 0.0, 40.0, 0.0)["shear"].state == BEYOND


@pytest.mark.parametrize("changes, state_", [
    (dict(tw=1.0, t1=1.0), BEYOND), (dict(rivets="countersunk"), BEYOND), (dict(skin=find("6061-T6", 2.65)), BEYOND)])
def test_outside_the_tests_nothing_is_green(changes, state_):
    part = replace(SECOND, **changes)
    found = girder.check(part, part.cases[0].loads, RULES)
    assert any(c.state == state_ for c in found) and all(c.state != OK for c in found if c.key in ("web", "crippling", "column"))


def test_reserve_does_not_jump_at_buckling():
    """Těsně pod vyboulením rozhoduje totéž co těsně nad ním; bez úplného zadání rezerva končí na vyboulení."""
    part = replace(NIU, crush=430.0, modulus=10000.0, pull=7000.0, joint=9000.0, seam=520.0, end="bay", bay=76.2, bay_t=2.159, bay_h=144.8,
                   post=151.2, post_out=8931.0, post_crush=300.0)

    def run(part: Girder, scale: float) -> tuple[dict, float]:
        q = scale * NIU.cases[0].loads[0]
        found = {c.key: c for c in girder.check(part, (q, 0.0), RULES)}
        return found, min(c.rf for k, c in found.items() if c.rf and k != "onset") * scale
    x = run(part, 1.0)[0]["onset"].sheet.values["x_cr"]
    (below, low), (above, high) = run(part, 0.99 * x), run(part, 1.01 * x)
    assert below.keys() == above.keys() and low == pytest.approx(high, rel=1e-3)
    assert all(c.state == OK for k, c in below.items() if k != "onset")
    found, least = run(replace(part, joint=0.0), 0.99 * x)
    assert least == pytest.approx(x, rel=1e-3) and found["web"].state == OK


def test_beam_of_bruhn():
    """Str. C11.19 až C11.21, metoda NACA: k 0,69, výztuha 16,9 a 19,8 ksi, stojina 19,6 ksi proti dovoleným 21,0, nýty 610 lb/in."""
    part = beam(q=13.5 / 29.45, h=1.0, b1=1.0, tw=0.125, t=0.025, b=10.0, depth=29.45, length=28.5, clear=27.94, cap=0.378, stiff=0.1366,
                tf=0.094, twin=False)
    part = replace(part, skin=replace(part.skin, e=10500 * KSI, nu=0.3, ftu=62 * KSI), chord=find("7075-T6", 2.4))
    now, _ = state(part)
    k = now.k(1)
    assert k == pytest.approx(0.69, rel=0.04)
    assert (now.upright(1) / KSI, now.top(1) / KSI) == pytest.approx((16.9, 19.8), rel=0.09)
    assert now.shear(1) / KSI == pytest.approx(19.6, rel=0.02) and now.forced(1) / KSI == pytest.approx(34.6, rel=0.07)
    assert dt.allowed(part.skin, k) / KSI == pytest.approx(21.0, rel=0.05)
    checks = {c.key: c for c in girder.check(part, part.cases[0].loads, RULES)}
    assert checks["rivets"].sheet.values["q_R"] / (KIP / INCH) == pytest.approx(0.610, rel=0.05)
    assert checks["web"].rf == pytest.approx(1.07, rel=0.07)
