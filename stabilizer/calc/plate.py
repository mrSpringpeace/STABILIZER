"""Obdélníková deska, rovná nebo zakřivená: počátek boulení v tlaku, ohybu, smyku a jejich kombinaci."""
from __future__ import annotations

import math
from dataclasses import replace

from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.project import RIVETS, Plate, Project
from . import curved
from . import plasticity as pl
from .result import BEYOND, ONSET, ULTIMATE, Check, judged, unjudged
from .ritz import Buckling, Held, buckling, twisting
from .sheet import Sheet

RITZ = N_("vlastní číslo, Ritzova metoda")
TOLERANCE = 0.08                               # vzorec proti Ritzovi
PLASTIC = 0.95                                 # pod touto redukcí rozhoduje v kombinaci i interakční rovnice
TOLERANCE_MIX = 0.20                           # interakce proti společné úloze
NAMES = {"c": N_("Tlak ve směru x"), "b": N_("Ohyb v rovině"), "y": N_("Tlak ve směru y"), "s": N_("Smyk")}
TITLE = N_("Počátek boulení")
STRENGTH = N_("Pevnost nevybouleného plechu")


def edge_text(edges: str) -> str:
    return "–".join(edges)


def stresses(sheet: Sheet, plate: Plate, loads: tuple[float, ...]) -> dict[str, float]:
    """Napětí na účinné tloušťce; nulové složky vynechá."""
    out = {}
    for key, symbol, stress, value in zip("cbys", ("N_x", "N_b", "N_y", "N_xy"), ("sigma_x", "sigma_b", "sigma_y", "tau"), loads,
                                          strict=True):
        if not value:
            continue
        text = NAMES[key]
        if plate.flow:
            sheet.given(symbol, value, "N/mm", N_("zadané zatížení: {what}", what=text))
            out[key] = sheet.calc(f"f_{key}", f"{symbol}/t_e", "MPa", N_("napětí: {what}", what=text))
        else:
            sheet.given(stress, value, "MPa", N_("zadané napětí: {what}", what=text))
            out[key] = sheet.calc(f"f_{key}", f"{stress}*t/t_e", "MPa", N_("napětí na účinné tloušťce: {what}", what=text))
    return out


def formula(key: str, edges: str, ratio: float) -> tuple[str, Note] | None:
    """Vzorec pro součinitel k jako nezávislá kontrola, když pro dané okraje platí."""
    sides = "".join(sorted(edges[2:]))
    if key == "c" and edges == "SSSS":
        m = min(range(1, 60), key=lambda m: (m / ratio + ratio / m) ** 2)
        return f"({m}/r + r/{m})**2", N_("přesné řešení, {m} vln", m=m)
    if key == "y" and edges == "SSSS":
        m = min(range(1, 60), key=lambda m: (m * ratio + 1 / (m * ratio)) ** 2)
        return f"(1/r)**2*({m}*r + 1/({m}*r))**2", N_("přesné řešení, {m} vln", m=m)
    if key == "s" and edges in ("SSSS", "CCCC"):
        one, two = ("5.34", "4") if edges == "SSSS" else ("8.98", "5.6")
        return (f"{one} + {two}/r**2" if ratio >= 1 else f"{one}/r**2 + {two}"), N_("Gerard, Becker, NACA TN 3781")
    if key == "b" and edges == "SSSS" and ratio >= 0.6:
        return "23.9", N_("Gerard, Becker, NACA TN 3781")
    if key == "c" and edges[:2] == "SS" and sides == "FS":
        return "0.425 + 1/r**2", N_("Timoshenko, Gere, volný podélný okraj")
    if key == "c" and sides == "CC" and ratio >= 4:
        return "6.97", N_("Gerard, Becker, NACA TN 3781, dlouhá deska")
    if key == "c" and sides == "CF" and ratio >= 5:
        return "1.28", N_("Gerard, Becker, NACA TN 3781, dlouhá deska")
    return None


