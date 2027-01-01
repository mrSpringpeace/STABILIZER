"""Stojina nosníku s výztuhami ve smyku: boulení plechu, po něm neúplný diagonální tah podle NACA TN 2661.

Zatížení je smykový tok. Napětí po vyboulení rostou rychleji než zatížení, proto se RF hledá jako násobek, při kterém nastane mez.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..i18n import N_, Note
from ..model.material import Material
from ..model.project import RIVETS, Girder, Project
from . import beamcolumn, general, lightened, ritz
from . import plasticity as pl
from . import tension as dt
from .cutout import Hole
from .plate import RITZ, buckling, onset_check
from .result import BAD, BEYOND, OK, OPEN, ULTIMATE, Check, judged, unjudged
from .sheet import Sheet

WEB, FORCED, COLUMN = N_("Pevnost stojiny"), N_("Zborcení výztuhy vlnami stojiny"), N_("Vzpěr výztuhy")
JOINTS, WHOLE, POST = N_("Nýty"), N_("Vyboulení stojiny i s výztuhami"), N_("Únosnost po vyboulení")
ONSET = N_("Boulení stojiny")
CHORD, END = N_("Pásnice"), N_("Konec stojiny")
LISTED = N_("list Boulení stojiny")
HOLED = N_("Postup pro lemované otvory vyžaduje, aby jeden nýt výztuhy unesl v tahu aspoň {c:.0f} N.")
BENDS = N_("Stojinu vyboulí ohyb nosníku a poddajné výztuhy vlny nezastaví. Pro takový stav nejsou podklady.")


@dataclass(frozen=True)
class Tensioned:
    """Stojina s výztuhami; ``x`` je násobek početního zatížení."""
    part: Girder
    q: float                                   # početní smykový tok
    q_cr: float                                # smykový tok při vyboulení

    @property
    def area(self) -> float:
        return self.part.section.area * self.part.pair

    @property
    def radius(self) -> float:
        """Poloměr setrvačnosti pro ohyb ze stojiny; oboustranné výztuhy k její střední rovině."""
        s, part = self.part.section, self.part
        return math.sqrt(s.iy / s.area + (part.arm ** 2 if part.double else 0.0))

    @property
    def effective(self) -> float:
        return self.area if self.part.double else self.area / (1 + (self.part.arm / self.radius) ** 2)

    @property
    def field(self) -> dt.Field:
        p = self.part
        return dt.Field(p.skin.e, p.skin.nu, p.material.e, p.chord.e, self.effective / (p.b * p.t), 2 * p.cap / (p.depth * p.t))

    def k(self, x: float) -> float:
        return dt.factor(x * self.q / self.q_cr)

    def tangent(self, x: float) -> float:
        return self.field.tangent(self.k(x))

    def upright(self, x: float) -> float:
        """Průměrné napětí výztuhy u stojiny [MPa]."""
        k = self.k(x)
        return k * self.tangent(x) * x * self.q / self.part.t / (self.field.across + 0.5 * (1 - k))

    def top(self, x: float) -> float:
        return self.upright(x) * dt.peak(self.part.b / self.part.length, self.k(x))

    @property
    def waves(self) -> float:
        """Síla, kterou vlny vybouleného plechu odtahují jeden nýt výztuhy [N]; na zatížení nezávisí."""
        p = self.part
        return (0.15 if p.double else 0.22) * p.t * p.skin.ftu * p.pitch

    @property
    def flexible(self) -> float:
        """Poddajnost pásnic ωd."""
        p = self.part
        return 0.7 * p.b * (p.t / (p.depth * p.stiff)) ** 0.25

    def shear(self, x: float) -> float:
        """Největší smykové napětí stojiny s opravou na úhel tahu a poddajnost pásnic."""
        k, t = self.k(x), self.tangent(x)
        uneven = 1 + k * float(np.interp(self.flexible, dt.FLEX, dt.C2))
        return x * self.q / self.part.t * (1 + k * k * ((1 + t * t) / (2 * t) - 1)) * uneven

    def squeeze(self, x: float) -> float:
        """Tlak v pásnici od diagonálního tahu [MPa]."""
        return self.k(x) * x * self.q * self.part.depth / (2 * self.part.cap * self.tangent(x))

    def local(self, x: float) -> float:
        """Místní ohyb pásnice nad výztuhou [N·mm]."""
        spread = float(np.interp(self.flexible, dt.FLEX, dt.C3))
        return self.k(x) * spread * x * self.q * self.part.b ** 2 * self.tangent(x) / 12

    def sideways(self, x: float) -> float:
        """Vodorovný tah plechu do krajní výztuhy [N/mm]."""
        return self.k(x) * x * self.q / self.tangent(x)

    def forced(self, x: float) -> float:
        return dt.forced(self.part.material, self.k(x), self.part.foot / self.part.t, self.part.double, self.part.skin)

    def length(self, x: float) -> float:
        """Vzpěrná délka: oboustranné výztuhy podpírá napnutý plech, u jednostranných nahrazuje výstřednost poloviční délka."""
        p = self.part
        if not p.double:
            return p.length / 2
        return p.length / math.sqrt(1 + self.k(x) ** 2 * max(3 - 2 * p.b / p.length, 0.0))

    def column(self, x: float) -> float:
        m = self.part.material
        fcy = m.fcy
        e = pl.core(m, self.part.section.sheets) * m.e
        elastic = math.pi ** 2 * e * (self.radius / self.length(x)) ** 2
        return min(tangent_stress(elastic, e, fcy, m.n), fcy)

    def split(self, x: float) -> float:
        """Snížení vzpěrné únosnosti oboustranných výztuh, které slabé nýty neudrží pohromadě."""
        p = self.part
        if not p.double or not p.cut:
            return 1.0
        return float(np.interp(p.cut * p.length / p.pitch / self.shearing(x), *dt.SPLIT))

    def shearing(self, x: float) -> float:
        """Potřebná únosnost všech nýtů výztuhy ve střihu [N], aby oboustranná výztuha nesla jako celek."""
        p = self.part
        return 2.5 * p.material.fcy * p.section.area * p.arm * p.length / (self.leg * self.length(x))

    @property
    def leg(self) -> float:
        """Výška výztuhy nad stojinou."""
        return float(np.ptp(self.part.section.points[:, 1])) + self.part.foot / 2

    def end(self, x: float) -> float:
        """Síla na konci výztuhy [N]."""
        p, force = self.part, self.upright(x) * self.effective
        if p.hole != "flanged":
            return force
        return max(force, self.least(x))

    def least(self, x: float) -> float:
        """Nejmenší síla na konci výztuhy u lemovaných otvorů, i bez diagonálního tahu."""
        p = self.part
        return 0.0024 * self.area * x * self.q * p.between / p.t ** 2 * p.clear / (p.clear - p.d)

    def edge(self, x: float) -> float:
        """Smykový tok v nýtech stojiny v pásnicích."""
        p = self.part
        flow = x * self.q * p.depth / (p.gauge or p.depth) * (1 + 0.414 * self.k(x))
        return max(flow, 1.25 * x * self.q * p.clear / (p.clear - p.d)) if p.hole == "flanged" else flow


def tangent_stress(elastic: float, e: float, fcy: float, n: float) -> float:
    """Euler s tečným modulem, F = Et/E · F_el; Et/E je čtverec redukce pro boulení."""
    return float(dt.brentq(lambda f: f - pl.eta(f, e, fcy, n) ** 2 * elastic, 0.0, elastic, xtol=1e-9 * elastic, rtol=1e-12))


def _start(part: Girder, q: float) -> Sheet:
    sheet = Sheet()
    sheet.head(N_("Zadání"))
    sheet.given("q", abs(q), "N/mm", N_("smykový tok"))
    sheet.given("t", part.t, "mm", N_("tloušťka stojiny"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    return sheet


def _upright(sheet: Sheet, now: Tensioned) -> None:
    part, s, m = now.part, now.part.section, now.part.material
    sheet.head(N_("Výztuha"))
    sheet.given("h_U", part.length, "mm", N_("délka výztuhy mezi nýty v pásnicích"))
    sheet.given("t_U", part.foot, "mm", N_("tloušťka paty výztuhy"))
    pl.member_steps(sheet, m, part.section.sheets, N_("modul pružnosti výztuhy"), "E_U")
    sheet.given("F_cy", m.fcy, "MPa", N_("mez kluzu výztuhy v tlaku"), m.source)
    sheet.given("A_s", s.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    sheet.given("e", part.arm, "mm", N_("těžiště výztuhy od střední roviny stojiny"))
    if part.double:
        sheet.numeric("rho", now.radius, "mm", N_("poloměr setrvačnosti dvojice výztuh ke střední rovině stojiny"))
        sheet.calc("A_U", "2*A_s", "mm²", N_("plocha dvojice výztuh"))
        sheet.calc("A_Ue", "A_U", "mm²", N_("účinná plocha, souměrná dvojice"), N_("NACA TN 2661, kap. 4.1"))
    else:
        sheet.numeric("rho", now.radius, "mm", N_("poloměr setrvačnosti výztuhy"))
        sheet.calc("A_U", "A_s", "mm²", N_("plocha výztuhy"))
        sheet.calc("A_Ue", "A_U/(1 + (e/rho)**2)", "mm²", N_("účinná plocha výstředně tlačené výztuhy"), N_("NACA TN 2661, rov. 22"))


def _tension(sheet: Sheet, now: Tensioned, project: Project) -> None:
    """Diagonální tah při početním zatížení."""
    part = now.part
    sheet.head(N_("Diagonální tah při početním zatížení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.given("q_cr", now.q_cr, "N/mm", N_("smykový tok na počátku boulení bez ohybu nosníku"), LISTED)
    dt.factor_steps(sheet, "j_u*q/q_cr")
    sheet.calc("tau", "j_u*q/t", "MPa", N_("smykové napětí"))
    sheet.given("h_e", part.depth, "mm", N_("výška mezi těžišti pásnic"))
    sheet.given("A_F", part.cap, "mm²", N_("plocha menší pásnice"))
    sheet.numeric("T", now.tangent(1.0), "", N_("tangens úhlu diagonálního tahu, z rovnosti přetvoření"), N_("NACA TN 2661, rov. 30"))
    sheet.calc("s_U", "k*T*tau/(A_Ue/(b*t) + 0.5*(1 - k))", "MPa", N_("průměrné tlakové napětí výztuhy u stojiny"),
               N_("NACA TN 2661, rov. 30a"))


def _unstiffened(sheet: Sheet) -> None:
    """Výztuhy napětí při boulení nemůžou snížit pod hodnotu dlouhé stojiny bez nich."""
    sheet.calc("F_2", "R_d*5.34*pi**2*E/(12*(1 - nu**2))*(t_e/h_c)**2", "MPa", N_("totéž bez výztuh, dlouhá stojina"),
               N_("NACA TN 2661, kap. 4.2"))
    sheet.calc("F_s_el", "max(F_1, F_2)", "MPa", N_("rozhoduje vyšší hodnota"))


def onset(sheet: Sheet, part: Girder) -> tuple[float, float, Hole | None]:
    """Smykový tok při vyboulení plechu mezi výztuhami a stojiny i s výztuhami, tvar vyboulení pole s otvorem."""
    m, found = part.skin, None
    pl.material_steps(sheet, m)
    sheet.given("lam", pl.cladding(m.clad, part.t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.calc("t_e", "lam*t", "mm", N_("účinná tloušťka"))
    sheet.head(N_("Pružné boulení mezi výztuhami"))
    sheet.given("d_c", part.between, "mm", N_("šířka pole, u oboustranných výztuh světlá, u jednostranných mezi řadami nýtů"))
    sheet.given("h_c", part.clear, "mm", N_("výška pole mezi pásnicemi"))
    figure = N_("NACA TN 2661, obr. 12(b)")
    sheet.given("t_U", part.foot, "mm", N_("tloušťka paty výztuhy"))
    sheet.given("t_F", part.tf, "mm", N_("tloušťka ramene pásnice"))
    sheet.numeric("R_h", float(np.interp(part.foot / part.t, dt.RATIO, dt.BOTH if part.double else dt.ONE)), "",
                  N_("vetknutí do výztuh ze zkoušek, 1 kloub, 1,62 vetknutí"), figure)
    sheet.numeric("R_d", float(np.interp(part.tf / part.t, dt.RATIO, dt.BOTH if part.twin else dt.ONE)), "",
                  N_("vetknutí do pásnic ze zkoušek"), figure)
    short, long, ra, rb = ("d_c", "h_c", "R_h", "R_d") if part.between <= part.clear else ("h_c", "d_c", "R_d", "R_h")
    sheet.calc("k_s", f"5.34 + 4*({short}/{long})**2", "", N_("součinitel boulení smykem, kloubové okraje"),
               N_("Gerard, Becker, NACA TN 3781"))
    sheet.calc("F_1", f"k_s*pi**2*E/(12*(1 - nu**2))*(t_e/{short})**2*({ra} + ({rb} - {ra})/2*({short}/{long})**3)", "MPa",
               N_("pružné kritické napětí pole mezi výztuhami"), N_("NACA TN 2661, rov. 32"))
    if part.hole:
        found = lightened.onset(sheet, part)
        sheet.calc("m_n", "max(b/(b - D), h_c/(h_c - D))", "", N_("zvýšení napětí v užším z obou řezů otvorem"))
        sheet.calc("F_s_el", "m_n*r_d*F_1", "MPa", N_("pružné kritické napětí v oslabeném průřezu"))
    else:
        _unstiffened(sheet)
    sheet.head(N_("Plasticita"))
    pl.shear(sheet, "F_s", "F_s_el")
    sheet.calc("q_1", "F_s*t_e/m_n" if part.hole else "F_s*t_e", "N/mm", N_("smykový tok při vyboulení plechu mezi výztuhami"))
    sheet.head(N_("Vyboulení stojiny i s výztuhami"))
    s, web = part.section, (part.b - part.d * bool(part.hole)) * part.t
    web *= pl.cladding(m.clad, part.t) / pl.core(part.material, s.sheets)      # jen jádra obou plechů
    if part.double:
        inertia = 2 * (s.iy + s.area * part.arm ** 2)
    else:
        inertia = s.iy + s.area * web / (s.area + web) * part.arm ** 2
    pl.member_steps(sheet, part.material, part.section.sheets, N_("modul pružnosti výztuhy"), "E_U")
    sheet.given("h_U", part.length, "mm", N_("délka výztuhy mezi nýty v pásnicích"))
    sheet.numeric("I", inertia, "mm⁴", N_("moment setrvačnosti výztuhy s plechem mezi otvory") if part.hole
                  else N_("moment setrvačnosti výztuhy s plechem šířky b"))
    d1 = sheet.calc("D_1", "E_U*I/b/1000", "N·m", N_("ohybová tuhost podél výztuh na jednotku šířky"))
    d2 = sheet.calc("D_2", "E*t_e**3/(12*(1 - nu**2))/1000" + "*(b - D)/b" * bool(part.hole), "N·m",
                    N_("ohybová tuhost napříč, jen plech"))
    sheet.numeric("k_g", general.buckling(d1, d2, d2, 1.0, 0.0, 1.0) / (d1 ** 3 * d2) ** 0.25, "",
                  N_("součinitel dlouhé ortotropní desky kloubově podepřené na pásnicích"), N_("vlastní číslo, shoda s Timošenkem a Gerem"))
    q_g = sheet.calc("q_g", "1000*k_g*(D_1**3*D_2)**(1/4)/h_U**2", "N/mm", N_("smykový tok při vyboulení i s výztuhami"))
    sheet.note(N_("Když je vyšší než u plechu, výztuhy zůstanou po vyboulení plechu rovné a vznikne diagonální tah."))
    sheet.head(N_("Počátek boulení"))
    sheet.calc("q_cr", "min(q_1, q_g)", "N/mm", N_("smykový tok na počátku boulení"))
    return sheet.values["q_1"], q_g, found


def bent(sheet: Sheet, part: Girder, moment: float) -> float:
    """Násobek zatížení při vyboulení, když se stojina ohýbá s nosníkem. Do vyboulení se protahuje stejně jako pásnice."""
    sheet.head(N_("Ohyb nosníku ve stojině"))
    sheet.given("M", abs(moment), "N·m", N_("ohybový moment nosníku v posuzovaném místě"))
    sheet.given("h_e", part.depth, "mm", N_("výška mezi těžišti pásnic"))
    sheet.given("A_F", part.cap, "mm²", N_("plocha menší pásnice"))
    sheet.calc("I_g", "2*A_F*(h_e/2)**2 + t*h_e**3/12", "mm⁴", N_("moment setrvačnosti nosníku s nevyboulenou stojinou"))
    sheet.calc("f_b", "1000*M*h_c/2/I_g*t/t_e", "MPa", N_("ohybové napětí na okraji stojiny"))
    v = sheet.values
    stiff = v["q_1"] <= v["q_g"]                                          # jinak se vlny šíří i přes výztuhy
    factor = (buckling(max(part.between / part.clear, 0.1), "SSSS", kb=1.0, nu=part.skin.nu).factor if stiff
              else ritz.strip(-1.0, 1.0, "SS", nu=part.skin.nu).k)
    sheet.numeric("k_b", factor, "", N_("součinitel boulení ohybem, kloubové okraje"),
                  RITZ)
    sheet.calc("F_b_el", "k_b*pi**2*E/(12*(1 - nu**2))*(t_e/h_c)**2" + "*r_d" * bool(part.hole), "MPa",
               N_("pružné kritické napětí v ohybu, otvor je snižuje nejvýš tolik jako ve smyku") if part.hole
               else N_("pružné kritické napětí v ohybu"))
    pl.compression(sheet, "F_b", "F_b_el")
    return sheet.calc("x_cr", "1/sqrt((q/q_cr)**2 + (f_b/F_b)**2)", "", N_("násobek zadaného zatížení při vyboulení"),
                      N_("Rs² + Rb² = 1, Niu, obr. 11.5.3"))


def outside(part: Girder) -> Note | None:
    """Proč po vyboulení neplatí metoda s diagonálním tahem."""
    if not (dt.family(part.skin) and dt.family(part.material)):
        return dt.NO_ALLOY
    if part.rivets == "countersunk":
        return N_("Dovolená napětí stojiny s diagonálním tahem neplatí pro zapuštěné nýty.")
    if part.foot < 0.6 * part.t:
        return N_("Pata výztuhy je tenčí než 0,6 tloušťky stojiny, takové výztuhy zkoušky s diagonálním tahem nepokrývají.")
    ratio = 0.7 * part.b * (part.t / (part.depth * part.stiff)) ** 0.25
    limits = [("he/t", 100, part.depth / part.t, 1500), ("b/he", 0.2, part.b / part.depth, 1),
              ("ωd", 0, ratio, 4)]
    if not part.double:
        limits.append(("s/b", 0, part.pitch / part.b, 0.25))
    for name, low, value, high in limits:
        if not low - 1e-6 <= value <= high + 1e-6:
            return N_("{name} = {v:.3g} je mimo rozsah metody {a:g} až {b:g}.", name=name, v=value, a=low, b=high)
    return None


def _yield(sheet: Sheet, part: Girder, project: Project) -> float:
    sheet.head(N_("Kluz"))
    sheet.given("j_l", project.to_ultimate / project.safety, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("F_ty", part.skin.fty, "MPa", N_("mez kluzu stojiny v tahu"), part.skin.source)
    return sheet.calc("RF_y", "0.5*F_ty/(j_l*q/t)", "", N_("kluz při provozním zatížení, čistý diagonální tah má napětí 2q/t"),
                      N_("NACA TN 2661, kap. 3.13"))


def unbuckled(part: Girder, q: float, project: Project, x: float) -> Check:
    """Stojina, která se do početního zatížení nevyboulí a pro diagonální tah nemá podklady nebo úplné zadání."""
    sheet = _start(part, q)
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.given("F_su", part.skin.fsu, "MPa", N_("pevnost ve smyku"), part.skin.source)
    sheet.calc("RF_u", "F_su/(j_u*q/t)", "", N_("smyk při početním zatížení"))
    sheet.note(N_("Oslabení dírami pro nýty výpočet nezahrnuje."))
    _yield(sheet, part, project)
    sheet.head(N_("Posouzení"))
    sheet.given("x_cr", x, "", N_("násobek zadaného zatížení při vyboulení"), LISTED)
    sheet.note(N_("Výpočet platí jen do vyboulení stojiny, proto rezervu omezuje i to."))
    rf = sheet.calc("RF", "min(RF_u, RF_y, x_cr/j_u)", "", N_("rezerva stojiny"))
    return judged("web", WEB, ULTIMATE, rf, project.required, sheet)


def web(now: Tensioned, project: Project) -> Check:
    part, sheet = now.part, _start(now.part, now.q / project.to_ultimate)
    _upright(sheet, now)
    _tension(sheet, now, project)
    sheet.head(N_("Největší napětí stojiny"))
    sheet.calc("C_1", "(1 + T**2)/(2*T) - 1", "", N_("oprava na úhel, 1/sin 2α − 1"), N_("NACA TN 2661, rov. 33a"))
    sheet.given("I_F", part.stiff, "mm⁴", N_("součet momentů setrvačnosti pásnic"))
    sheet.calc("w", "0.7*b*(t/(h_e*I_F))**(1/4)", "", N_("poddajnost pásnic ωd"), N_("NACA TN 2661, rov. 19a"))
    flexible = sheet.values["w"]
    sheet.numeric("C_2", float(np.interp(flexible, dt.FLEX, dt.C2)), "", N_("oprava na poddajnost pásnic, odečet z grafu"),
                  N_("NACA TN 2661, obr. 18"))
    sheet.calc("tau_m", "tau*(1 + k**2*C_1)*(1 + k*C_2)", "MPa", N_("největší smykové napětí"), N_("NACA TN 2661, rov. 33a"))
    sheet.given("F_tu", part.skin.ftu, "MPa", N_("pevnost stojiny v tahu"), part.skin.source)
    sheet.numeric("F_all", dt.allowed(part.skin, now.k(1.0)), "MPa",
                  N_("dovolené napětí v řadě nýtů pro toto k, přepočtené na Ftu"), N_("NACA TN 2661, obr. 19"))
    sheet.calc("U", "tau_m/F_all", "", N_("využití při početním zatížení"))
    x = dt.reach(lambda x: now.shear(x) / dt.allowed(part.skin, now.k(x)))
    dt.at_limit(sheet, x, now.k(x), [("tau_x", now.shear(x), "MPa", N_("největší smykové napětí, rovná se dovolenému"))])
    sheet.numeric("RF_u", x, "", N_("násobek početního zatížení na mezi únosnosti"))
    _yield(sheet, part, project)
    sheet.head(N_("Posouzení"))
    rf = sheet.calc("RF", "min(RF_u, RF_y)", "", N_("rezerva stojiny"))
    return judged("web", WEB, ULTIMATE, rf, project.required, sheet)


def forced(now: Tensioned, project: Project) -> Check:
    part, m = now.part, now.part.material
    sheet = _start(part, now.q / project.to_ultimate)
    _upright(sheet, now)
    _tension(sheet, now, project)
    sheet.head(N_("Zborcení paty"))
    sheet.note(N_("Vlny stojiny ohýbají patu výztuhy. Rozhoduje tloušťka paty proti stojině, ne štíhlost výztuhy."))
    sheet.numeric("m", dt.peak(part.b / part.length, now.k(1.0)), "", N_("největší k průměrnému napětí po délce výztuhy"),
                  N_("NACA TN 2661, obr. 15"))
    sheet.calc("s_m", "m*s_U", "MPa", N_("největší napětí výztuhy, v půlce délky"))
    dt.constant_steps(sheet, m, part.skin, part.double)
    sheet.calc("F_0_el", "C*k**(2/3)*(t_U/t)**(1/3)", "MPa", N_("dovolené napětí před opravou na plasticitu"),
               N_("NACA TN 2661, rov. 36 a 37"))
    sheet.given("n", m.n, "", N_("exponent křivky výztuhy, typická hodnota"), m.n_source)
    sheet.numeric("F_0", now.forced(1.0), "MPa", N_("dovolené napětí, řešení rovnice F = Es/E · F_el"), N_("NACA TN 2661, kap. 4.10"))
    if now.k(1.0) > 0:
        sheet.calc("U", "s_m/F_0", "", N_("využití při početním zatížení"))
    x = dt.reach(lambda x: now.top(x) / now.forced(x) if now.k(x) > 1e-9 else 0.0)
    dt.at_limit(sheet, x, now.k(x), [("s_x", now.top(x), "MPa", N_("největší napětí výztuhy, rovná se dovolenému"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva do zborcení výztuhy"))
    return judged("crippling", FORCED, ULTIMATE, rf, project.required, sheet)


def column(now: Tensioned, project: Project) -> Check:
    part, m = now.part, now.part.material
    sheet = _start(part, now.q / project.to_ultimate)
    _upright(sheet, now)
    _tension(sheet, now, project)
    sheet.head(N_("Vzpěr"))
    if part.double:
        sheet.calc("L_e", "h_U/sqrt(1 + k**2*max(3 - 2*b/h_U, 0))", "mm", N_("vzpěrná délka, výztuhu podpírá napnutý plech"),
                   N_("NACA TN 2661, rov. 35"))
        sheet.calc("f_U", "s_U", "MPa", N_("napětí pro vzpěr"))
    else:
        sheet.calc("L_e", "h_U/2", "mm", N_("náhradní délka výstředně tlačené výztuhy"), N_("NACA TN 2661, kap. 4.11"))
        sheet.calc("f_U", "s_U*A_Ue/A_U", "MPa", N_("průměrné napětí po průřezu"), N_("NACA TN 2661, rov. 38"))
    sheet.calc("F_e", "pi**2*E_U*(rho/L_e)**2", "MPa", N_("pružné napětí při vybočení"), N_("Euler"))
    sheet.given("n", m.n, "", N_("exponent křivky výztuhy, typická hodnota"), m.n_source)
    sheet.numeric("F_c", now.column(1.0), "MPa", N_("dovolené napětí, Euler s tečným modulem, nejvýš mez kluzu"), N_("Niu, kap. 10.2"))
    if part.double and part.cut:
        _split(sheet, now)
        sheet.numeric("phi", now.split(1.0), "", N_("snížení únosnosti kvůli slabším nýtům"), N_("NACA TN 2661, obr. 21"))
        sheet.calc("F_c", "phi*F_c", "MPa", N_("dovolené napětí snýtované dvojice"))
    elif part.double:
        sheet.note(N_("Platí, jen když nýty drží dvojici pohromadě. Zadejte jejich únosnost ve střihu, slabé nýty vzpěr snižují."))
    single = not part.double
    sheet.calc("U", "max(f_U/F_c, s_U/F_cy)" if single else "f_U/F_c", "", N_("využití při početním zatížení"))
    share = now.effective / now.area
    x = dt.reach(lambda x: max(now.upright(x) * share / (now.column(x) * now.split(x)), now.upright(x) / sheet.values["F_cy"] * single))
    dt.at_limit(sheet, x, now.k(x), [("f_x", now.upright(x) * share, "MPa", N_("napětí pro vzpěr v tu chvíli"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva do vybočení výztuhy"))
    return judged("column", COLUMN, ULTIMATE, rf, project.required, sheet)


def _split(sheet: Sheet, now: Tensioned) -> None:
    part = now.part
    sheet.head(N_("Nýty dvojice výztuh ve střihu"))
    sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.numeric("B", now.leg, "mm", N_("výška výztuhy nad stojinou"))
    if "L_e" not in sheet.values:
        sheet.calc("L_e", "h_U/sqrt(1 + k**2*max(3 - 2*b/h_U, 0))", "mm", N_("vzpěrná délka, výztuhu podpírá napnutý plech"),
                   N_("NACA TN 2661, rov. 35"))
    sheet.calc("P_R", "2.5*F_cy*A_s*e*h_U/(B*L_e)", "N", N_("potřebná únosnost všech nýtů výztuhy, aby nesla jako celek"),
               N_("Niu, rov. 12.4.17; NACA TN 2661, rov. 40"))
    if part.cut:
        sheet.given("P_s", part.cut, "N", N_("únosnost nýtu ve střihu"), N_("zadal uživatel"))
        sheet.calc("P_a", "P_s*h_U/s", "N", N_("únosnost všech nýtů výztuhy"))


def rivets(now: Tensioned, project: Project, buckled: bool, flat: float) -> Check:
    """Nýty stojiny; ``flat`` je násobek početního zatížení, při kterém se stojina vyboulí."""
    part, sheet = now.part, _start(now.part, now.q / project.to_ultimate)
    if buckled:
        _upright(sheet, now)
        _tension(sheet, now, project)
    else:
        sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
        sheet.given("h_e", part.depth, "mm", N_("výška mezi těžišti pásnic"))
        sheet.given("k", now.k(1.0), "", N_("součinitel diagonálního tahu, stojina se nevyboulí"))
    sheet.head(N_("Nýty stojiny v pásnicích"))
    sheet.given("h_R", part.gauge or part.depth, "mm", N_("výška mezi řadami nýtů v pásnicích"))
    edge = sheet.calc("q_R", "j_u*q*h_e/h_R*(1 + 0.414*k)", "N/mm", N_("početní smykový tok v nýtech"), N_("NACA TN 2661, rov. 34"))
    flanged = part.hole == "flanged"
    if flanged:
        sheet.given("h_c", part.clear, "mm", N_("výška pole mezi pásnicemi"))
        sheet.given("D", part.d, "mm", N_("průměr otvoru"))
        edge = sheet.calc("q_R", "max(q_R, 1.25*j_u*q*h_c/(h_c - D))", "N/mm", N_("totéž nad lemovaným otvorem, platí vyšší hodnota"),
                          N_("Niu, rov. 13.3.6, str. 542"))
    if part.seam:
        sheet.given("q_a", part.seam, "N/mm", N_("únosnost nýtů stojiny v pásnici"), N_("zadal uživatel"))
    if not buckled:
        end = 0.0
        if flanged:
            sheet.given("d_c", part.between, "mm", N_("šířka pole, u oboustranných výztuh světlá, u jednostranných mezi řadami nýtů"))
            sheet.given("A_U", now.area, "mm²", N_("plocha výztuhy, u oboustranných obou"))
            end = sheet.calc("P_U", "0.0024*A_U*j_u*q*d_c/t**2*h_c/(h_c - D)", "N",
                             N_("nejmenší síla na konci výztuhy u lemovaných otvorů"), N_("Niu, rov. 13.3.7, str. 542"))
        joint = part.joint if flanged and part.joint else math.inf
        if flanged and part.joint:
            sheet.given("P_e", part.joint, "N", N_("únosnost nýtů na konci výztuhy"), N_("zadal uživatel"))
        seam = part.seam or math.inf
        rf = dt.reach(lambda x: max(now.edge(x) / seam, now.least(x) / joint if flanged else 0.0))
        if rf >= project.required and flanged and part.pull < now.waves:
            return unjudged("rivets", JOINTS, ULTIMATE, (HOLED[0], {"c": now.waves}), BEYOND if part.pull else OPEN, sheet)
        if rf >= project.required and not part.seam and now.q:
            return unjudged("rivets", JOINTS, ULTIMATE, N_("Zadejte únosnost nýtů stojiny v pásnici. Při početním zatížení musí unést "
                                                          "{a:.0f} N/mm.", a=edge), OPEN, sheet)
        if rf >= project.required and flanged and not part.joint and now.q:
            return unjudged("rivets", JOINTS, ULTIMATE, N_("Zadejte únosnost nýtů na konci výztuhy. Při početním zatížení musí unést "
                                                          "{b:.0f} N.", b=end), OPEN, sheet)
        if now.q and (not part.seam or flanged and not part.joint):
            sheet.note(N_("Chybí únosnost nýtů. Nevyhovuje ale už to, co zadané je."))
        sheet.numeric("RF", rf, "", N_("rezerva nýtů"))
        return judged("rivets", JOINTS, ULTIMATE, rf, project.required, sheet)
    sheet.head(N_("Nýty na konci výztuhy"))
    end = sheet.calc("P_U", "s_U*A_Ue", "N", N_("síla výztuhy do pásnice"), N_("NACA TN 2661, rov. 39"))
    if flanged:
        sheet.given("d_c", part.between, "mm", N_("šířka pole, u oboustranných výztuh světlá, u jednostranných mezi řadami nýtů"))
        end = sheet.calc("P_U", "max(P_U, 0.0024*A_U*j_u*q*d_c/t**2*h_c/(h_c - D))", "N",
                         N_("totéž u lemovaných otvorů, platí vyšší hodnota"), N_("Niu, rov. 13.3.7, str. 542"))
    if part.joint:
        sheet.given("P_e", part.joint, "N", N_("únosnost nýtů na konci výztuhy"), N_("zadal uživatel"))
    sheet.head(N_("Nýty výztuhy v tahu"))
    if "s" not in sheet.values:
        sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("F_tu", part.skin.ftu, "MPa", N_("pevnost stojiny v tahu"), part.skin.source)
    pull = sheet.calc("P_n", f"{0.15 if part.double else 0.22}*t*F_tu*s", "N", N_("potřebná únosnost jednoho nýtu, nezávisí na zatížení"),
                      N_("NACA TN 2661, rov. 41 a 42"))
    if part.pull:
        sheet.given("P_t", part.pull, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    if part.double:
        _split(sheet, now)
        sheet.note(N_("Slabší nýty snižují únosnost ve vzpěru, je to započítané v listu Vzpěr výztuhy."))
    sheet.head(N_("Boulení mezi nýty výztuhy"))
    def holds(metal: Material, t: float) -> tuple[float, float, float]:
        """Jmenovité napětí při vyboulení plechu mezi nýty, podíl jádra a mez kluzu jádra."""
        lam, core = pl.cladding(metal.clad, t), metal.core if metal.clad else metal.fcy
        elastic = 0.9 * RIVETS[part.rivets] * metal.e * (lam * t / part.pitch) ** 2
        return lam * min(pl.reduced(elastic, metal.e, core, metal.n), core), lam, core
    m, thick = min(((part.skin, part.t), (part.material, part.foot)), key=lambda p: holds(*p)[0])
    _, lam, fcy = holds(m, thick)
    sheet.given("t_n", lam * thick, "mm", N_("účinná tloušťka slabšího plechu, stojiny nebo paty výztuhy"))
    sheet.given("E_n", m.e, "MPa", N_("modul pružnosti tohoto plechu"), m.source)
    sheet.given("c", RIVETS[part.rivets], "", N_("vetknutí plechu pod hlavou nýtu"), N_("Niu, str. 613 a 614"))
    sheet.calc("F_r_el", "0.9*c*E_n*(t_n/s)**2", "MPa", N_("pružné napětí při boulení mezi nýty"), N_("Niu, rov. 14.3.1, str. 613"))
    between = sheet.numeric("F_r", min(pl.reduced(sheet.values["F_r_el"], m.e, fcy, m.n), fcy), "MPa",
                            N_("skutečné napětí, řešení rovnice F = η · F_el"), pl.ETA_C)
    if m.clad:
        sheet.given("lam_n", lam, "", N_("redukce tloušťky plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
        between = sheet.calc("F_rn", "lam_n*F_r", "MPa", N_("kritické napětí vztažené na celou tloušťku"))
    sheet.numeric("s_m", now.top(1.0), "MPa", N_("největší napětí výztuhy při početním zatížení"),
                  N_("list Zborcení výztuhy vlnami stojiny"))
    needs = {"a": edge, "b": end, "c": pull}
    seam, joint = part.seam or math.inf, part.joint or math.inf
    x = dt.reach(lambda x: max(now.edge(x) / seam, now.end(x) / joint, now.top(x) / between))
    carried = not now.q or part.seam and part.joint            # bez smyku nýty v pásnicích nic nenesou
    complete = carried and part.pull and (part.cut or not part.double)
    weak = 0 < part.pull < pull
    known = min(x, flat) if weak else x            # slabé nýty: plech se nesmí vyboulit
    if known < project.required and not complete:
        sheet.note(N_("Chybí únosnost nýtů. Nevyhovuje ale už to, co zadané je."))
        if weak:
            sheet.note(dt.NEED)
        sheet.numeric("RF", known, "", N_("rezerva nýtů"))
        return judged("rivets", JOINTS, ULTIMATE, known, project.required, sheet)
    if not complete:
        reason = N_("Zadejte únosnosti nýtů. Při početním zatížení musí unést: stojina v pásnici {a:.0f} N/mm, konec výztuhy {b:.0f} N, "
                    "jeden nýt výztuhy v tahu {c:.0f} N.", **needs)
        if part.double:
            reason = N_("Zadejte únosnosti nýtů. Při početním zatížení musí unést: stojina v pásnici {a:.0f} N/mm, konec výztuhy "
                        "{b:.0f} N, jeden nýt výztuhy v tahu {c:.0f} N a ve střihu {d:.0f} N.",
                        **needs, d=sheet.values["P_R"] * part.pitch / part.length)
        return unjudged("rivets", JOINTS, ULTIMATE, reason, OPEN, sheet)
    if flanged and weak and known >= project.required:
        return unjudged("rivets", JOINTS, ULTIMATE, (HOLED[0], {"c": pull}), BEYOND, sheet)
    sheet.head(N_("Posouzení"))
    sheet.numeric("x_n", x, "", N_("násobek početního zatížení, při kterém první z nýtů nebo plech mezi nimi dosáhne únosnosti"))
    sheet.note(dt.NEED)
    if part.pull >= pull:
        rf = sheet.calc("RF", "x_n", "", N_("rezerva nýtů"))
    else:
        sheet.given("x_b", flat, "", N_("násobek početního zatížení při vyboulení stojiny"), LISTED)
        rf = sheet.calc("RF", "min(x_n, x_b)", "", N_("rezerva nýtů"))
    return judged("rivets", JOINTS, ULTIMATE, rf, project.required, sheet)


def chord(now: Tensioned, moment: float, project: Project, buckled: bool, most: float = math.inf) -> Check:
    """Tlačená pásnice: ohyb nosníku, přitížení diagonálním tahem a místní ohyb. Výpočet platí do násobku ``most``."""
    part, m, j = now.part, now.part.chord, project.to_ultimate
    sheet = _start(part, now.q / j)
    if buckled:
        _upright(sheet, now)
        _tension(sheet, now, project)
    else:
        sheet.given("j_u", j, "", N_("početní zatížení jako násobek zadaného"))
        sheet.given("h_e", part.depth, "mm", N_("výška mezi těžišti pásnic"))
        sheet.given("A_F", part.cap, "mm²", N_("plocha menší pásnice"))
    sheet.head(N_("Ohyb nosníku"))
    sheet.given("M", abs(moment), "N·m", N_("ohybový moment nosníku v posuzovaném místě"))
    bend = sheet.calc("s_b", "1000*j_u*M/(h_e*A_F)", "MPa", N_("tlak v pásnici od ohybu, stojina ohyb nenese"), N_("Niu, rov. 12.4.20"))
    extra = turn = 0.0
    if buckled:
        sheet.head(N_("Přitížení pásnic diagonálním tahem"))
        extra = sheet.calc("s_F", "k*q*j_u*h_e/(2*A_F*T)", "MPa", N_("tlak v pásnici navíc k ohybu nosníku"),
                           N_("NACA TN 2661, kap. 4.16"))
        sheet.given("I_F", part.stiff, "mm⁴", N_("součet momentů setrvačnosti pásnic"))
        flexible = sheet.calc("w", "0.7*b*(t/(h_e*I_F))**(1/4)", "", N_("poddajnost pásnic ωd"), N_("NACA TN 2661, rov. 19a"))
        sheet.numeric("C_3", float(np.interp(flexible, dt.FLEX, dt.C3)), "", N_("rozdělení tahu podél pásnice, odečet z grafu"),
                      N_("NACA TN 2661, obr. 18"))
        turn = sheet.calc("M_F", "k*C_3*j_u*q*b**2*T/12/1000", "N·m", N_("místní ohyb pásnice nad výztuhou, uprostřed pole poloviční"),
                          N_("NACA TN 2661, kap. 4.16"))
    plain = dt.reach(lambda x: (x * bend + now.squeeze(x)) / part.crush) if part.crush else math.inf
    if not part.modulus and plain < project.required:
        sheet.given("F_cc", part.crush, "MPa", N_("napětí při cripplingu pásnice"), N_("zadal uživatel"))
        sheet.note(N_("Chybí průřezový modul pásnice. Nevyhovuje ale už tlak bez místního ohybu."))
        rf = sheet.numeric("RF", plain, "", N_("rezerva pásnice"))
        return judged("chord", CHORD, ULTIMATE, rf, project.required, sheet)
    if not part.crush or not part.modulus:
        reason = N_("Zadejte napětí při cripplingu a průřezový modul pásnice. Při početním zatížení ji tlačí {a:.0f} MPa a místně ohýbá "
                    "{b:.0f} N·m.", a=bend + extra, b=turn)
        return unjudged("chord", CHORD, ULTIMATE, reason, OPEN, sheet)
    sheet.head(N_("Posouzení"))
    sheet.given("F_cc", part.crush, "MPa", N_("napětí při cripplingu pásnice"), N_("zadal uživatel"))
    sheet.given("F_tu", m.ftu, "MPa", N_("pevnost pásnice v tahu"), m.source)
    if buckled:
        sheet.given("W", part.modulus, "mm³", N_("průřezový modul slabší pásnice"), N_("zadal uživatel"))
        sheet.calc("s_l", "1000*M_F/W", "MPa", N_("napětí od místního ohybu"), N_("Niu, rov. 12.4.23"))
    sheet.calc("U", "(s_b + s_F)/F_cc + s_l/F_tu" if buckled else "s_b/F_cc", "", N_("využití při početním zatížení"),
               N_("Niu, str. 498, krok f4"))
    sheet.note(N_("Tažená pásnice stejného průřezu má využití menší. Oslabení dírami pro nýty a vybočení pásnice do strany výpočet "
                  "nezahrnuje."))
    x = min(most, dt.reach(lambda x: (x * bend + now.squeeze(x)) / part.crush + now.local(x) / part.modulus / m.ftu))
    if buckled:
        dt.at_limit(sheet, x, now.k(x), [("s_x", x * bend + now.squeeze(x), "MPa", N_("tlak v pásnici v tu chvíli")),
                                         ("s_y", now.local(x) / part.modulus, "MPa", N_("napětí od místního ohybu v tu chvíli"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva pásnice"))
    return judged("chord", CHORD, ULTIMATE, rf, project.required, sheet)


def end(now: Tensioned, project: Project) -> Check | None:
    """Konec stojiny: tah plechu nemá na druhé straně krajní výztuhy protiváhu a ohýbá ji. Niu, kap. 12.6."""
    part, j = now.part, project.to_ultimate
    if part.end == "inner":
        return None
    sheet = _start(part, now.q / j)
    _upright(sheet, now)
    _tension(sheet, now, project)
    sheet.head(N_("Tah plechu na konci stojiny"))
    side = sheet.calc("w_h", "k*j_u*q/T", "N/mm", N_("vodorovný tah plechu do krajní výztuhy"), N_("Niu, rov. 12.6.1"))
    if not part.end:
        return unjudged("end", END, ULTIMATE, N_("Vyberte, jak stojina na konci nosníku končí. Vyboulený plech tam táhne za krajní výztuhu "
                                                 "{w:.0f} N/mm.", w=side), OPEN, sheet)
    return (_single if part.end == "post" else _bay)(now, project, sheet)


def _column(sheet: Sheet, part: Girder) -> float:
    m = part.material
    fcy = m.fcy
    sheet.head(N_("Krajní výztuha"))
    sheet.given("A_p", part.post, "mm²", N_("plocha krajní výztuhy"))
    sheet.given("I_o", part.post_out, "mm⁴", N_("moment setrvačnosti pro vybočení ze stojiny"))
    sheet.given("F_cc", part.post_crush, "MPa", N_("napětí při cripplingu krajní výztuhy"), N_("zadal uživatel"))
    elastic = sheet.calc("F_e", "pi**2*E_U*I_o/(A_p*h_U**2)", "MPa", N_("pružné napětí při vybočení"), N_("Euler"))
    sheet.given("n", m.n, "", N_("exponent křivky výztuhy, typická hodnota"), m.n_source)
    return sheet.numeric("F_c", min(tangent_stress(elastic, sheet.values["E_U"], fcy, m.n), part.post_crush), "MPa",
                         N_("dovolené napětí, Euler s tečným modulem, nejvýš crippling"), N_("Niu, kap. 10.2"))


def _single(now: Tensioned, project: Project, sheet: Sheet) -> Check:
    """Jedna krajní výztuha jako nosník s osovým tlakem."""
    part, long = now.part, now.part.length

    def push(x: float) -> float:
        return now.k(x) * x * now.q * part.b * now.tangent(x) / 2
    sheet.calc("P_p", "k*j_u*q*b*T/2", "N", N_("tlak v krajní výztuze, svislý tah z poloviny pole"), N_("Niu, obr. 12.6.1"))
    if not min(part.post, part.post_out, part.post_in, part.post_w, part.post_crush):
        reason = N_("Zadejte průřez krajní výztuhy. Při početním zatížení ji tlačí {p:.0f} N a v rovině stojiny ohýbá {m:.0f} N·m.",
                    p=push(1.0), m=now.sideways(1.0) * long ** 2 / 8000)
        return unjudged("end", END, ULTIMATE, reason, OPEN, sheet)
    allowed = _column(sheet, part)

    def moment(x: float) -> float:
        return now.sideways(x) * long ** 2 * beamcolumn.moments(1.0, push(x) * long ** 2 / (sheet.values["E_U"] * part.post_in))[0]

    def used(x: float) -> float:
        return push(x) / part.post / allowed + moment(x) / part.post_w / part.post_crush
    sheet.head(N_("Posouzení"))
    sheet.given("I_p", part.post_in, "mm⁴", N_("moment setrvačnosti v rovině stojiny"))
    sheet.given("W_p", part.post_w, "mm³", N_("průřezový modul v rovině stojiny"))
    if math.isfinite(moment(1.0)):
        sheet.numeric("M_p", moment(1.0) / 1000, "N·m", N_("největší ohyb, w_h·h_U²/8 zvětšené osovým tlakem"), N_("Niu, str. 524"))
        sheet.calc("U", "P_p/(A_p*F_c) + 1000*M_p/(W_p*F_cc)", "", N_("využití při početním zatížení"))
    sheet.note(N_("Výstřednost krajní výztuhy proti stojině výpočet nezahrnuje."))
    x = dt.reach(used)
    dt.at_limit(sheet, x, now.k(x), [("P_x", push(x), "N", N_("tlak v krajní výztuze v tu chvíli")),
                                     ("M_x", moment(x) / 1000, "N·m", N_("ohyb krajní výztuhy v tu chvíli"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva konce stojiny"))
    return judged("end", END, ULTIMATE, rf, project.required, sheet)


def _bay(now: Tensioned, project: Project, sheet: Sheet) -> Check:
    """Krajní pole, které se nesmí vyboulit: s krajní výztuhou tvoří nosník, který nese vodorovný tah plechu."""
    part, m = now.part, now.part.skin
    if not min(part.bay, part.bay_t, part.post, part.post_out, part.post_crush):
        return unjudged("end", END, ULTIMATE, N_("Zadejte šířku a tloušťku krajního pole a průřez krajní výztuhy."), OPEN, sheet)

    def flow(x: float) -> float:
        return x * now.q + now.sideways(x) * part.depth / (2 * part.bay)

    def push(x: float) -> float:
        return now.sideways(x) * part.length ** 2 / (8 * part.bay)
    sheet.head(N_("Smyk krajního pole"))
    sheet.given("b_k", part.bay, "mm", N_("šířka krajního pole"))
    sheet.given("t_k", part.bay_t, "mm", N_("tloušťka krajního pole i se zesílením"))
    sheet.calc("q_h", "w_h*h_e/(2*b_k)", "N/mm", N_("smykový tok od vodorovného tahu, u pásnice"), N_("Niu, str. 525"))
    sheet.calc("q_m", "j_u*q + q_h", "N/mm", N_("největší smykový tok, u jedné pásnice se toky sčítají"), N_("Niu, str. 525"))
    sheet.note(N_("Program počítá s největším tokem po celé výšce pole, protože směr zatížení může být i opačný."))
    sheet.given("h_k", part.bay_h or part.clear, "mm", N_("největší výška pole mezi vodorovnými výztuhami"))
    short, long = ("b_k", "h_k") if part.bay <= (part.bay_h or part.clear) else ("h_k", "b_k")
    pl.material_steps(sheet, m)
    sheet.given("lam", pl.cladding(m.clad, part.bay_t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.calc("k_s", f"5.34 + 4*({short}/{long})**2", "", N_("součinitel boulení smykem, kloubové okraje"),
               N_("Gerard, Becker, NACA TN 3781"))
    sheet.calc("F_s_el", f"k_s*pi**2*E/(12*(1 - nu**2))*(lam*t_k/{short})**2", "MPa", N_("pružné kritické napětí krajního pole"))
    pl.shear(sheet, "F_s", "F_s_el")
    sheet.given("F_su", m.fsu, "MPa", N_("pevnost ve smyku"), m.source)
    most = sheet.calc("q_k", "min(F_s*lam*t_k, F_su*t_k)", "N/mm", N_("smykový tok, který pole unese bez vyboulení"))
    allowed = _column(sheet, part)
    sheet.calc("P_p", "w_h*h_U**2/(8*b_k)", "N", N_("tlak v krajní výztuze z ohybu krajního pole vodorovným tahem"))
    sheet.head(N_("Posouzení"))
    ties = part.seam * (part.gauge or part.depth) / part.depth if part.seam else math.inf
    if part.seam:
        sheet.given("q_a", part.seam, "N/mm", N_("únosnost nýtů stojiny v pásnici"), N_("zadal uživatel"))
        sheet.given("h_R", part.gauge or part.depth, "mm", N_("výška mezi řadami nýtů v pásnicích"))
    sheet.calc("U", f"max(q_m/q_k, P_p/(A_p*F_c){', q_m*h_e/(h_R*q_a)' if part.seam else ''})", "", N_("využití při početním zatížení"))
    x = dt.reach(lambda x: max(flow(x) / min(most, ties), push(x) / part.post / allowed))
    dt.at_limit(sheet, x, now.k(x), [("q_x", flow(x), "N/mm", N_("smykový tok krajního pole v tu chvíli")),
                                     ("P_x", push(x), "N", N_("tlak v krajní výztuze v tu chvíli"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva konce stojiny"))
    return judged("end", END, ULTIMATE, rf, project.required, sheet)


def _plain(part: Girder, moment: float, project: Project, x: float, now: Tensioned, around: list[Check]) -> list[Check]:
    """Kontroly, které platí i bez diagonálního tahu."""
    out = [unbuckled(part, now.q / project.to_ultimate, project, x), *around, rivets(now, project, False, x / project.to_ultimate),
           chord(now, moment, project, False, x / project.to_ultimate)]
    last = end(now, project) if part.end == "bay" else None  # krajní pole nese smyk, i když se stojina nevyboulí
    return [*out, last] if last else out


def _unsheared(now: Tensioned, moment: float, project: Project, flat: float, trouble: Note | None, soft: bool) -> list[Check]:
    """Samotný ohyb nosníku. Bez smyku nevznikne diagonální tah, podmínky nezávislé na zatížení ale platí stejně jako s ním."""
    part, out, buckled = now.part, [], flat * project.to_ultimate < project.stays_flat
    small = lightened.small(part) if part.hole == "flanged" else None
    if small:
        out.append(unjudged("stiffness", POST, ULTIMATE, small, BEYOND))
    wrong = lightened.unfit(part) if part.hole == "ring" else None
    if wrong:
        out.append(unjudged("ring", lightened.RING, ULTIMATE, wrong, BEYOND))
    elif part.hole == "ring" and not part.hold:
        out.append(unjudged("ring", lightened.RING, ULTIMATE,
                            N_("Zadejte únosnost nýtů prstence. Bez ní se prstenec nedá započítat do boulení stojiny.")))
    if buckled and trouble and not (soft and trouble is not BENDS):
        flange = chord(now, moment, project, False)
        return [*out, unjudged("post", POST, ULTIMATE, trouble, BEYOND), *([flange] if flange.state == BAD else [])]
    most = math.inf
    if soft or trouble:
        most = flat                                       # za vyboulením podklady nejsou, rezerva dál nesahá
        if part.hole == "flanged":
            out.append(rivets(now, project, False, flat))
    else:
        pinned = rivets(now, project, True, flat)
        if buckled or part.hole == "flanged" or part.pull and pinned.state != OPEN and pinned.rf == flat:
            out.append(pinned)
        elif pinned.state == OPEN:
            most = flat
    return [*out, chord(now, moment, project, False, most)]


def check(part: Girder, loads: tuple[float, ...], project: Project) -> list[Check]:
    q, moment = abs(loads[0]), loads[1]
    sheet = _start(part, q)
    between, whole, found = onset(sheet, part)
    x = bent(sheet, part, moment) if moment else sheet.calc("x_cr", "q_cr/q", "", N_("násobek zadaného zatížení při vyboulení"))
    alone = min(between, whole) / q if q else math.inf    # vyboulení samotným smykem; ohyb pak převezmou pásnice
    tau, bend = q / sheet.values["t_e"], sheet.values.get("f_b", 0.0)
    if whole < between or found and alone > x * math.sqrt(2):
        shape = None                                      # vlny jdou přes výztuhy, nebo boulí ohyb a tvar s otvorem je jen pro smyk
    else:
        most = max(tau, bend)
        shape = found or buckling(max(part.between / part.clear, 0.1), "SSSS", nu=part.skin.nu, ks=tau / most, kb=bend / most,
                                  shape=True).shape
    first = onset_check(project, part, sheet, x, shape, None, ONSET)
    flat, alone = x / project.to_ultimate, alone / project.to_ultimate           # dál jako násobky početního zatížení
    buckled, soft, flanged = x < project.stays_flat, whole < between, part.hole == "flanged"
    now = Tensioned(part, q * project.to_ultimate, min(between, whole))
    trouble = outside(part) or (lightened.outside(part) if flanged else None)
    if soft and flat < project.required <= alone:
        trouble = BENDS
    if not q:
        return [first, *_unsheared(now, moment, project, flat, trouble, soft)]
    extra = {"flanged": (lightened.strength, lightened.upright), "ring": (lightened.ring,)}.get(part.hole, ())
    around = [run(part, q, project) for run in extra]
    # co plyne z rovnováhy, platí i po vyboulení ohybem; až vyboulení smykem síly přeskupí
    sure = [*around, rivets(now, project, False, flat), chord(now, moment, project, False)]
    sure += [end(now, project)] if part.end == "bay" else []      # type: ignore[list-item]
    early = [c for c in sure if c.state == BAD and c.rf is not None and c.rf < alone]
    if buckled and soft and trouble is not BENDS:
        out = _start(part, q)
        out.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
        out.given("q_g", whole, "N/mm", N_("smykový tok při vyboulení i s výztuhami"), LISTED)
        out.note(N_("Výztuhy jsou poddajné, vyboulí se společně se stojinou a diagonální tah nevznikne."))
        safe = bool(moment) and flat >= project.required
        if safe:
            out.given("x_cr", x, "", N_("násobek zadaného zatížení při vyboulení"), LISTED)
        rf = out.calc("RF", "x_cr/j_u" if safe else "q_g/(j_u*q)", "", N_("rezerva do vyboulení stojiny i s výztuhami"))
        failed = [judged("general", WHOLE, ULTIMATE, rf, project.required, out)]
        if moment and not safe:
            return [first, *failed, *early]
        return [first, *failed, *_plain(part, moment, project, x, now, around)]
    if buckled and trouble:
        return [first, unjudged("post", POST, ULTIMATE, trouble, BEYOND), *early]    # co nevyhoví už před vyboulením, platí
    if not trouble and not soft:
        out = [lightened.collapse(part, q, project)] if flanged else [web(now, project)]
        out += around
        out += [forced(now, project), column(now, project), rivets(now, project, True, flat), chord(now, moment, project, True)]
        last = end(now, project)
        out += [last] if last else []
        failed = {c.key: c for c in out if c.state == BAD}   # co nevyhoví ještě před vyboulením, platí i bez zbytku zadání
        # pod vyboulením platí rezerva za jeho hranicí, jen když je posouzené všechno, co po něm rozhoduje
        if buckled or flanged or all(c.state in (OK, BAD) for c in out):
            return [first, *out]
    else:
        failed = {}
    plain = _plain(part, moment, project, x, now, around)
    return [first, *(failed.pop(c.key, c) for c in plain), *failed.values()]
