"""Tenkostěnný profil: boulení stěn, crippling po segmentech a vzpěr s ohybem i zkrutem.

Crippling: Niu, obr. 10.7.10. Pro nerovnoměrné napětí se šířka stěny přepočte na rovnoměrně tlačenou se stejným pružným
napětím a stěny se váží tlakovou silou. Pro čistý tlak je to přesně metoda z knihy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import brentq, minimize_scalar

from ..i18n import N_, Note
from ..model.project import Profile, Project
from ..model.section import Section, section
from . import plasticity as pl
from .plate import onset_check
from .result import BAD, BEYOND, OK, RF_MAX, ULTIMATE, Check, judged, unjudged
from .ritz import strip
from .sheet import Sheet, Step
from .strips import STILL, Mode, Strips, Wave, lowest

FREE, HELD = (0.612, 0.774), (1.184, 0.791)    # Fcc/Fcy = C·x^-m, x = √(Fcy/E)·b/t; odečet z obr. 10.7.10
MOST = 10.0                                    # konec křivek v grafu
SURE = 1.20                                    # o kolik smí být metoda po segmentech nad Gerardem
NIU = N_("Niu, obr. 10.7.10 a rov. 10.7.1, str. 438 a 444")
JOHNSON = N_("Niu, rov. 10.8.1, str. 450")
CLASSIC = N_("Vlasov; Timoshenko, Gere, kap. 5")
STRIPS = N_("metoda konečných pásů")
ONSET_TITLE, CRIPPLING, COLUMN = N_("Boulení průřezu"), N_("Crippling"), N_("Vzpěr")
BOW = N_("Vzpěr prohnutého prutu")
NARROW = N_("Stěnu {i} nedrží na žádném konci dost široká sousední stěna. Takový průřez metoda po segmentech nepopisuje.")


@dataclass(frozen=True)
class WallWave:
    """Průhyb jedné stěny přes šířku."""
    nodes: tuple[int, int]
    w: np.ndarray


@dataclass(frozen=True)
class Moved:
    """Posun a natočení průřezu při vybočení, největší posun rohu 1."""
    v: float
    w: float
    phi: float
    ys: float
    zs: float


@dataclass(frozen=True)
class Pressed:
    """Stěna aspoň zčásti tlačená. Napětí jsou vztažená k největšímu tlaku na stěně."""
    index: int
    nodes: tuple[int, int]
    b: float
    t: float
    edges: str                                 # první písmeno patří konci s napětím ``low``
    low: float
    high: float
    peak: float                                # největší tlak na stěně [MPa]
    force: float                               # tlaková síla ve stěně [N]
    turned: bool


def _between(s: Section, wall: tuple[int, int, float], a: int, b: int) -> bool:
    """Míří stěna ``wall`` z bodu ``a`` k bodu ``b``?"""
    far = wall[1] if wall[0] == a else wall[0]
    return float(np.dot(s.points[far] - s.points[a], s.points[b] - s.points[a])) > 0.9 * s_length(s, a, far) * s_length(s, a, b)


def s_length(s: Section, a: int, b: int) -> float:
    return float(np.hypot(*(s.points[b] - s.points[a])))


def pressed(s: Section, stress: np.ndarray) -> list[Pressed]:
    out = []
    top, whole = float(np.abs(stress).max()), s
    s = s.plain()
    for n, (a, b, t) in enumerate(s.walls):
        f, g = float(stress[a]), float(stress[b])
        peak = max(f, g)
        if peak <= 1e-3 * top:
            continue
        edges = "".join("S" if h else "F" for h in s.held(n))
        turned = edges == "FS"
        if turned:
            f, g, edges = g, f, "SF"
        width = s.width(n)
        i = n if s is whole else next(j for j, w in enumerate(whole.walls) if a in w[:2] and _between(whole, w, a, b))
        part = 1.0 if min(f, g) >= 0 else peak / (peak - min(f, g))
        mean = (f + g) / 2 if part == 1 else peak / 2
        out.append(Pressed(i, (a, b), width, t, edges, round(f / peak, 6), round(g / peak, 6), peak, mean * part * width * t, turned))
    return out


def _describe(w: Pressed) -> Note:
    return (N_("stěna {i}: {b:.1f} × {t:g} mm, jeden okraj volný", i=w.index + 1, b=w.b, t=w.t) if w.edges == "SF" else
            N_("stěna {i}: {b:.1f} × {t:g} mm, oba okraje držené", i=w.index + 1, b=w.b, t=w.t))


def _geometry(sheet: Sheet, part: Profile) -> Section:
    s = part.section
    sheet.head(N_("Průřez"))
    sheet.given("A", s.area, "mm²", N_("plocha ze střednic stěn"))
    sheet.given("I_y", s.iy, "mm⁴", N_("moment setrvačnosti k ose y"))
    sheet.given("I_z", s.iz, "mm⁴", N_("moment setrvačnosti k ose z"))
    if abs(s.iyz) > 1e-6 * s.iy:
        sheet.given("I_yz", s.iyz, "mm⁴", N_("deviační moment"))
    return s


def _demand(sheet: Sheet, s: Section, loads: tuple[float, ...]) -> np.ndarray:
    n, my, mz = loads
    if n:
        sheet.given("N", n, "N", N_("osová síla, tlak kladně"))
    if my:
        sheet.given("M_y", my, "N·m", N_("ohybový moment k ose y"))
    if mz:
        sheet.given("M_z", mz, "N·m", N_("ohybový moment k ose z"))
    stress = s.stress(n, my * 1000, mz * 1000)
    if my or mz:
        sheet.numeric("f_max", float(stress.max()), "MPa", N_("největší tlakové napětí ve střednici, i s deviačním momentem"))
    else:
        sheet.calc("f_max", "N/A", "MPa", N_("napětí v tlaku"))
    return stress


@lru_cache(maxsize=512)
def _waves(part: Profile, n: float, my: float, mz: float, member: bool = False) -> tuple[Strips, Wave | None, Wave | None]:
    """Nejnižší boulení a nejnižší distorze jako násobek zadaných sil [N, N·mm].

    ``member`` hledá, co sníží vybočení prutu: půlvlny nejvýš do vzpěrné délky a každé snížení o víc než 3 %.
    """
    m, stress = part.material, part.section.stress(n, my, mz)
    if not member:
        strips = Strips(part.section, stress, m.e, m.nu, lambda t: t * _thin(part, t))
        return strips, *lowest(strips, part.length, lambda a: stability(_held(part, a, False), n, my, mz)[0])
    fixed = {part.cy, part.cz, part.ct}
    strips = Strips(part.section, stress, m.e, m.nu, lambda t: t * _thin(part, t),
                    ends=(lambda a: _ends(_held(part, a))) if len(fixed) > 1 else None)
    found: list[Wave] = []
    for c in fixed:                                          # každý směr má vlastní vzpěrnou délku a její půlvlny
        bent = lowest(strips, part.length / math.sqrt(c), lambda a: stability(_held(part, a), n, my, mz)[0], 0.97)[1]
        found += [bent] if bent else []
    return strips, None, min(found, key=lambda w: w.factor, default=None)


def _held(part: Profile, a: float, member: bool = True) -> Profile:
    """Prut délky jedné půlvlny; směr, který má vzpěrnou délku kratší než ``a``, zůstane tužší."""
    def c(own: float) -> float:
        return max(own * (a / part.length) ** 2, 1.0) if member else 1.0
    return replace(part, length=a, cy=c(part.cy), cz=c(part.cz), ct=c(part.ct))


def _thin(part: Profile, t: float) -> float:
    return pl.cladding(part.material.clad, t) if part.material.clad else 1.0


def onset(sheet: Sheet, part: Profile, loads: tuple[float, ...]) -> tuple[float, WallWave | Mode | None]:
    """Průřez, jehož stěny vycházejí z jednoho bodu, se boulí po stěnách; ostatní počítají konečné pásy celý."""
    s, m = _geometry(sheet, part), part.material
    pl.material_steps(sheet, m)
    stress = _demand(sheet, s, loads)
    found = []
    for w in pressed(s, stress):
        if w.edges != "FF":
            wave = strip(w.low, w.high, w.edges, part.length / w.b, m.nu)
            lam = _thin(part, w.t)
            elastic = wave.k * math.pi ** 2 * m.e / (12 * (1 - m.nu ** 2)) * (lam * w.t / w.b) ** 2
            held = pl.reduced(elastic, m.e, m.core if m.clad else m.fcy, m.n) * lam / w.peak if math.isfinite(elastic) else math.inf
            found.append((elastic * lam / w.peak, w, wave, lam, held))
    weakest = min(found, key=lambda f: f[0], default=None)
    joined = s.plain()                                       # změna tloušťky v rovné stěně roh nevytvoří
    if any(all(i in w[:2] for w in joined.walls) for i in range(len(s.points))):
        if weakest is None or math.isinf(weakest[0]):
            return math.inf, None
        _, w, wave, lam, _ = min(found, key=lambda f: f[4])      # plasticita může pořadí stěn otočit
        sheet.head(N_("Rozhoduje stěna {i}", i=w.index + 1))
        sheet.note(N_("Stěny vycházejí z jednoho bodu, který zůstává přímý. Každá je dlouhá deska s kloubem v tomto bodě."))
        sheet.given("b", w.b, "mm", N_("šířka stěny mezi střednicemi"))
        sheet.given("t", w.t, "mm", N_("tloušťka stěny"))
        if m.clad:
            sheet.given("lam", lam, "", N_("redukce tloušťky plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
        sheet.calc("t_e", "lam*t" if m.clad else "t", "mm", N_("účinná tloušťka"))
        sheet.numeric("k", wave.k, "", N_("součinitel boulení, napětí na okrajích {a:.2f} a {b:.2f} násobek největšího", a=w.low, b=w.high),
                      N_("vlastní číslo pásu, půlvlna {r} šířky stěny", r="∞" if math.isinf(wave.wave) else f"{wave.wave:.2g}"))
        sheet.calc("F_c_el", "k*pi**2*E/(12*(1 - nu**2))*(t_e/b)**2", "MPa", N_("pružné kritické napětí stěny"), N_("Niu, rov. 11.3.1"))
        pl.compression(sheet, "F_c", "F_c_el")
        sheet.given("f", w.peak, "MPa", N_("největší tlak na stěně"))
        return (sheet.calc("x_cr", "F_c*t_e/(f*t)", "", N_("násobek zadaného zatížení při vyboulení")),
                WallWave(w.nodes, wave.w[::-1] if w.turned else wave.w))
    if stress.max() <= 0:
        return math.inf, None
    strips, wave, _ = _waves(part, loads[0], loads[1] * 1000, loads[2] * 1000)
    if wave is None or math.isinf(wave.factor):
        return math.inf, None
    sheet.head(N_("Boulení celého průřezu"))
    sheet.numeric("x_el", wave.factor, "", N_("pružný násobek zadaného zatížení, půlvlna {a:.0f} mm", a=wave.length), STRIPS)
    if wave.corner > STILL:
        sheet.note(N_("Distorze: pásnice se vychyluje i s lemem a rohy průřezu se posouvají."))
    if weakest and math.isfinite(weakest[0]):
        sheet.numeric("x_w", weakest[0], "", N_("pro srovnání nejslabší stěna {i} sama, s klouby v rozích", i=weakest[1].index + 1),
                      N_("vlastní číslo pásu"))
    if m.clad:
        sheet.numeric("f_e", max(float(stress[i]) / _thin(part, w[2]) for w in s.walls for i in w[:2]), "MPa",
                      N_("největší tlak na účinné tloušťce, redukce plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
    else:
        sheet.calc("f_e", "f_max", "MPa", N_("největší tlak, plech není plátovaný"))
    sheet.calc("F_c_el", "x_el*f_e", "MPa", N_("pružné napětí při vyboulení"))
    pl.compression(sheet, "F_c", "F_c_el")
    return sheet.calc("x_cr", "F_c/f_e", "", N_("násobek zadaného zatížení při vyboulení")), strips.mode(wave.length)


def segments(sheet: Sheet, part: Profile, stress: np.ndarray, name: str = "F_cc") -> tuple[float, Note | None]:
    """Napětí při cripplingu pro daný průběh napětí, vztažené k největšímu tlaku v průřezu."""
    m, s, tail = part.material, part.section, name.partition("_")[2].removeprefix("cc")
    e = "E_0" if "E_0" in sheet.values else "E"                # crippling platí se jmenovitým modulem i mezí kluzu
    top, bottom, trouble = [], [], None
    for w in pressed(s, stress):
        i = f"{w.index + 1}{tail}"
        if w.edges == "FF":
            trouble = (NARROW[0], {"i": w.index + 1})
            continue
        free = w.edges == "SF"
        c, p = FREE if free else HELD
        even = w.low == w.high
        sheet.given(f"t_{i}", w.t, "mm", _describe(w))
        if even:
            sheet.given(f"b_{i}", w.b, "mm", N_("šířka stěny mezi střednicemi"))
        else:
            bent = min(strip(w.low, w.high, w.edges, nu=m.nu).k, 1e6)
            wide = w.b * math.sqrt(strip(1.0, 1.0, w.edges, nu=m.nu).k / bent)
            sheet.numeric(f"b_{i}", wide, "mm", N_("šířka rovnoměrně tlačené stěny se stejným pružným napětím"))
        if math.sqrt(m.fcy / m.e) * sheet.values[f"b_{i}"] / w.t > MOST:
            trouble = N_("Stěna {i} je štíhlejší, než kam sahají zkoušky v grafu.", i=w.index + 1)
        sheet.calc(f"F_{i}", f"min(F_cy, {c}*F_cy*(sqrt(F_cy/{e})*b_{i}/t_{i})**(-{p}))", "MPa", N_("únosné napětí stěny"), NIU)
        sheet.numeric(f"P_{i}", w.force, "N", N_("tlaková síla ve stěně při zadaném zatížení, váha průměru"))
        top.append(f"P_{i}*F_{i}")
        bottom.append(f"P_{i}")
    if not top:
        return math.inf, trouble
    return sheet.calc(name, f"({' + '.join(top)})/({' + '.join(bottom)})", "MPa", N_("napětí při cripplingu, vážený průměr stěn"),
                      NIU), trouble


def gerard(sheet: Sheet, part: Profile) -> float | None:
    """Nezávislá kontrola v čistém tlaku pro stejně tlusté stěny a aspoň dva rohy."""
    s = part.section
    corners = sum(s.degree(i) == 2 for i in range(len(s.points)))
    if len({w[2] for w in s.walls}) > 1 or any(s.degree(i) > 2 for i in range(len(s.points))) or corners < 2:
        return None
    lips = 0
    for i in range(len(s.walls)):              # roh s lemem, který pásnici nepodepře, se nepočítá
        a, b, _ = s.walls[i]
        if s.degree(a) > 1 and s.degree(b) > 1:
            lips += s.held(i).count(False)
    corners -= lips
    if corners < 2:
        return None
    sheet.given("t", s.walls[0][2], "mm", N_("tloušťka stěn"))
    sheet.given("c", corners, "", N_("počet rohů"))
    source = N_("Gerard, NACA TN 3784")
    formula = ("F_cy*min(0.9, 3.6*(t**2/A*(E/F_cy)**(1/3))**0.75)" if corners == 2 else
               "F_cy*min(0.9, 1.3*(c*t**2/A*sqrt(E/F_cy))**0.85)")
    return sheet.calc("F_cc_v", formula, "MPa", N_("kontrola druhou metodou podle počtu rohů"), source)


def _strengths(sheet: Sheet, part: Profile, member: bool = False) -> None:
    m = part.material
    if member:
        pl.member_steps(sheet, m, part.thinnest, N_("modul pružnosti z tahu"))
    else:
        sheet.given("E", m.e, "MPa", N_("modul pružnosti z tahu"), m.source)
    sheet.given("F_cy", m.fcy, "MPa", N_("mez kluzu v tlaku"), m.source)


def crippling(part: Profile, loads: tuple[float, ...], project: Project) -> Check:
    sheet = Sheet()
    s = _geometry(sheet, part)
    _strengths(sheet, part)
    stress = _demand(sheet, s, loads)
    if stress.max() <= 0 or not pressed(s, stress):          # i když tlak je proti tahu zanedbatelný
        sheet.note(N_("Průřez není nikde tlačený."))
        return judged("crippling", CRIPPLING, ULTIMATE, math.inf, project.required, sheet)
    sheet.head(N_("Stěny"))
    fcc, trouble = segments(sheet, part, stress)
    if not (loads[1] or loads[2]) and (other := gerard(sheet, part)) and fcc > SURE * other:
        trouble = trouble or N_("Metoda po segmentech dává o víc než {p} % vyšší napětí než Gerardova. Prověřte průřez.",
                                p=round((SURE - 1) * 100))
    if loads[1] or loads[2]:
        sheet.note(N_("Pro ohyb kniha obecnou metodu nemá. Přepočet šířky stěny a váha tlakovou silou jsou ověřené proti zkouškám "
                      "ohýbaných U profilů, Niu, obr. 10.7.13: výsledek je o 7 až 30 % nižší."))
    if trouble:
        return unjudged("crippling", CRIPPLING, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = sheet.calc("RF", "F_cc/(j_u*f_max)", "", N_("rezerva do zhroucení průřezu"))
    return judged("crippling", CRIPPLING, ULTIMATE, rf, project.required, sheet)


def _torsion(part: Profile) -> float:
    """Moment tuhosti v kroucení, u plátovaného plechu jen z jádra; u otevřených stěn jde s třetí mocninou tloušťky."""
    lam = pl.core(part.material, part.thinnest)
    return part.section.it if lam == 1 else section(tuple((*w[:4], lam * w[4]) for w in part.outline), part.shape == "O").it


def _stiffness(part: Profile) -> np.ndarray:
    """Tuhost prutu pro posuny v, w a natočení φ; plátovaný plech jen s jádrem."""
    s, m, size = part.section, part.material, math.pi / part.length
    e, g = pl.core(m, part.thinnest) * m.e, m.e / (2 * (1 + m.nu))
    by, bz = size * math.sqrt(part.cz), size * math.sqrt(part.cy)     # posun ve směru y je ohyb k ose z
    return np.array([[e * s.iz * by ** 2, e * s.iyz * by * bz, 0.0], [e * s.iyz * by * bz, e * s.iy * bz ** 2, 0.0],
                     [0.0, 0.0, g * _torsion(part) + e * s.iw * size ** 2 * part.ct]])


def _ends(part: Profile) -> np.ndarray:
    """O kolik uložení s c ≥ 1 zvětší tuhost proti kloubu. Přídavek je kladný i u šikmých hlavních os."""
    s, e, size = part.section, pl.core(part.material, part.thinnest) * part.material.e, math.pi / part.length
    y, z = math.sqrt(part.cz - 1), math.sqrt(part.cy - 1)             # posun ve směru y je ohyb k ose z
    return e * size ** 2 * np.array([[s.iz * y * y, s.iyz * y * z, 0.0], [s.iyz * y * z, s.iy * z * z, 0.0],
                                     [0.0, 0.0, s.iw * (part.ct - 1)]])


def stability(part: Profile, n: float, my: float, mz: float) -> tuple[float, Moved | None]:
    """Nejmenší kladný násobek síly [N] a stálých momentů [N·mm], při kterém pružný prut vybočí ohybem, zkrutem nebo obojím.

    U šikmých hlavních os s různým uložením leží výsledek mezi prutem, který má na obou osách volnější, a prutem, který má tužší.
    """
    found = _stability(part, n, my, mz)
    if part.cy == part.cz or abs(part.section.iyz) <= 1e-6 * part.section.iy:
        return found
    low, high = (_stability(replace(part, cy=c, cz=c), n, my, mz) for c in sorted((part.cy, part.cz)))
    return sorted((low, found, high), key=lambda x: x[0])[1]


def _stability(part: Profile, n: float, my: float, mz: float) -> tuple[float, Moved | None]:
    s, stiff = part.section, _stiffness(part)
    stress = s.stress(n, my, mz)
    load = np.zeros((3, 3))
    for a, b, t in s.walls:                    # posun stěny je v − (z − zs)φ a w + (y − ys)φ; ∫ σ·a·aᵀ dA Simpsonem, polynom 3. stupně
        p, q = s.points[a], s.points[b]
        for part_, weight in ((0.0, 1 / 6), (0.5, 4 / 6), (1.0, 1 / 6)):
            y, z = p + (q - p) * part_
            force = (stress[a] + (stress[b] - stress[a]) * part_) * weight * float(np.hypot(*(q - p))) * t
            for v in (np.array([1.0, 0.0, -(z - s.zs)]), np.array([0.0, 1.0, y - s.ys])):
                load += force * np.outer(v, v)
    unit = 1 / np.sqrt(np.diag(stiff))
    value, vector = eigh(load * np.outer(unit, unit), stiff * np.outer(unit, unit))
    if value[-1] <= 1e-15:
        return math.inf, None
    v, w, phi = vector[:, -1] * unit
    far = max(float(np.hypot(v - (z - s.zs) * phi, w + (y - s.ys) * phi)) for y, z in s.points)
    return 1 / float(value[-1]), Moved(v / far, w / far, phi / far, s.ys, s.zs)


def _johnson(sheet: Sheet, out: str, elastic: str, crippled: str, m) -> float:
    """Johnsonova parabola do poloviny napětí při cripplingu, nad ní Euler; u měkkých materiálů nejvýš tečný modul."""
    v = sheet.values
    if v[elastic] > v[crippled] / 2:
        formula, text = f"{crippled}*(1 - {crippled}/(4*{elastic}))", N_("Johnsonova parabola")
    else:
        formula, text = elastic, N_("pružné vybočení, pod polovinou napětí při cripplingu")
    simple = v[crippled] * (1 - v[crippled] / (4 * v[elastic])) if v[elastic] > v[crippled] / 2 else v[elastic]

    def stiffer(f: float) -> float:                            # pružné napětí, které s tečným modulem odpovídá napětí f
        return f * (1 + 0.002 * m.n * m.e / m.fcy * (f / m.fcy) ** (m.n - 1)) - v[elastic]
    if stiffer(0.9999 * simple) > 0:
        low = brentq(stiffer, 0.0, simple)
        name = f"F_r{out.removeprefix('F_')}"
        sheet.numeric(name, low, "MPa", N_("napětí při vybočení s tečným modulem materiálu, n = {n:g}", n=m.n), N_("Engesser"))
        return sheet.calc(out, f"min({formula}, {name})", "MPa", text, JOHNSON)
    return sheet.calc(out, formula, "MPa", text, JOHNSON)


def _elastic(sheet: Sheet, part: Profile, loads: tuple[float, float, float], name: str, formula: str, text: Note) -> Mode | None:
    """Pružné napětí při vybočení prutu; když je distorze průřezu níž, rozhoduje ona. Zapíše krok a vrátí její tvar."""
    strips, _, bent = _waves(part, *loads, member=True)
    if bent is None or not math.isfinite(bent.factor):
        sheet.calc(name, formula, "MPa", text)
        return None
    low = f"F_d{name.removeprefix('F_e')}"
    sheet.numeric(low, bent.factor * float(part.section.stress(*loads).max()), "MPa",
                  N_("pružné napětí při distorzi průřezu, půlvlna {a:.0f} mm", a=bent.length), STRIPS)
    now = sheet.calc(name, f"min({formula}, {low})", "MPa", text)
    return strips.mode(bent.length) if now == sheet.values[low] else None


def column(part: Profile, loads: tuple[float, ...], project: Project) -> Check:
    sheet, m, shape, trouble = Sheet(), part.material, None, None
    n, my, mz = loads
    s = _geometry(sheet, part)
    v = sheet.values
    sheet.given("y_s", round(s.ys, 9) + 0.0, "mm", N_("střed smyku od těžiště"))
    sheet.given("z_s", round(s.zs, 9) + 0.0, "mm", N_("střed smyku od těžiště"))
    if m.clad:
        sheet.given("I_t", _torsion(part), "mm⁴", N_("moment tuhosti v kroucení, jen jádro plátovaných stěn"))
    else:
        sheet.given("I_t", s.it, "mm⁴", N_("moment tuhosti v kroucení"))
    sheet.given("I_w", s.iw, "mm⁶", N_("výsečový moment setrvačnosti"))
    _strengths(sheet, part, True)
    sheet.given("nu", m.nu, "", N_("Poissonovo číslo"), m.source)
    _demand(sheet, s, loads)
    if n <= 0 and not (my or mz):
        sheet.note(N_("Tažený prut nevybočí."))
        return judged("column", COLUMN, ULTIMATE, math.inf, project.required, sheet)
    sheet.given("L", part.length, "mm", N_("délka mezi podporami"))
    for name, c, text in (("c_y", part.cy, N_("uložení pro ohyb k ose y")), ("c_z", part.cz, N_("uložení pro ohyb k ose z")),
                          ("c_t", part.ct, N_("uložení pro zkrut a deplanaci"))):
        sheet.given(name, c, "", text, N_("L' = L/√c"))
    sheet.calc("P_y", "pi**2*E*I_y*c_y/L**2", "N", N_("Eulerova síla, ohyb k ose y"), N_("Euler"))
    sheet.calc("P_z", "pi**2*E*I_z*c_z/L**2", "N", N_("Eulerova síla, ohyb k ose z"), N_("Euler"))
    parts = []
    skew = abs(s.iyz) > 1e-6 * s.iy
    if n > 0:
        sheet.head(N_("Osový tlak"))
        sheet.calc("G", f"{'E_0' if m.clad else 'E'}/(2*(1 + nu))", "MPa", N_("modul ve smyku"))
        sheet.calc("r_0", "sqrt((I_y + I_z)/A + y_s**2 + z_s**2)", "mm", N_("polární poloměr ke středu smyku"))
        sheet.calc("P_t", "(G*I_t + pi**2*E*I_w*c_t/L**2)/r_0**2", "N",
                   N_("síla při vybočení čistým zkrutem"), CLASSIC)
        found, shape = stability(part, 1.0, 0.0, 0.0)
        sheet.numeric("P_cr", found, "N", N_("nejnižší pružná síla, ohyb a zkrut dohromady"), CLASSIC)
        off = [abs(s.ys) > 1e-6 * v["r_0"], abs(s.zs) > 1e-6 * v["r_0"]]
        if not skew and sum(off) < 2:
            if any(off):
                axis, other, arm = ("y", "z", "y_s") if off[0] else ("z", "y", "z_s")
                sheet.calc("beta", f"1 - ({arm}/r_0)**2", "", N_("vliv polohy středu smyku"), CLASSIC)
                sheet.calc("P_ft", f"(P_{axis} + P_t - sqrt((P_{axis} + P_t)**2 - 4*beta*P_{axis}*P_t))/(2*beta)", "N",
                           N_("ohyb se zkrutem v ose souměrnosti"), CLASSIC)
                hand = sheet.calc("P_v", f"min(P_{other}, P_ft)", "N", N_("kontrola vzorcem"), CLASSIC)
            else:
                hand = sheet.calc("P_v", "min(P_y, P_z, P_t)", "N", N_("kontrola vzorcem"), CLASSIC)
            if abs(hand / found - 1) > 0.01:
                trouble = N_("Vzorec a přímý výpočet kritické síly se liší. Prověřte průřez.")
        euler = _euler(part)
        if found < 0.95 * euler:
            sheet.note(N_("Zkrut snižuje kritickou sílu o {p:.0f} % proti samotnému ohybu ({e:.0f} N).",
                          p=100 * (1 - found / euler), e=euler))
        shape = _elastic(sheet, part, (n, 0.0, 0.0), "F_e", "P_cr/A", N_("pružné napětí při vybočení")) or shape
        even = s.stress(1.0, 0.0, 0.0) * n
        _, wrong = segments(sheet, part, even, "F_ccN")
        trouble = trouble or wrong
        if not wrong:
            _johnson(sheet, "F_N", "F_e", "F_ccN", m)
            sheet.calc("N_c", "F_N*A", "N", N_("únosnost v osovém tlaku"))
            parts.append("N")
    if my or mz:
        sheet.head(N_("Ohyb"))
        found, moved = stability(part, 0.0, my * 1000, mz * 1000)
        bent = s.stress(0.0, my * 1000, mz * 1000)
        sheet.numeric("f_b", float(bent.max()), "MPa", N_("největší tlak od ohybu"))
        _, wrong = segments(sheet, part, bent, "F_ccM")
        trouble = trouble or wrong
        if math.isinf(found):
            sheet.note(N_("Tento moment prut neklopí."))
            if not wrong:
                sheet.calc("F_M", "F_ccM", "MPa", N_("únosné napětí v ohybu"))
        else:
            sheet.numeric("x_M", found, "", N_("pružný násobek momentů při klopení, moment stálý po délce"), CLASSIC)
            moved = _elastic(sheet, part, (0.0, my * 1000, mz * 1000), "F_eM", "x_M*f_b", N_("pružné napětí při klopení")) or moved
            if not wrong:
                _johnson(sheet, "F_M", "F_eM", "F_ccM", part.material)
        shape = shape or moved
        parts.append("M")
    if trouble:
        return unjudged("column", COLUMN, ULTIMATE, trouble, BEYOND, sheet, shape)
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    if parts == ["N"]:
        rf = sheet.calc("RF", "N_c/(j_u*N)", "", N_("rezerva do vybočení"))
    elif parts == ["M"]:
        if n < 0:
            sheet.note(N_("Tahová síla vybočení brání, výpočet ji nepočítá ve prospěch."))
        rf = sheet.calc("RF", "F_M/(j_u*f_b)", "", N_("rezerva do klopení"))
    else:
        plane = _euler(part) if skew or (my and mz) else v["P_y" if my else "P_z"]
        sheet.numeric("P_E", plane, "N", N_("Eulerova síla pro zvětšení průhybu"))
        sheet.calc("R_N", "N/N_c", "", N_("poměr osové síly k únosnosti"))
        sheet.calc("R_M", "f_b/F_M", "", N_("poměr ohybu k únosnosti"))

        def used(x: float) -> float:
            return x * v["R_N"] + x * v["R_M"] / math.cos(math.pi / 2 * math.sqrt(x * n / plane)) - 1
        most = min(1 / v["R_N"], plane / n * (1 - 1e-9))
        x = sheet.numeric("x", brentq(used, 0.0, most) if used(most) > 0 else most, "",
                          N_("násobek zatížení, řešení x·R_N + x·R_M/cos(π/2·√(x·N/P_E)) = 1"),
                          N_("Timoshenko, Gere: prut se stálým momentem"))
        rf = sheet.calc("RF", _pulled(sheet, part, loads, project, x, plane), "", N_("rezerva do vybočení"))
    return judged("column", COLUMN, ULTIMATE, rf, project.required, sheet, shape)


def _pulled(sheet: Sheet, part: Profile, loads: tuple[float, ...], project: Project, x: float, plane: float, most: float = 0.0) -> str:
    """Vzorec pro RF. Když tah na vypuklé straně dojde dřív než vybočení, zapíše krok a vezme ho.

    ``x`` je násobek při vybočení, ``plane`` Eulerova síla pro zadané momenty a ``most`` únosnost v tlaku pro prohnutí.
    """
    s, m, n = part.section, part.material, loads[0]
    moment, bow = s.stress(0.0, loads[1] * 1000, loads[2] * 1000), _any_way(part) * part.bow

    def tension(k: float) -> float:
        grown = 1 / math.cos(math.pi / 2 * math.sqrt(k * n / plane)) if moment.any() else 1.0
        out = k * n * bow / (1 - k * n / most) if most else 0.0
        return float((out - k * n / s.area - k * grown * moment).max())
    formula, rf = "x/j_u", x / project.to_ultimate
    for name, level, j, limit in (("x_t", "j_u", project.to_ultimate, m.ftu), ("x_y", "j_l", project.to_ultimate / project.safety, m.fty)):
        end = x * 1.0 if level == "j_u" else min(x, rf * j)
        if tension(end) > limit:
            if level == "j_l":
                sheet.given("j_l", j, "", N_("provozní zatížení jako násobek zadaného"))
                text = N_("násobek zatížení, kdy tah na vypuklé straně dojde k mezi kluzu {f:.0f} MPa", f=limit)
            else:
                text = N_("násobek zatížení, kdy tah na vypuklé straně dojde k pevnosti {f:.0f} MPa", f=limit)
            found = sheet.numeric(name, brentq(lambda k, limit=limit: tension(k) - limit, 0.0, end), "", text)
            formula, rf = f"{name}/{level}", found / j
    return formula


def _any_way(part: Profile) -> np.ndarray:
    """Největší napětí v bodech průřezu od momentu 1 N·mm, který může působit v kterémkoli směru."""
    s = part.section
    return np.hypot(s.stress(0.0, 1.0, 0.0), s.stress(0.0, 0.0, 1.0))


def _euler(part: Profile) -> float:
    """Nejnižší Eulerova síla bez zkrutu, i pro šikmé hlavní osy."""
    s, q = part.section, math.pi ** 2 * pl.core(part.material, part.thinnest) * part.material.e / part.length ** 2
    low, high = sorted((part.cy, part.cz))
    return q * sorted(float(np.linalg.eigvalsh([[s.iz * z, s.iyz * math.sqrt(y * z)], [s.iyz * math.sqrt(y * z), s.iy * y]])[0])
                      for y, z in ((low, low), (part.cy, part.cz), (high, high)))[1]


def strength(part: Profile, loads: tuple[float, ...], project: Project) -> Check:
    sheet, m = Sheet(), part.material
    s = _geometry(sheet, part)
    for name, value, text in (("F_cy", m.fcy, N_("mez kluzu v tlaku")), ("F_ty", m.fty, N_("mez kluzu v tahu")),
                              ("F_tu", m.ftu, N_("pevnost v tahu"))):
        sheet.given(name, value, "MPa", text, m.source)
    stress = _demand(sheet, s, loads)
    push, pull = float(stress.max()), -float(stress.min())
    sheet.given("j_l", project.to_ultimate / project.safety, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = []
    if push > 0:
        rf.append(sheet.calc("RF_c", "F_cy/(j_u*f_max)", "", N_("tlak při početním zatížení")))
    if pull > 0:
        sheet.numeric("f_t", pull, "MPa", N_("největší tah"))
        rf.append(sheet.calc("RF_y", "F_ty/(j_l*f_t)", "", N_("kluz při provozním zatížení")))
        rf.append(sheet.calc("RF_t", "F_tu/(j_u*f_t)", "", N_("tah při početním zatížení")))
    return judged("strength", N_("Pevnost průřezu"), ULTIMATE, min(rf), project.required, sheet)


def _bends(part: Profile) -> list[tuple[float, float]]:
    """Jednotkové momenty kolem hlavních os, v obou smyslech."""
    s = part.section
    axes = np.linalg.eigh(np.array([[s.iy, s.iyz], [s.iyz, s.iz]]))[1] if abs(s.iyz) > 1e-6 * s.iy else np.eye(2)
    return [(float(sign * a), float(sign * b)) for a, b in axes.T for sign in (1, -1)]


@lru_cache(maxsize=512)
def _bending(part: Profile, my: float, mz: float) -> tuple[float, float, Note | None]:
    """Největší tlak od momentu 1 N·mm a únosné napětí v tlaku od ohybu i s klopením."""
    sheet, stress = Sheet(), part.section.stress(0.0, my, mz)
    _geometry(sheet, part)
    _strengths(sheet, part, True)
    _, wrong = segments(sheet, part, stress, "F_ccM")
    push = float(stress.max())
    if wrong:
        return push, 0.0, wrong
    found, _ = stability(part, 0.0, my, mz)
    if math.isfinite(found):
        sheet.numeric("x_M", found * push, "MPa", N_("pružné napětí při klopení"))
        _elastic(sheet, part, (0.0, my, mz), "F_eM", "x_M", N_("pružné napětí při klopení"))
        _johnson(sheet, "F_M", "F_eM", "F_ccM", part.material)
    return push, sheet.values["F_M" if math.isfinite(found) else "F_ccM"], None


def bowed(part: Profile, loads: tuple[float, ...], project: Project, straight: Check) -> Check:
    """Prut s počátečním prohnutím: síla ho ohýbá a průhyb roste, jak se blíží únosnosti rovného prutu."""
    sheet, v = Sheet(), straight.sheet.values
    n, my, mz = loads
    _geometry(sheet, part)
    _demand(sheet, part.section, loads)
    if straight.rf is None:
        return unjudged("bow", BOW, ULTIMATE, straight.reason, straight.state, sheet)  # type: ignore[arg-type]
    bare = replace(part, bow=0.0, cases=())                    # na prohnutí ani zatížení nezáleží, spočítá se jednou
    options = [_bending(bare, *b) for b in _bends(bare)]
    wrong = next((o[2] for o in options if o[2]), None)
    if wrong:
        return unjudged("bow", BOW, ULTIMATE, wrong, BEYOND, sheet)
    first, second = (max(pair, key=lambda o: o[0] / o[1]) for pair in (options[:2], options[2:]))
    column_list = N_("list Vzpěr")
    sheet.head(N_("Rovný prut"))
    sheet.given("F_ccN", v["F_ccN"], "MPa", N_("napětí při cripplingu v osovém tlaku"), column_list)
    sheet.given("N_c", v["N_c"], "N", N_("únosnost v osovém tlaku"), column_list)
    sheet.head(N_("Ohyb od prohnutí"))
    sheet.given("e_0", part.bow, "mm", N_("největší odchylka osy od přímky, u volného konce jeho vychýlení"))
    for i, (push, allowed, _) in enumerate((first, second), 1):
        sheet.numeric(f"f_{i}", push * 1000, "MPa", N_("největší tlak od momentu 1 N·m k hlavní ose {i}, horší z obou směrů", i=i))
        sheet.numeric(f"F_{i}", allowed, "MPa", N_("únosné napětí v tlaku od tohoto ohybu, i s klopením"))
    sheet.calc("M_0", "N*e_0/1000", "N·m", N_("moment od prohnutí bez zvětšení průhybu"))
    sheet.calc("R_0", "M_0*sqrt((f_1/F_1)**2 + (f_2/F_2)**2)", "", N_("poměr tohoto ohybu k únosnosti, nejhorší směr prohnutí"))
    sheet.calc("R_A", "N/(A*F_ccN)", "", N_("poměr osového napětí k cripplingu"))
    equation = "x·R_A + x·R_0/(1 − x·N/N_c)"
    bend, plane = v.get("R_M", 0.0), v.get("P_E", math.inf)
    if bend:
        sheet.given("R_M", bend, "", N_("poměr zadaného ohybu k únosnosti"), column_list)
        sheet.given("P_E", plane, "N", N_("Eulerova síla pro zvětšení průhybu"), column_list)
        equation += " + x·R_M/cos(π/2·√(x·N/P_E))"
    got = sheet.values

    def used(x: float) -> float:
        more = bend / math.cos(math.pi / 2 * math.sqrt(x * n / plane)) if bend else 0.0
        return x * (got["R_A"] + got["R_0"] / (1 - x * n / got["N_c"]) + more) - 1
    most = min(got["N_c"], plane) / n * (1 - 1e-9)
    x = sheet.numeric("x", brentq(used, 0.0, most) if used(most) > 0 else most, "",
                      N_("násobek zatížení, řešení {e} = 1", e=equation),
                      N_("Perry a Robertson; bez prohnutí vyjde rovný prut"))
    sheet.note(N_("Zkoušky prohnutých prutů nemáme, postup je ověřený jen výpočtem po vláknech, viz příručka."))
    if part.material.n < 9:
        sheet.note(N_("U materiálu s n pod 9 vyšel postup proti výpočtu po vláknech až o 17 % výš. Nechte si větší rezervu."))
    if max(part.cy, part.cz) > 1:
        sheet.note(N_("Vetknuté konce moment od prohnutí zmenší, výpočet to nezapočítává."))
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.given("x_r", straight.rf * project.to_ultimate, "", N_("násobek zatížení při vybočení rovného prutu"), column_list)
    rf = sheet.calc("RF", f"min({_pulled(sheet, part, loads, project, x, plane, got['N_c'])}, x_r/j_u)", "", N_("rezerva prohnutého prutu"))
    return judged("bow", BOW, ULTIMATE, rf, project.required, sheet, straight.picture)


def _first_over(size, limit: float, top: float, scale: float) -> float | None:
    """První násobek, kde ``size`` překročí mez. Tlak na vnitřní straně roste a pak klesá, proto se dohledávají i vrcholy mezi body."""
    steps = np.unique(np.concatenate([np.linspace(0.0, top, 200), np.minimum(np.geomspace(1e-3, 1e3, 100) * scale, top)]))
    values = [size(x) for x in steps]
    for i in range(1, len(steps)):
        if values[i] > limit:
            return float(brentq(lambda k: size(k) - limit, steps[i - 1], steps[i]))
        if i + 1 < len(steps) and values[i] >= max(values[i - 1], values[i + 1]):
            peak = minimize_scalar(lambda k: -size(k), bounds=(steps[i - 1], steps[i + 1]), method="bounded",
                                   options={"xatol": 1e-9 * steps[i + 1]}).x
            if size(peak) > limit:
                return float(brentq(lambda k: size(k) - limit, steps[i - 1], peak))
    return None


def straightened(part: Profile, loads: tuple[float, ...], project: Project) -> Check:
    """Tažený prohnutý prut: síla ho rovná, ale prohnutí, které zbývá, ho ohýbá."""
    sheet, m, s = Sheet(), part.material, part.section
    n, my, mz = loads
    _geometry(sheet, part)
    _demand(sheet, s, loads)
    sheet.given("F_ty", m.fty, "MPa", N_("mez kluzu v tahu"), m.source)
    sheet.given("F_tu", m.ftu, "MPa", N_("pevnost v tahu"), m.source)
    sheet.given("e_0", part.bow, "mm", N_("největší odchylka osy od přímky, u volného konce jeho vychýlení"))
    moment, axes = s.stress(0.0, my * 1000, mz * 1000), []
    for i, (a, b) in enumerate(_bends(part)[::2], 1):
        inertia = float(a * a * s.iy + 2 * a * b * s.iyz + b * b * s.iz)
        stiff = math.pi ** 2 * m.e * inertia * max(part.cy, part.cz) / part.length ** 2
        sheet.numeric(f"P_{i}", stiff, "N", N_("Eulerova síla kolem hlavní osy {i}; čím menší, tím víc se prut narovná", i=i))
        axes.append((s.stress(0.0, a, b) * part.bow, stiff))

    def extreme(k: float, sign: int) -> float:
        pull = k * -n
        bent = np.hypot(*(pull * stress / (1 + pull / stiff) for stress, stiff in axes))
        return float((sign * (pull / s.area - k * moment) + bent).max())
    rf, top = [], float((-n / s.area - moment).max())
    provided = N_("provozní zatížení jako násobek zadaného"), N_("početní zatížení jako násobek zadaného")
    for name, level, j, limit, sign, text in (
            ("x_y", "j_l", project.to_ultimate / project.safety, m.fty, 1, N_("násobek zatížení, kdy největší tah dojde k mezi kluzu")),
            ("x_t", "j_u", project.to_ultimate, m.ftu, 1, N_("násobek zatížení, kdy největší tah dojde k pevnosti")),
            ("x_c", "j_u", project.to_ultimate, m.fcy, -1, N_("násobek zatížení, kdy největší tlak dojde k mezi kluzu"))):
        over = _first_over(lambda k, sign=sign: extreme(k, sign), limit, min(m.ftu / top, RF_MAX), min(a[1] for a in axes) / -n)
        if level not in sheet.values:
            sheet.given(level, j, "", provided[level == "j_u"])
        if over is not None:
            sheet.numeric(name, over, "", text)
            rf.append(f"{name}/{level}")
    sheet.note(N_("Boulení stěn na vnitřní straně prohnutí tato kontrola neposuzuje."))
    if not rf:
        sheet.numeric("x_m", RF_MAX, "", N_("zatížení je zanedbatelné"))
        rf.append("x_m")
    least = sheet.calc("RF", f"min({', '.join(rf)})" if len(rf) > 1 else rf[0], "", N_("rezerva prohnutého prutu"))
    return judged("bent", N_("Tah prohnutého prutu"), ULTIMATE, least, project.required, sheet)


@lru_cache(maxsize=512)
def _wavy(part: Profile, my: float, mz: float) -> float:
    """Moment [N·m], při kterém se vyboulí stěny."""
    return onset(Sheet(), part, (0.0, my, mz))[0]


def _onset_bent(sheet: Sheet, part: Profile, loads: tuple[float, ...], x: float, straight: Check) -> float:
    """Počátek boulení tlačeného prutu s ohybem: průhyb roste a s ním i zadané momenty a moment od prohnutí.

    Poměry se sčítají; oblast bez vln je vypuklá, součet je proto na bezpečné straně.
    """
    bare, (n, my, mz), v = replace(part, bow=0.0, cases=()), loads, straight.sheet.values
    plane, limit, terms, share = math.inf, math.inf, ["x/x_cr"], 0.0 if math.isinf(x) else 1 / x
    grows, rate = 0.0, 0.0
    sheet.head(N_("Růst průhybu"))
    if my or mz:
        plane = sheet.given("P_E", v.get("P_E", _euler(part)), "N", N_("Eulerova síla pro zvětšení průhybu"), N_("list Vzpěr"))
        alone = _wavy(bare, my, mz)
        if math.isfinite(alone):
            sheet.numeric("x_o", alone, "", N_("násobek zadaných momentů, při kterém by se stěny vyboulily bez osové síly"))
            terms.append("(x/x_o)·(1/cos(π/2·√(x·N/P_E)) − 1)")
            grows = 1 / alone
    if part.bow:
        sheet.given("e_0", part.bow, "mm", N_("největší odchylka osy od přímky, u volného konce jeho vychýlení"))
        limit = sheet.given("N_c", v.get("N_c", _euler(part)), "N", N_("únosnost v osovém tlaku"), N_("list Vzpěr"))
        moments = [_wavy(bare, *b) for b in _bends(bare)]
        for i, m in enumerate((min(moments[:2]), min(moments[2:])), 1):
            if math.isfinite(m):
                sheet.numeric(f"M_{i}", m, "N·m", N_("moment k hlavní ose {i}, při kterém se stěny vyboulí, horší z obou směrů", i=i))
                rate = math.hypot(rate, 1 / m)
        terms.append("x·N·e_0·√(1/M_1² + 1/M_2²)/(1 − x·N/N_c)")
    most = min(plane, limit) / n * (1 - 1e-9)

    def used(k: float) -> float:
        more = k * grows * (1 / math.cos(math.pi / 2 * math.sqrt(k * n / plane)) - 1) if grows else 0.0
        return k * share + more + k * n * part.bow / 1000 * rate / (1 - k * n / limit) - 1
    top = min(most, 1 / share) if share else most
    return sheet.numeric("x_b", brentq(used, 0.0, top) if used(top) > 0 else top, "",
                         N_("násobek zatížení při vyboulení ohnutého prutu, řešení {e} = 1", e=" + ".join(terms)))


def _sensitive(part: Profile, loads: tuple[float, ...], project: Project, straight: Check, passes: bool) -> Check:
    """K listu vzpěru dopíše, co udělá běžné prohnutí a volnější uložení. Když by díl nevyhověl, upozorní."""
    if straight.rf is None:
        return straight
    texts, warnings = [], []
    if not part.bow and loads[0] > 0:
        rf = [bowed(replace(part, bow=part.length / k), loads, project, straight).rf for k in (1000, 500)]
        if None not in rf:
            texts.append(N_("Citlivost na prohnutí: s odchylkou L/1000 vychází RF {a:.2f}, s L/500 {b:.2f}.", a=_down(rf[0]),
                            b=_down(rf[1])))
            if rf[0] < project.required:  # type: ignore[operator]
                warnings.append(N_("Rovný prut vyhoví, prohnutý o 1/1000 délky ({e:.2g} mm) už ne, RF {a:.2f}. Ověřte jeho přímost a "
                                   "zadejte prohnutí.", e=part.length / 1000, a=_down(rf[0])))
    if max(part.cy, part.cz, part.ct) > 1 and (loads[0] > 0 or any(loads[1:])):
        loose = replace(part, cy=min(part.cy, 1.0), cz=min(part.cz, 1.0), ct=min(part.ct, 1.0))
        hinged = column(loose, loads, project)
        free = (bowed(loose, loads, project, hinged) if part.bow and loads[0] > 0 else hinged).rf
        if free is not None:
            texts.append(N_("Citlivost na uložení: bez vetknutí, s c nejvýš 1, vychází RF {a:.2f}.", a=_down(free)))
            if free < project.required:
                warnings.append(N_("Vyhoví jen díky uložení s c nad 1. Bez vetknutí vychází RF {a:.2f}, ověřte tuhost uložení.",
                                   a=_down(free)))
    steps = [Step("note", text) for text in texts]
    return replace(straight, sheet=Sheet([*straight.sheet.steps, *steps], straight.sheet.values),
                   warnings=tuple(warnings) if passes else ())


def _down(rf: float | None) -> float:
    return math.floor((rf or 0.0) * 100) / 100


def check(part: Profile, loads: tuple[float, ...], project: Project) -> list[Check]:
    sheet, straight, bent, by = Sheet(), column(part, loads, project), [], "x_cr"
    x, wave = onset(sheet, part, loads)
    if loads[0] > 0 and (part.bow or any(loads[1:])):
        x, by = _onset_bent(sheet, part, loads, x, straight), "x_b"
    if part.bow and loads[0]:
        bent = [bowed(part, loads, project, straight) if loads[0] > 0 else straightened(part, loads, project)]
    first, rest = onset_check(project, part, sheet, x, wave, None, ONSET_TITLE, by), [crippling(part, loads, project)]
    last = strength(part, loads, project)
    passes = all(c.state == OK for c in (straight, *bent)) and all(c.state != BAD for c in (first, *rest, last))
    return [first, *rest, _sensitive(part, loads, project, straight, passes), *bent, last]
