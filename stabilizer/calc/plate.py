"""Obdélníková deska, rovná nebo zakřivená: počátek boulení v tlaku, ohybu, smyku a jejich kombinaci."""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.material import Material
from ..model.project import RIVETS, Plate, Project
from . import curved
from . import plasticity as pl
from .result import BEYOND, ONSET, ULTIMATE, Check, judged, unjudged
from .ritz import SETTLED, Buckling, Held, buckling, twisting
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


GAINED = N_("nejvyšší přínos přetlaku, řešení Donnellovy rovnice pro kloubové okraje")
UNUSED = N_("Přínos přetlaku se proto do boulení nezapočítává.")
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


def _steady(sheet: Sheet, air: float, times: float) -> float:
    """Přetlak na úrovni, při které se posuzuje; od ní je stálý a s násobkem ostatního zatížení neroste."""
    sheet.given("p", air, "kPa", N_("zadaný přetlak na vydutou stranu"))
    sheet.given("j_p", times, "", N_("zatížení, při kterém se posuzuje, jako násobek zadaného"))
    return sheet.calc("p_j", "j_p*p", "kPa", N_("přetlak při posuzovaném zatížení, násobek ostatního zatížení ho dál nezvětšuje"))


def onset(sheet: Sheet, plate: Plate, loads: tuple[float, ...], air: float = 0.0,
          times: float = 1.0) -> tuple[float, object, Note | None]:
    """Násobek zadaného zatížení na počátku boulení, tvar vyboulení a důvod, proč výsledek neplatí.

    Zadaný přetlak ``air`` působí ``times``krát, tedy při zatížení, do kterého se deska nesmí boulit, a dál se nenásobí.
    """
    m = plate.material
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
    everything = dict(f)
    if air:
        air = _steady(sheet, air, times)
    held = stiffeners(sheet, plate)
    if plate.radius and plate.radius / sheet.values["t_e"] > curved.ROUND:
        sheet.note(N_("R/t je větší než {n}, přínos zakřivení program nezapočítává.", n=curved.ROUND))
        if air:
            sheet.note(UNUSED)
    elif plate.radius:
        bend = max(abs(loads[1]) + min(loads[0], 0.0), 0.0)     # tah se nezapočítává, jen zmenší tlak od ohybu
        calm = (max(loads[0], 0.0), math.copysign(bend, loads[1]) if bend else 0.0, max(loads[2], 0.0), loads[3])
        if calm[2]:
            sheet.note(N_("U tlaku ve směru y program přínos zakřivení nezapočítává a počítá desku jako rovnou."))
            if air:
                sheet.note(UNUSED)
        else:
            steps, known = len(sheet.steps), dict(sheet.values)
            kept = {k: f[k] * now / was for k, now, was in zip("cbys", calm, loads, strict=True) if now}
            bent, plain = _curved(sheet, plate, f, held, air), onset(Sheet(), replace(plate, radius=0.0), calm)
            x, least = (_tightened(into, plate, everything, kept, air, x) if math.isfinite(x) else x for into, x in (
                (sheet, bent[0]), (Sheet(values=dict(known, x_cr=plain[0])), plain[0])))
            if bent[2] or plain[2] or least <= x * (1 + 1e-9):
                return x, *bent[1:]
            del sheet.steps[steps:]                      # zakřivení desku nezeslabí, postup pro válec je tu zbytečně přísný
            sheet.values.clear()
            sheet.values.update(known)
            sheet.note(N_("Postup pro zakřivenou desku vychází přísněji než rovná deska. Zakřivení únosnost nesnižuje, proto se deska "
                          "počítá jako rovná."))
            if air:
                sheet.note(UNUSED)
        if calm != loads:
            sheet.note(N_("Tah desku stabilizuje, program ho nezapočítává."))
        if "b" in f and calm[1] and calm[1] != loads[1]:
            f["b"] = sheet.numeric("f_b", f["b"] * calm[1] / loads[1], "MPa", N_("ohyb zmenšený o osový tah"))
        loads, f = calm, {k: v for k, v in f.items() if calm["cbys".index(k)]}
    x, shape, trouble = _flat(sheet, plate, loads, f, held)
    return _tightened(sheet, plate, everything, f, air, x) if math.isfinite(x) else x, shape, trouble