WEAK = N_("Výztuha v okraji se tlakem zkroutí dřív, než se vyboulí plech, takže okraj neudrží. Zadejte okraj jako "
          "kloub a výztuhu posuďte zvlášť, nebo použijte tužší.")


def terms_text(found: Buckling) -> Note:
    return N_("vlastní číslo, Ritzova metoda, {m} × {n} členů", m=found.terms[0], n=found.terms[1])


def stiffeners(sheet: Sheet, plate: Plate) -> Held | None:
    """Výztuhy v okrajích bezrozměrně; None, když žádný okraj výztuhu nemá."""
    if "E" not in plate.edges:
        return None
    sheet.head(N_("Výztuhy v okrajích"))
    sheet.given("j", 0.5 if plate.shared else 1.0, "", N_("podíl výztuhy na toto pole, druhou část kroutí sousední pole")
                if plate.shared else N_("podíl výztuhy na toto pole, za výztuhou plech nepokračuje"))
    sheet.calc("G_v", "E/(2*(1 + nu))", "MPa", N_("modul výztuhy ve smyku, stejný materiál jako deska"))
    sheet.calc("D", "E*t_e**3/(12*(1 - nu**2))", "N·mm", N_("ohybová tuhost desky"))
    found = []
    for name, used, twist, polar, text in (
            ("x", "E" in plate.edges[2:], plate.jx, plate.ix, N_("výztuhy ve směru x: moment tuhosti v kroucení")),
            ("y", "E" in plate.edges[:2], plate.jy, plate.iy, N_("výztuhy ve směru y: moment tuhosti v kroucení"))):
        if not used:
            found += [0.0, 0.0]
            continue
        sheet.given(f"J_{name}", twist, "mm⁴", text)
        sheet.given(f"I_p{name}", polar, "mm⁴", N_("polární moment průřezu výztuhy k čáře styku s plechem"))
        found.append(sheet.calc(f"g_{name}", f"j*G_v*J_{name}/(D*b)", "", N_("poměrná tuhost výztuhy v kroucení")))
        found.append(sheet.calc(f"i_{name}", f"j*I_p{name}/(t_e*b**3)", "", N_("poměrné zeslabení výztuhy jejím tlakem")))
    sheet.note(N_("Výztuha má v podélném směru stejné napětí jako okraj desky. Její tuhost v deplanaci se nezapočítává, to je bezpečné. "
                  "Výpočet předpokládá, že výztuha okraj udrží rovný a že ji nýty natáčejí s plechem."))
    return Held(*found)


def coefficient(ratio: float, plate: Plate, held: Held | None, shape: bool = False, **loads: float) -> tuple[Buckling, float, Note | None]:
    """Součinitel boulení, týž s kloubem místo výztuh a důvod, proč výztuha okraj neudrží."""
    nu = plate.material.nu
    if held is None:
        found = buckling(ratio, plate.edges, nu=nu, shape=shape, **loads)
        return found, found.factor, None
    low = buckling(ratio, plate.edges.replace("E", "S"), nu=nu, shape=shape, **loads)
    limit = twisting(plate.edges, held, **loads)
    if limit <= low.factor:                          # pod tímto napětím výztuha okraj podpírá, nad ním ho sama vychyluje
        return low, low.factor, WEAK
    found = buckling(ratio, plate.edges, nu=nu, shape=shape, held=held, **loads)
    return replace(found, factor=min(found.factor, limit)), low.factor, None