def _stress(f: dict[str, float], x: float, hoop: float, nu: float) -> tuple[float, float]:
    """Srovnávací napětí při násobku ``x`` a stálém tahu po obvodu; druhá hodnota je váha mezi rovnicí pro tlak a pro smyk."""
    mid, bend, y, s = (x * f.get(k, 0.0) for k in "cbys")
    normal = max(v * v + (y - hoop) ** 2 - v * (y - hoop) for v in (mid + bend, mid - bend))
    shear = (s / pl.FSY) ** 2
    return math.sqrt(normal + shear), (normal + shear / (2 * pl.FSY * (1 + nu))) / (normal + shear) if normal + shear else 1.0


def _first(most: float, f: dict[str, float], hoop: float, m: Material, fy: float, bare: float = 1.0) -> float:
    """Nejmenší kladné řešení rovnice q = most · η(q) / bare, nejvýš ``most``.

    Dokud tah po obvodu a zatížení napětí zmenšují, může být řešení víc a těsně vedle sebe. Úsek se proto vyřadí, jen když v něm podle
    horního odhadu žádné být nemůže; ostatní se dělí dál. Počítá se v logaritmech, aby velké násobky nepřetekly.
    """
    mid, bend, y, s = (f.get(k, 0.0) for k in "cbys")
    target, k = math.log(most / bare), math.log(0.002 * m.e * m.n / fy)
    less = 1 - 1 / (2 * pl.FSY * (1 + m.nu))

    def parts(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Čtverec srovnávacího napětí a z něj díl od smyku; první je v q konvexní, druhý roste."""
        across, shear = q * y - hoop, (q * s / pl.FSY) ** 2
        normal = np.maximum(*((q * v) ** 2 + across ** 2 - q * v * across for v in (mid + bend, mid - bend)))
        return np.maximum(normal + shear, 1e-300), shear

    def over(q: np.ndarray, square: np.ndarray, shear: np.ndarray) -> np.ndarray:
        """ln(q / η) proti cíli, řešení je v nule."""
        return np.log(q) + np.logaddexp(0.0, k + np.log1p(-less * shear / square) + (m.n - 1) / 2 * np.log(square / fy ** 2)) / 2 - target
    ends = np.linspace(0.0, most, 65)
    a, b = ends[:-1], ends[1:]
    while True:
        (low, least), (high, shear) = parts(a), parts(b)
        hit = np.flatnonzero(over(b, high, shear) >= 0)
        if len(hit):                                           # dál než k prvnímu jistému řešení není co hledat
            a, b, low, least, high = (v[:hit[0] + 1] for v in (a, b, low, least, high))
        keep = over(b, np.maximum(low, high), least) >= -1e-13
        a, b = a[keep], b[keep]
        if not len(a):
            return most
        if np.all(b - a <= 1e-9 * b):
            break
        ends = np.linspace(a, b, 5)
        a, b = ends[:-1].T.ravel(), ends[1:].T.ravel()
    hit = np.flatnonzero(over(b, *parts(b)) >= 0)
    if not len(hit):
        return most

    def at(q: float) -> float:
        one = np.array([q])
        return float(over(one, *parts(one))[0])
    a, b = float(a[hit[0]]), float(b[hit[0]])
    return float(brentq(at, a, b, xtol=1e-15 * b, rtol=1e-15)) if at(a) < 0 else a


def _tightened(sheet: Sheet, plate: Plate, f: dict[str, float], counted: dict[str, float], air: float, x: float) -> float:
    """Násobek při vyboulení, když do plasticity vstoupí i tah, který výpočet boulení nezapočítal; přetlak je stálý."""
    if f == counted and not air:
        return x
    v, m = sheet.values, plate.material
    hoop = air / 1000 * plate.radius / v["t_e"]

    def eta(part: dict[str, float], x: float, hoop: float) -> float:
        stress, weight = _stress(part, x, hoop, m.nu)
        return pl.eta(stress, m.e * weight, v["F_cy"], m.n)
    bare = eta(counted, x, 0.0)
    found = _first(x, f, hoop, m, v["F_cy"], bare)
    if found >= x * (1 - 1e-12):
        return x
    sheet.head(N_("Tah, který desku neztužuje"))
    sheet.note(N_("Zadaný tah ani tah po obvodu od přetlaku se v tomto kroku jako pomoc nepočítá, ale materiál namáhá."))
    if air and "s_p" not in v:
        sheet.given("R", plate.radius, "mm", N_("poloměr zakřivení"))
        sheet.calc("s_p", "p_j/1000*R/t_e", "MPa", N_("tah po obvodu"), N_("NACA TN 3783, rov. 54"))
    sheet.calc("x_0", "x_cr", "", N_("násobek zadaného zatížení při vyboulení bez vlivu tohoto tahu"))
    sheet.numeric("eta_0", bare, "", N_("plastická redukce při tomto násobku bez tahu"), pl.ETA_C)
    sheet.numeric("s_t", _stress(f, found, hoop, m.nu)[0], "MPa",
                  N_("srovnávací napětí všech složek při výsledném násobku, Fsy = 0,55 Fcy"))
    sheet.numeric("eta_t", eta(f, found, hoop), "", N_("plastická redukce při výsledném násobku se všemi složkami"), pl.ETA_C)
    return sheet.calc("x_cr", "x_0*eta_t/eta_0", "", N_("násobek zadaného zatížení při vyboulení, řešení rovnice"))


def _flat(sheet: Sheet, plate: Plate, loads: tuple[float, ...], f: dict[str, float],
          held: Held | None) -> tuple[float, object, Note | None]:
    """Rovná deska: každá složka zvlášť a všechny najednou."""
    m, trouble = plate.material, None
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
    elif hand and min(hand) < 0.98 * x:
        sheet.note(N_("Interakční rovnice z příručky vychází přísnější, {h:.2f} proti {x:.2f}. Rozhoduje přímý výpočet; když ji předpis "
                      "nebo zákazník vyžaduje, řiďte se jí.", h=math.floor(min(hand) * 100) / 100, x=math.floor(x * 100) / 100))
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


def _inflated(sheet: Sheet, plate: Plate, keys: list[str], ratio: float, held: Held | None) -> None:
    """Zvýší pružná kritická napětí o vliv přetlaku na vydutou stranu. Přetlak je stálý, s ostatním zatížením neroste."""
    v = sheet.values
    sheet.head(N_("Přetlak"))
    sheet.calc("s_p", "p_j/1000*R/t_e", "MPa", N_("tah po obvodu"), N_("NACA TN 3783, rov. 54"))
    sheet.calc("Z_a", "a**2/(R*t_e)*sqrt(1 - nu**2)", "", N_("parametr zakřivení s délkou pole"))
    sheet.numeric("beta", curved.outside(v["Z_a"])[1], "", N_("poměr délky válce k půlvlně po obvodu, při kterém je k nejmenší"),
                  N_("Batdorf, NACA TN 3783, obr. 35"))
    sheet.calc("k_y", "(1 + beta**2)**2/beta**2 + 12*Z_a**2/(pi**4*beta**2*(1 + beta**2)**2)", "",
               N_("součinitel celého válce délky a pod vnějším tlakem"), N_("Batdorf, NACA TN 3783, obr. 35"))
    sheet.calc("F_p", "max(k_y*F_E/r**2, E/(4*(1 - nu**2))*(t_e/R)**2)", "MPa",
               N_("napětí, při kterém by se celý válec vnějším tlakem vyboulil"), N_("NACA TN 3783, rov. 55 a 56"))
    sheet.given("m_p", curved.PRESSED, "", N_("nejvyšší započítaný násobek, dál zkoušky rovnici nepotvrzují"))
    sheet.calc("R_p", "min(s_p/F_p, m_p)", "", N_("přetlak jako násobek vnějšího tlaku, při kterém by se celý válec vyboulil"))
    sheet.calc("g_p", "sqrt(1 + R_p)", "", N_("zvýšení kritického napětí"), N_("Rc² + Rp = 1 a Rs² + Rp = 1, NACA TN 3783, rov. 70 a 88"))
    pull = sheet.calc("q_p", "R_p*F_p/F_E", "", N_("započítaný tah po obvodu dělený vztažným napětím"))
    for key in keys:
        if key == "c":
            sheet.numeric("dg", curved.relief(v["R_p"] * v["F_p"] / v["E"] * v["y"]), "", N_("zmenšení vlivu nepřesnosti tvaru přetlakem"),
                          N_("NASA SP-8007, obr. 4-5"))
            better = sheet.calc("gamma_p", "min(gamma + dg*sqrt(3*(1 - nu**2)), 1)", "", N_("redukce na nepřesnost tvaru s přetlakem"),
                              N_("NASA SP-8007, rov. 48"))
            rise = curved.pressed(ratio, better * v["Z"], pull)[0] - curved.pressed(ratio, v["gamma"] * v["Z"])[0]
            sheet.numeric("k_c2", max(rise, 0.0), "", GAINED, N_("nejnižší ze všech tvarů vln"))
            if held:
                sheet.numeric("k_t", twisting(plate.edges, held, kx=1.0), "",
                              N_("součinitel, při kterém se výztuha v okraji zkroutí vlastním tlakem"))
            sheet.calc("k_c", f"min(g_p*k_c, k_c + k_c2{', k_t' if held else ''})", "",
                       N_("součinitel s přetlakem: {what}", what=NAMES[key]))
            if held and v["k_c"] == v["k_t"]:
                sheet.note(N_("S přetlakem rozhoduje zkroucení výztuhy v okraji, ne plech."))
        else:
            least, most = curved.buckling(ratio, v["Z"], 0.0, 1.0), curved.buckling(ratio, v["Z"], 0.0, 1.0, pull=pull)
            settled = max(least.change, most.change) < SETTLED
            sheet.numeric("k_s2", max(most.factor - least.factor, 0.0) if settled else 0.0, "", GAINED,
                          N_("vlastní číslo, {m} × {n} členů", m=most.terms[0], n=most.terms[1]))
            sheet.calc("k_s", "min(g_p*k_s, k_s + k_s2/1.16)", "", N_("součinitel s přetlakem: {what}", what=NAMES[key]))
        sheet.calc(f"F_{key}_el", f"k_{key}*F_E", "MPa", N_("pružné kritické napětí: {what}", what=NAMES[key]))


def _curved(sheet: Sheet, plate: Plate, f: dict[str, float], held: Held | None, air: float = 0.0) -> tuple[float, object, Note | None]:
    """Válcově zakřivená deska v tlaku podél povrchových přímek a ve smyku."""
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
    if air:
        _inflated(sheet, plate, keys, ratio, held)
    sheet.head(N_("Plasticita"))
    for key in keys:
        (pl.shear if key == "s" else pl.compression)(sheet, f"F_{key}", f"F_{key}_el")
        sheet.calc(f"R_{key}", f"abs(f_{key})/F_{key}", "", N_("poměr zatížení ke kritickému: {what}", what=NAMES[key]))
    shape = None
    if plate.edges == "SSSS":
        v = sheet.values
        bow, pull = z * v.get("gamma_p", v.get("gamma", 1.0)), v.get("q_p", 0.0)
        shape = curved.buckling(ratio, bow, max(push, 0.0), f["s"], True, pull).shape if "s" in keys else curved.wave(ratio, bow, pull)
    if len(keys) == 1:
        x = sheet.calc("x_cr", f"1/R_{keys[0]}", "", N_("násobek zadaného zatížení při vyboulení"))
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


def rivets(plate: Plate, loads: tuple[float, ...], project: Project, air: float = 0.0) -> list[Check]:
    """Vyboulení plechu mezi nýty v podélných okrajích, Niu, kap. 14.3."""
    x, bend, across, shear = (v / plate.t if plate.flow else v for v in loads)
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
    if air or across or shear:
        v, hoop, lam = sheet.values, 0.0, sheet.values["lam"]
        if air:
            _steady(sheet, air, project.to_ultimate)
            sheet.given("R", plate.radius, "mm", N_("poloměr zakřivení"))
            hoop = sheet.calc("s_p", "p_j/1000*R/(lam*t)", "MPa", N_("tah po obvodu"), N_("NACA TN 3783, rov. 54"))
        part = {"c": push / lam, "y": across / lam, "s": shear / lam}

        found = _first(v["F_r_el"] * lam / push, part, hoop, m, v["F_cy"])
        stress, weight = _stress(part, found, hoop, m.nu)
        sheet.numeric("s_r", stress, "MPa",
                      N_("srovnávací napětí všech složek při boulení mezi nýty, Fsy = 0,55 Fcy"))
        sheet.numeric("eta_r", pl.eta(stress, m.e * weight, v["F_cy"], m.n), "",
                      N_("plastická redukce při výsledném násobku se všemi složkami"), pl.ETA_C)
        sheet.calc("F_r", "eta_r*F_r_el", "MPa", N_("skutečné napětí, řešení rovnice F = η · F_el"), pl.ETA_C)
    else:
        pl.compression(sheet, "F_r", "F_r_el")
    sheet.numeric("f", push, "MPa", N_("největší tlak v nýtovaném okraji při zadaném zatížení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = sheet.calc("RF", "lam*min(F_r, F_cy)/(j_u*f)", "", N_("rezerva do vyboulení mezi nýty"))
    return [judged("rivets", N_("Boulení mezi nýty"), ULTIMATE, rf, project.required, sheet)]


def _mixed(v: dict[str, float], n: float) -> float:
    s = v["s_e"]
    return pl.reduced(v["x_el"] * s, v["E"] * v["w"], v["F_cy"], n) / s


def strength(plate: Plate, loads: tuple[float, ...], project: Project, air: float = 0.0) -> Check:
    """Statická pevnost na skutečné tloušťce: kluz při provozním a pevnost při početním zatížení."""
    if not air or not any(loads):
        return _strength(plate, loads, project, air)
    bare = _strength(plate, loads, project, 0.0)           # tah po obvodu může srovnávací napětí i snížit, na to se program nespoléhá
    x, bend, y, s = (v / plate.t if plate.flow else v for v in loads)
    if x or bend or s or abs(y - air / 1000 * plate.radius / plate.t) > 1e-9:
        full = _strength(plate, loads, project, air)
        if full.rf <= bare.rf:
            return full
        bare.sheet.note(N_("S tahem po obvodu od přetlaku {p:g} kPa by RF vyšlo {rf:.3f}. Platí nižší hodnota bez něj.", p=air, rf=full.rf))
    else:
        bare.sheet.note(N_("Tah po obvodu od přetlaku {p:g} kPa zadané zatížení přesně vyruší. Platí hodnota bez něj.", p=air))
    return bare


def _strength(plate: Plate, loads: tuple[float, ...], project: Project, air: float) -> Check:
    sheet, m = Sheet(), plate.material
    for name, value, text in (("F_cy", m.fcy, N_("mez kluzu v tlaku")), ("F_ty", m.fty, N_("mez kluzu v tahu")),
                              ("F_tu", m.ftu, N_("pevnost v tahu")), ("F_su", m.fsu, N_("pevnost ve smyku"))):
        sheet.given(name, value, "MPa", text, m.source)
    x, bend, y, s = (v / plate.t if plate.flow else v for v in loads)
    total = y - air / 1000 * plate.radius / plate.t
    worst = max((x + bend, x - bend), key=lambda v: v * v + total * total - v * total)
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    sheet.numeric("s_x", worst, "MPa", N_("největší normálové napětí ve směru x, tlak kladně"))
    if air:
        sheet.given("p", air, "kPa", N_("přetlak na vydutou stranu"))
        sheet.given("R", plate.radius, "mm", N_("poloměr zakřivení"))
        sheet.given("s_y0", y, "MPa", N_("normálové napětí ve směru y bez přetlaku, tlak kladně"))
        y = sheet.calc("s_y", "s_y0 - p/1000*R/t", "MPa", N_("normálové napětí ve směru y s tahem po obvodu od přetlaku"))
    else:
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
    if s or worst and y:                       # samotný tah i samotný smyk dají své pevnosti, mezi nimi elipsa
        rf.append(sheet.calc("RF_s", "1/(j_u*sqrt((s_x**2 + s_y**2 - s_x*s_y)/F_tu**2 + (tau/F_su)**2))", "",
                             N_("všechna napětí najednou při početním zatížení")))
    return judged("strength", STRENGTH, ULTIMATE, min(rf), project.required, sheet)


def onset_check(project: Project, part, sheet: Sheet, x: float, shape: object, trouble: Note | None, title: Note = TITLE,
                by: str = "x_cr") -> Check:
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
    rf = sheet.calc("RF", f"{by}/j_o", "", N_("rezerva do počátku boulení"))
    return judged("onset", title, ONSET, rf, project.required, sheet, shape)


def after_buckling(project: Project, x: float, reason: Note) -> list[Check]:
    """Kontrola, která chybí, když se díl vyboulí dřív než při početním zatížení."""
    if x >= project.stays_flat:
        return []
    return [unjudged("post", N_("Únosnost po vyboulení"), ULTIMATE, reason)]


def check(plate: Plate, loads: tuple[float, ...], project: Project) -> list[Check]:
    sheet, loads, air = Sheet(), loads[:4], sum(loads[4:])
    level, ultimate = project.level(plate) or 1.0, project.to_ultimate
    x, shape, trouble = onset(sheet, plate, loads, air, level)
    last = onset(Sheet(), plate, loads, air, ultimate)[0] if air and level != ultimate else x     # přetlak při početním zatížení
    return [onset_check(project, plate, sheet, x, shape, trouble), strength(plate, loads, project, air),
            *rivets(plate, loads, project, air),
            *after_buckling(project, last, N_("Deska se vyboulí dřív než při početním zatížení s požadovanou rezervou a její "
                                              "únosnost po vyboulení program zatím neposuzuje."))]