def onset(sheet: Sheet, plate: Plate, loads: tuple[float, ...]) -> tuple[float, object, Note | None]:
    """Násobek zadaného zatížení na počátku boulení, tvar vyboulení a důvod, proč výsledek neplatí."""
    m, trouble = plate.material, None
    sheet.head(N_("Zadání"))
    sheet.given("a", plate.a, "mm", N_("délka desky ve směru x"))
    sheet.given("b", plate.b, "mm", N_("šířka desky ve směru y"))
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    pl.material_steps(sheet, m)
    if m.clad:
        sheet.given("lam", pl.cladding(m.clad, plate.t), "", N_("redukce tloušťky plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
        sheet.calc("t_e", "lam*t", "mm", N_("účinná tloušťka"))
    else:
        sheet.calc("t_e", "t", "mm", N_("účinná tloušťka, plech není plátovaný"))
    f = stresses(sheet, plate, loads)
    held = stiffeners(sheet, plate)
    if plate.radius and plate.radius / sheet.values["t_e"] > curved.ROUND:
        sheet.note(N_("R/t je větší než {n}, přínos zakřivení program nezapočítává.", n=curved.ROUND))
    elif plate.radius:
        bend = max(abs(loads[1]) + min(loads[0], 0.0), 0.0)     # tah se nezapočítává, jen zmenší tlak od ohybu
        calm = (max(loads[0], 0.0), math.copysign(bend, loads[1]) if bend else 0.0, max(loads[2], 0.0), loads[3])
        if calm[2]:
            sheet.note(N_("U tlaku ve směru y program přínos zakřivení nezapočítává a počítá desku jako rovnou."))
        else:
            steps, known = len(sheet.steps), dict(sheet.values)
            bent, plain = _curved(sheet, plate, f, held), onset(Sheet(), replace(plate, radius=0.0), calm)
            if bent[2] or plain[2] or plain[0] <= bent[0] * (1 + 1e-9):
                return bent
            del sheet.steps[steps:]                      # zakřivení desku nezeslabí, postup pro válec je tu zbytečně přísný
            sheet.values.clear()
            sheet.values.update(known)
            sheet.note(N_("Postup pro zakřivenou desku vychází přísněji než rovná deska. Zakřivení únosnost nesnižuje, proto se deska "
                          "počítá jako rovná."))
        if calm != loads:
            sheet.note(N_("Tah desku stabilizuje, program ho nezapočítává."))
        if "b" in f and calm[1] and calm[1] != loads[1]:
            f["b"] = sheet.numeric("f_b", f["b"] * calm[1] / loads[1], "MPa", N_("ohyb zmenšený o osový tah"))
        loads, f = calm, {k: v for k, v in f.items() if calm["cbys".index(k)]}

    sheet.head(N_("Pružné boulení"))
    ratio = sheet.calc("r", "a/b", "", N_("poměr stran, okraje {e}", e=edge_text(plate.edges)))
    base = sheet.calc("F_E", "pi**2*E/(12*(1 - nu**2))*(t_e/b)**2", "MPa", N_("vztažné napětí, k = 1"), N_("Niu, rov. 11.2.3, str. 454"))
    single: dict[str, float] = {}
    active = {k: v for k, v in f.items() if k in "bs" or v > 0}
    for key, value in active.items():
        sign = math.copysign(1.0, value)
        found = _factor(sheet, key, ratio, plate, held, sign)
        trouble = trouble or found[1]
        found = found[0]
        sheet.numeric(f"k_{key}", found.factor, "", N_("součinitel boulení: {what}", what=NAMES[key]), terms_text(found))
        hand = formula(key, plate.edges, ratio)
        if hand:
            check = sheet.calc(f"k_{key}_v", hand[0], "", N_("kontrola vzorcem"), hand[1])
            if not (key == "b" and check < found.factor) and abs(check / found.factor - 1) > TOLERANCE:
                trouble = N_("Vzorec a přímý výpočet součinitele se liší o víc než {p} %. Prověřte okraje a poměr stran.",
                             p=round(TOLERANCE * 100))
        sheet.calc(f"F_{key}_el", f"k_{key}*F_E", "MPa", N_("pružné kritické napětí: {what}", what=NAMES[key]), N_("Niu, rov. 11.3.1"))
    if not active:
        return math.inf, None, None

    sheet.head(N_("Plasticita"))
    for key in active:
        single[key] = (pl.shear if key == "s" else pl.compression)(sheet, f"F_{key}", f"F_{key}_el")
        sheet.calc(f"R_{key}", f"abs(f_{key})/F_{key}", "", N_("poměr zatížení ke kritickému: {what}", what=NAMES[key]))
    given = {"kx": f.get("c", 0.0), "kb": f.get("b", 0.0), "ky": f.get("y", 0.0), "ks": f.get("s", 0.0)}
    scale = max(map(abs, given.values()))
    both, _, weak = coefficient(ratio, plate, held, True, **{k: v / scale for k, v in given.items()})
    trouble = trouble or weak
    if len(f) == 1:
        key = next(iter(single))
        x = sheet.calc("x_cr", f"1/R_{key}", "", N_("násobek zadaného zatížení při vyboulení"))
        _sensitivity(sheet, x, m.n, lambda n: _one(key, sheet.values, n))
        return x, both.shape, trouble

    sheet.head(N_("Kombinace zatížení"))
    if math.isinf(both.factor):
        sheet.note(N_("Tahové složky desku stabilizují, při tomto poměru zatížení se nevyboulí."))
        return math.inf, None, trouble
    sheet.numeric("x_el", both.factor * base / scale, "", N_("pružný násobek všech složek najednou"), terms_text(both))
    mid, bend, y, s = (f.get(k, 0.0) for k in "cbys")
    edge = max((mid + bend, mid - bend), key=lambda v: v * v + y * y - v * y)
    sheet.numeric("f_x", edge, "MPa", N_("normálové napětí ve směru x na více namáhaném okraji"))
    for name in ("y", "s"):
        if name not in f:
            sheet.values[f"f_{name}"] = 0.0
    sheet.calc("s_n", "sqrt(f_x**2 + f_y**2 - f_x*f_y)" if y else "abs(f_x)", "MPa", N_("srovnávací normálové napětí"))
    if s:
        sheet.calc("s_e", "sqrt(s_n**2 + (f_s/0.55)**2)", "MPa", N_("srovnávací napětí se smykem, Fsy = 0,55 Fcy"))
        sheet.calc("w", "(s_n**2 + (f_s/0.55)**2/(1.1*(1 + nu)))/s_e**2", "", N_("váha mezi rovnicí pro tlak a pro smyk"),
                   N_("přechod mezi rov. 11.2.7 a 11.2.8"))
    else:
        sheet.calc("s_e", "s_n", "MPa", N_("srovnávací napětí"))
        sheet.calc("w", "1", "", N_("váha mezi rovnicí pro tlak a pro smyk"))
    v = sheet.values
    x = sheet.numeric("x_cr", _mixed(v, m.n), "", N_("násobek zadaného zatížení při vyboulení, řešení rovnice x = η · x_el"),
                      N_("Niu, rov. 11.2.7 a 11.2.8"))
    sheet.calc("eta", "(1 + 0.002*E*n*w/F_cy*(x_cr*s_e/F_cy)**(n - 1))**(-1/2)", "", N_("plastická redukce při tomto násobku"))
    # další složka zatížení únosnost nezvýší, proto platí i meze pro každou dvojici a samotnou složku; tah se nezapočítává
    pairs = [p for p in ("cs", "ys", "bs", "bc") if set(p) <= set(active)]
    names, hand = [], []
    for pair in pairs:
        name = "x_i" if len(pairs) == 1 else f"x_i{len(names) + 1}"
        if pair == "bc":
            rb, rc = v["R_b"], v["R_c"]
            found = sheet.numeric(name, brentq(lambda q, rb=rb, rc=rc: (q * rb) ** 1.75 + q * rc - 1, 0, 1 / max(rb, rc)), "",
                                  N_("kontrola interakční rovnicí"), N_("Rb^1,75 + Rc = 1, Niu, obr. 11.5.4"))
        else:
            rule = {"cs": ("2/(R_c + sqrt(R_c**2 + 4*R_s**2))", N_("Rs² + Rc = 1, Niu, obr. 11.5.2")),
                    "ys": ("2/(R_y + sqrt(R_y**2 + 4*R_s**2))", N_("Rs² + Rc = 1, Niu, obr. 11.5.2")),
                    "bs": ("1/sqrt(R_b**2 + R_s**2)", N_("Rs² + Rb² = 1, Niu, obr. 11.5.3"))}[pair]
            found = sheet.calc(name, rule[0], "", N_("kontrola interakční rovnicí"), rule[1])
        names.append(name)
        hand.append(found)
    over = bool(hand) and set(f) == set(active) and x > min(hand) * (1 + TOLERANCE_MIX)
    if not pairs or len(active) > 2:
        names.append("x_j")
        hand.append(sheet.calc("x_j", f"1/max({', '.join(f'R_{k}' for k in active)}, 0)", "",
                               N_("mez pro nejvíc využitou složku samotnou")))
    _sensitivity(sheet, x, m.n, lambda n: _mixed(v, n))
    # v pružné oblasti platí přímý výpočet; interakční rovnice omezuje za 5% redukcí, nebo když rozhoduje i bez ostatních složek
    used = [(n, h) for n, h, pair in zip(names, hand, pairs, strict=False)
            if over or v["eta"] < PLASTIC or set(pair) != set(f) and _ruled(plate, loads, pair, h)]
    if len(names) > len(pairs) and set(f) == set(active):
        used.append((names[-1], hand[-1]))
    if used and min(h for _, h in used) < x:
        sheet.note(N_("Společná úloha dává o víc než {p} % vyšší únosnost než interakční rovnice, proto rozhoduje přísnější z nich.",
                      p=round(TOLERANCE_MIX * 100)) if over and v["eta"] >= PLASTIC else
                   N_("Plasticita snižuje napětí o víc než 5 %. Přímý výpočet kombinace v ní není ověřený zkouškami, proto rozhoduje "
                      "přísnější interakční rovnice.") if v["eta"] < PLASTIC else
                   N_("Další složka zatížení únosnost nezvýší, proto rozhoduje nejpřísnější z kontrolních hodnot."))
        names = [n for n, _ in used]
        x = sheet.calc("x_cr", f"min({', '.join(names)})" if len(names) > 1 else names[0], "", N_("rozhodující násobek zadaného zatížení"))
    return x, both.shape, trouble


def _ruled(plate: Plate, loads: tuple[float, ...], pair: str, hand: float) -> bool:
    """Rozhoduje interakční rovnice, když působí jen dvojice složek ``pair``?"""
    alone = onset(Sheet(), replace(plate, radius=0.0), tuple(v if k in pair else 0.0 for k, v in zip("cbys", loads, strict=True)))[0]
    return math.isclose(alone, hand, rel_tol=1e-9)


def _factor(sheet: Sheet, key: str, ratio: float, plate: Plate, held: Held | None, sign: float = 1.0) -> tuple[Buckling, Note | None]:
    """Součinitel pro jednu složku zatížení; u výztuh vypíše i meze, mezi kterými leží."""
    load = {"k" + key.replace("c", "x"): sign}
    found, low, weak = coefficient(ratio, plate, held, **load)
    if held:
        high = buckling(ratio, plate.edges.replace("E", "C"), nu=plate.material.nu, **load)
        sheet.numeric(f"k_{key}_S", low, "", N_("pro srovnání: kloub místo výztuh"), RITZ)
        sheet.numeric(f"k_{key}_C", high.factor, "", N_("pro srovnání: vetknutí místo výztuh"), RITZ)
    return found, weak


def _curved(sheet: Sheet, plate: Plate, f: dict[str, float], held: Held | None) -> tuple[float, object, Note | None]:
    """Válcově zakřivená deska v tlaku podél povrchových přímek a ve smyku."""
    m = plate.material
    push = f.get("c", 0.0) + abs(f.get("b", 0.0))
    if "b" in f and push > 0:
        sheet.numeric("f_c", push, "MPa", N_("ohyb v rovině se bere jako stejnoměrný tlak s hodnotou na více namáhaném okraji"))
    if f.get("y") or f.get("c", 0.0) < 0:
        sheet.note(N_("Tah desku stabilizuje, program ho nezapočítává."))
    keys = [k for k in "cs" if (push > 0 if k == "c" else k in f)]
    if not keys:
        return math.inf, None, None
    sheet.head(N_("Zakřivení"))
    sheet.given("R", plate.radius, "mm", N_("poloměr zakřivení"))
    z = sheet.calc("Z", "b**2/(R*t_e)*sqrt(1 - nu**2)", "", N_("parametr zakřivení"), N_("Niu, obr. 11.4.1, str. 465"))
    ratio = sheet.calc("r", "a/b", "", N_("poměr stran, okraje {e}", e=edge_text(plate.edges)))
    sheet.calc("y", "R/t_e", "", N_("štíhlost"))
    sheet.calc("F_E", "pi**2*E/(12*(1 - nu**2))*(t_e/b)**2", "MPa", N_("vztažné napětí, k = 1"), N_("Niu, rov. 11.2.3, str. 454"))

    trouble = None
    sheet.head(N_("Pružné boulení"))
    for key in keys:
        flat, weak = _factor(sheet, key, ratio, plate, held, math.copysign(1.0, f["s"]) if key == "s" else 1.0)
        trouble = trouble or weak
        sheet.numeric(f"k_{key}0", flat.factor, "", N_("součinitel rovné desky: {what}", what=NAMES[key]), terms_text(flat))
        if key == "c":
            sheet.calc("gamma", "1 - 0.901*(1 - exp(-sqrt(y)/16))", "", N_("redukce na nepřesnost tvaru"), "NASA SP-8007")
            sheet.calc("u", "12*(gamma*Z)**2/pi**4", "", N_("přínos zakřivení"), N_("lineární teorie, NACA TN 3783"))
            u = sheet.values["u"]
            bent_k = sheet.calc("k_c", "2*sqrt(u)" if u > sheet.values["k_c0"] ** 2 else "k_c0 + u/k_c0", "",
                                N_("součinitel zakřivené desky v tlaku"))
            most = twisting(plate.edges, held, kx=1.0) if held else math.inf
            if most < bent_k:                            # zakřivení pomáhá plechu, výztuze v okraji ne
                hinged = sheet.values["k_c_S"]
                if most <= (2 * math.sqrt(u) if u > hinged ** 2 else hinged + u / hinged):
                    trouble = WEAK
                sheet.numeric("k_t", most, "", N_("součinitel, při kterém se výztuha v okraji zkroutí vlastním tlakem"))
                sheet.calc("k_c", "min(k_c, k_t)", "", N_("nižší z obou hodnot"))
        else:
            none, bent = curved.buckling(ratio, 0.0, 0.0, 1.0), curved.buckling(ratio, z, 0.0, 1.0)
            sheet.numeric("k_s1", bent.factor - none.factor, "", N_("přínos zakřivení, řešení Donnellovy rovnice pro kloubové okraje"),
                          N_("vlastní číslo, {m} × {n} členů", m=bent.terms[0], n=bent.terms[1]))
            sheet.calc("k_s", "k_s0 + k_s1/1.16", "", N_("součinitel zakřivené desky ve smyku, přínos snížený na průměr zkoušek"),
                       "NACA TN 3783")
        sheet.calc(f"F_{key}_el", f"k_{key}*F_E", "MPa", N_("pružné kritické napětí: {what}", what=NAMES[key]), N_("Niu, rov. 11.4.1"))
    sheet.head(N_("Plasticita"))
    for key in keys:
        (pl.shear if key == "s" else pl.compression)(sheet, f"F_{key}", f"F_{key}_el")
        sheet.calc(f"R_{key}", f"abs(f_{key})/F_{key}", "", N_("poměr zatížení ke kritickému: {what}", what=NAMES[key]))
    shape = None
    if plate.edges == "SSSS":
        v = sheet.values
        shape = curved.buckling(ratio, z * v.get("gamma", 1.0), max(push, 0.0), f.get("s", 0.0), True).shape
    if len(keys) == 1:
        x = sheet.calc("x_cr", f"1/R_{keys[0]}", "", N_("násobek zadaného zatížení při vyboulení"))
        _sensitivity(sheet, x, m.n, lambda n: _one(keys[0], sheet.values, n))
        return x, shape, trouble
    sheet.head(N_("Kombinace zatížení"))
    v, scale = sheet.values, max(push, abs(f["s"]))      # u některých okrajů je interakční rovnice mírně příznivější než přímý výpočet
    flat = coefficient(ratio, plate, held, kx=push / scale, ks=f["s"] / scale)[0].factor / scale
    rc, rs = push / v["k_c0"], abs(f["s"]) / v["k_s0"]
    sheet.numeric("m_i", min(1.0, flat * (rc + math.sqrt(rc * rc + 4 * rs * rs)) / 2), "",
                  N_("oprava interakční rovnice na uložení okrajů, z přímého výpočtu rovné desky"), RITZ)
    x = sheet.calc("x_cr", "m_i*2/(R_c + sqrt(R_c**2 + 4*R_s**2))", "", N_("násobek zadaného zatížení při vyboulení"),
                   N_("Rs² + Rc = 1, NACA TN 3783, rov. 89"))
    return x, shape, trouble


def rivets(plate: Plate, loads: tuple[float, ...], project: Project) -> list[Check]:
    """Vyboulení plechu mezi nýty v podélných okrajích, Niu, kap. 14.3."""
    x, bend = (v / plate.t if plate.flow else v for v in loads[:2])
    push = x + abs(bend)
    if not plate.rivets or push <= 0:
        return []
    sheet, m = Sheet(), plate.material
    pl.material_steps(sheet, m)
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    sheet.given("lam", pl.cladding(m.clad, plate.t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.given("s", plate.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("c", RIVETS[plate.rivets], "", N_("vetknutí plechu pod hlavou nýtu"), N_("Niu, str. 613 a 614"))
    sheet.calc("F_r_el", "0.9*c*E*(lam*t/s)**2", "MPa", N_("pružné napětí při boulení mezi nýty"), N_("Niu, rov. 14.3.1, str. 613"))
    pl.compression(sheet, "F_r", "F_r_el")
    sheet.numeric("f", push, "MPa", N_("největší tlak v nýtovaném okraji při zadaném zatížení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = sheet.calc("RF", "lam*min(F_r, F_cy)/(j_u*f)", "", N_("rezerva do vyboulení mezi nýty"))
    v = sheet.values
    _sensitivity(sheet, rf, m.n, lambda n: v["lam"] * min(pl.reduced(v["F_r_el"], v["E"], v["F_cy"], n), v["F_cy"]) / (v["j_u"] * v["f"]))
    return [judged("rivets", N_("Boulení mezi nýty"), ULTIMATE, rf, project.required, sheet)]


def _one(key: str, v: dict[str, float], n: float) -> float:
    if key == "s":
        return pl.reduced(v["F_s_el"], v["G"], v["F_sy"], n) / abs(v["f_s"])
    return pl.reduced(v[f"F_{key}_el"], v["E"], v["F_cy"], n) / abs(v[f"f_{key}"])


def _mixed(v: dict[str, float], n: float) -> float:
    s = v["s_e"]
    return pl.reduced(v["x_el"] * s, v["E"] * v["w"], v["F_cy"], n) / s


def _sensitivity(sheet: Sheet, x: float, n: float, again) -> None:
    """Exponent n není zaručený, proto list ukáže, co udělá jeho změna."""
    low, high = again(max(n / 1.5, 2.0)), again(n * 1.5)
    if max(abs(low / x - 1), abs(high / x - 1)) > 0.005:
        sheet.note(N_("Citlivost na n: pro n = {a:.0f} vychází násobek {x:.3f}, pro n = {b:.0f} vychází {y:.3f}.",
                      a=max(n / 1.5, 2.0), x=low, b=n * 1.5, y=high))


def strength(plate: Plate, loads: tuple[float, ...], project: Project) -> Check:
    """Statická pevnost na skutečné tloušťce: kluz při provozním a pevnost při početním zatížení."""
    sheet, m = Sheet(), plate.material
    for name, value, text in (("F_cy", m.fcy, N_("mez kluzu v tlaku")), ("F_ty", m.fty, N_("mez kluzu v tahu")),
                              ("F_tu", m.ftu, N_("pevnost v tahu")), ("F_su", m.fsu, N_("pevnost ve smyku"))):
        sheet.given(name, value, "MPa", text, m.source)
    x, bend, y, s = (v / plate.t if plate.flow else v for v in loads)
    worst = max((x + bend, x - bend), key=lambda v: v * v + y * y - v * y)
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    sheet.numeric("s_x", worst, "MPa", N_("největší normálové napětí ve směru x, tlak kladně"))
    sheet.given("s_y", y, "MPa", N_("normálové napětí ve směru y, tlak kladně"))
    sheet.given("tau", abs(s), "MPa", N_("smykové napětí"))
    limit = project.to_ultimate / project.safety
    sheet.given("j_l", limit, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.calc("s_v", "sqrt(s_x**2 + s_y**2 - s_x*s_y + 3*tau**2)", "MPa", N_("srovnávací napětí"), N_("von Mises"))
    rf = [sheet.calc("RF_y", "min(F_cy, F_ty)/(j_l*s_v)", "", N_("kluz při provozním zatížení"))]
    push, pull = max(worst, x - bend, x + bend, y), -min(worst, x - bend, x + bend, y)
    if push > 0:
        sheet.numeric("s_c", push, "MPa", N_("největší tlak"))
        rf.append(sheet.calc("RF_c", "F_cy/(j_u*s_c)", "", N_("tlak při početním zatížení")))
    if pull > 0:
        sheet.numeric("s_t", pull, "MPa", N_("největší tah"))
        rf.append(sheet.calc("RF_t", "F_tu/(j_u*s_t)", "", N_("tah při početním zatížení")))
    if s:
        rf.append(sheet.calc("RF_s", "F_su/(j_u*tau)", "", N_("smyk při početním zatížení")))
    return judged("strength", STRENGTH, ULTIMATE, min(rf), project.required, sheet)


def onset_check(project: Project, part, sheet: Sheet, x: float, shape: object, trouble: Note | None, title: Note = TITLE) -> Check:
    """Porovná násobek při vyboulení se zatížením, které inženýr zvolil."""
    level = project.level(part)
    if trouble:
        return unjudged("onset", title, ONSET, trouble, BEYOND, sheet, shape)
    if level is None:
        return unjudged("onset", title, ONSET, N_("Zvolte, do jakého zatížení se díl nesmí boulit. Vyboulí se při {x} násobku zadaného "
                                                  "zatížení.", x="∞" if math.isinf(x) else f"{math.floor(x * 100) / 100:.2f}"),
                        sheet=sheet, picture=shape)
    if math.isinf(x):
        sheet.note(N_("Toto zatížení desku nevyboulí."))
        return judged("onset", title, ONSET, math.inf, project.required, sheet)
    sheet.head(N_("Posouzení"))
    sheet.given("j_o", level, "", N_("zatížení, do kterého se díl nesmí boulit, jako násobek zadaného"), part.reason)
    rf = sheet.calc("RF", "x_cr/j_o", "", N_("rezerva do počátku boulení"))
    return judged("onset", title, ONSET, rf, project.required, sheet, shape)


def after_buckling(project: Project, x: float, reason: Note) -> list[Check]:
    """Kontrola, která chybí, když se díl vyboulí dřív než při početním zatížení."""
    if x >= project.stays_flat:
        return []
    return [unjudged("post", N_("Únosnost po vyboulení"), ULTIMATE, reason)]


def check(plate: Plate, loads: tuple[float, ...], project: Project) -> list[Check]:
    sheet = Sheet()
    x, shape, trouble = onset(sheet, plate, loads)
    return [onset_check(project, plate, sheet, x, shape, trouble), strength(plate, loads, project), *rivets(plate, loads, project),
            *after_buckling(project, x, N_("Deska se vyboulí dřív než při početním zatížení a její únosnost po vyboulení program zatím "
                                           "neposuzuje."))]
