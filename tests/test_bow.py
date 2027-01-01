"""Prut s počátečním prohnutím proti výpočtu po vláknech, který s programem nesdílí žádný vzorec."""
import json
import math
import zipfile
from dataclasses import replace

import numpy as np
import pytest
from scipy.optimize import brentq

from stabilizer.calc.result import BAD, OK
from stabilizer.calc.solve import solve_part
from stabilizer.io import stabfile, xlsx
from stabilizer.model.project import Case, Project
from tests.test_plate import metal
from tests.test_profile import profile

STOUT = {"I": {"h": 43.0, "b1": 30.0, "tw": 3.0}, "U": {"h": 50.0, "b1": 27.0, "tw": 3.0}}


def solved(part, **rules):
    return {c.key: c for c in solve_part(Project((part,), **rules), part).cases[0].checks}


def fibres(part, way):
    """Vlákna podle vzdálenosti od osy, kolem které se prut ohýbá."""
    s, at, area = part.section, [], []
    for a, b, t in s.walls:
        p, q = s.points[a], s.points[b]
        for k in range(20):
            at.append(float((p + (q - p) * (k + 0.5) / 20)[way]))
            area.append(math.dist(p, q) * t / 20)
    return np.array(at), np.array(area)


def collapse(y, area, m, length, bow):
    """Největší síla, při které je sinusově prohnutý prut ve středu v rovnováze; Rambergova-Osgoodova křivka."""
    table = np.linspace(0, 2.5 * m.fcy, 8001)
    strain = table / m.e + 0.002 * (table / m.fcy) ** m.n

    def stress(e):
        return np.sign(e) * np.interp(np.abs(e), strain, table)
    best = 0.0
    for turn in np.geomspace(1e-5, 0.03, 40) / np.ptp(y):
        deep = bow + turn * length ** 2 / math.pi ** 2

        def miss(mid, turn=turn, deep=deep):
            f = stress(mid + turn * y) * area
            return float((f * y).sum() - f.sum() * deep)
        grid = np.linspace(-turn * np.ptp(y), 0.02, 40)
        values = [miss(g) for g in grid]
        for a, b, p, q in zip(grid, grid[1:], values, values[1:], strict=False):
            if p * q < 0:
                best = max(best, float((stress(brentq(miss, a, b) + turn * y) * area).sum()))
    return best


@pytest.mark.parametrize("shape", ["I", "U"])                  # u T rozhoduje zkrut, ten vlákna nevidí
@pytest.mark.parametrize(("slim", "ratio", "n"), [(0.5, 250, 10), (1.0, 1000, 15), (1.4, 1000, 10), (1.4, 500, 18), (2.2, 250, 10),
                                                (1.5, 1000, 5)])
def test_bowed_member_against_fibres(shape, slim, ratio, n):
    m = replace(metal(10.5, 39), n=n)
    part = profile((1000.0, 0.0, 0.0), shape=shape, m=m, ct=4.0, **STOUT[shape])
    s, way = part.section, 0 if part.section.iz < part.section.iy else 1
    length = slim * math.pi * math.sqrt(m.e / m.fcy * min(s.iy, s.iz) / s.area)
    part = replace(part, length=length, bow=length / ratio)
    y, area = fibres(part, way)
    force = min(collapse(sign * y, area, m, length, part.bow) for sign in (1, -1))
    found = solved(part)
    assert 0.66 < found["bow"].rf * 1000 / force < 1.10
    assert found["bow"].rf < found["column"].rf


@pytest.mark.parametrize("load", [(5000.0, 0.0, 0.0), (5000.0, 20.0, 0.0), (5000.0, 0.0, -10.0)])
def test_bow_starts_from_the_straight_member(load):
    part = profile(load, h=50.0, b1=25.0, tw=1.6, length=800.0)
    straight = solved(part)["column"].rf
    results = [solved(replace(part, bow=bow))["bow"].rf for bow in (1e-6, 0.4, 0.8, 1.6, 4.0, 16.0)]
    assert results[0] == pytest.approx(straight, rel=0.002) and results == sorted(results, reverse=True)
    rf = results[3]
    again = solved(replace(part, bow=1.6, cases=(Case("1", tuple(v * rf for v in load)),)))["bow"].rf
    assert again == pytest.approx(1.0, rel=1e-6)


def test_bow_needs_a_force_and_has_limits():
    part = profile((0.0, 20.0, 0.0), length=800.0, bow=1.0)
    assert not {"bow", "bent"} & set(solved(part))
    assert replace(part, bow=16.1).problems() and replace(part, bow=-0.1).problems() and not replace(part, bow=16.0).problems()


def test_warning_when_a_common_deviation_turns_the_verdict():
    part = profile((10000.0, 0.0, 0.0), h=50.0, b1=25.0, tw=1.6, length=800.0)
    tight = solved(part)["column"]
    assert tight.state == OK and "1/1000" in tight.warnings[0][0]
    assert solved(replace(part, bow=0.8))["bow"].state == BAD
    assert solved(replace(part, cases=(Case("1", (5000.0, 0.0, 0.0)),)))["column"].warnings == ()
    held = replace(part, cy=3.0, cz=3.0, ct=3.0, cases=(Case("1", (14000.0, 0.0, 0.0)),))
    column = solved(held)["column"]
    assert column.state == OK and any("vetknutí" in w[0] for w in column.warnings)
    free = solved(replace(held, cy=1.0, cz=1.0, ct=1.0))["column"].rf
    assert any("bez vetknutí" in s.text[0] and s.text[1]["a"] == math.floor(free * 100) / 100 for s in column.sheet.steps
               if isinstance(s.text, tuple))


def test_warning_reaches_the_workbook(tmp_path):
    part = profile((10000.0, 0.0, 0.0), h=50.0, b1=25.0, tw=1.6, length=800.0)
    project = Project((part, replace(part, name="q", bow=0.8)))
    xlsx.write(project, [solve_part(project, p) for p in project.parts], "p.stab", tmp_path / "p.xlsx")
    with zipfile.ZipFile(tmp_path / "p.xlsx") as book:
        texts = book.read("xl/sharedStrings.xml").decode()
    assert "1/1000" in texts and ("Vzpěr prohnutého prutu" in texts or "bowed member" in texts)


def test_bow_takes_the_worst_direction():
    """Trubka 50 × 50 × 3: v rohu působí úhlopříčné prohnutí √2krát víc než kolmé na stěnu."""
    part = profile((39000.0, 0.0, 0.0), shape="O", h=50.0, b1=50.0, tw=3.0, length=1200.0, bow=24.0)
    v, s = solved(part)["bow"].sheet.values, part.section
    force = solved(part)["bow"].rf * 39000
    corner = force / s.area + math.sqrt(2) * force * 24 / (1 - force / v["N_c"]) * 23.5 / s.iy
    assert corner == pytest.approx(part.material.fcy, rel=0.02) and force < 0.91 * 39000


def test_tension_on_the_convex_side():
    part = profile((5400.0, 0.0, -324.0), h=50.0, b1=25.0, tw=3.0, length=600.0, ct=4.0)
    s, m = part.section, part.material
    euler = math.pi ** 2 * m.e * s.iz / 600 ** 2

    def stretched(x, bow):
        grown = 1 / math.cos(math.pi / 2 * math.sqrt(x * 5400 / euler))
        far = max(-float((s.stress(0, 0, -324000.0) * x * grown).min()), 0)
        return far + 5400 * x * bow / (1 - 5400 * x / solved(part)["column"].sheet.values["N_c"]) * abs(s.points[:, 0]).max() / s.iz
    straight, bent = solved(part)["column"].rf, solved(replace(part, bow=9.0))["bow"].rf
    assert stretched(straight, 0) - 5400 * straight / s.area == pytest.approx(m.ftu, rel=0.01)
    assert bent < 0.92 * straight and stretched(bent, 9.0) < 1.05 * m.ftu
    pulled = replace(part, cases=(Case("1", (-95000.0, 0.0, 0.0)),), bow=6.0)
    found = solved(pulled)
    assert "bow" not in found and found["bent"].state == BAD and found["bent"].rf < 0.7 < 1 < found["strength"].rf
    assert solved(replace(pulled, bow=1e-6))["bent"].rf == pytest.approx(found["strength"].rf, rel=1e-3)


def test_bow_counts_in_wall_buckling():
    part = profile((1000.0, 0.0, 0.0), shape="O", h=50.0, b1=50.0, tw=0.4, length=1600.0)
    rf = [solved(replace(part, bow=bow))["onset"].rf for bow in (0.0, 1.6, 8.0, 32.0)]
    assert rf == sorted(rf, reverse=True) and rf[-1] < 0.62


def test_growing_deflection_counts_in_wall_buckling():
    """Štíhlá tenká trubka s tlakem a ohybem: Rayleighův odhad na prostředních 300 mm dá nejvýš 0,961."""
    part = profile((370.0, 15.0, 0.0), shape="O", h=50.0, b1=50.0, tw=0.4, length=6000.0)
    short = solved(replace(part, length=300.0))["onset"]
    assert solved(part)["onset"].rf < 0.961 and short.rf == pytest.approx(short.sheet.values["x_cr"], rel=0.01)


def test_bowed_tension_checks_the_inner_side():
    part = profile((-38500.0, 0.0, 85.0), h=80.0, b1=15.0, tw=3.0, length=200.0, bow=4.0)
    found = solved(part)["bent"]
    assert found.rf < 0.764 and found.rf == pytest.approx(found.sheet.values["x_c"])
    thin = profile((-6008.0, 0.0, 0.0), h=160.0, b1=10.0, tw=1.0, length=1500.0, cy=4.0, cz=4.0, ct=4.0, bow=29.9578187)
    assert solved(thin, safety=3.0)["bent"].rf == pytest.approx(0.9915, abs=1e-4)        # tlak mez jen těsně přeleze a zase klesne


@pytest.mark.parametrize("load", [(-1e-305, 10.0, 1.0), (-1e-305, 0.0, 0.0), (-0.1, 0.0, 0.0), (1e-9, 0.0, 0.0), (1e-9, 10.0, 0.0)])
def test_negligible_force(load):
    part = profile(load, h=50.0, b1=25.0, tw=3.0, length=600.0, bow=2.0)
    assert all(c.rf > 10 for c in solved(part).values())


def test_very_sharp_material_curve():
    part = profile((1000.0, 0.0, 0.0), h=50.0, b1=25.0, tw=3.0, length=100.0, m=replace(metal(10.5, 40), n=80))
    assert solved(part)["column"].rf > 50


def test_warning_needs_a_passing_member_and_names_the_case():
    part = profile((16000.0, 0.0, 0.0), h=50.0, b1=25.0, tw=1.6, length=800.0, cy=3.0, cz=3.0, ct=3.0)
    assert len(solved(part)["column"].warnings) == 2
    assert solved(replace(part, bow=4.0, cases=(Case("1", (10000.0, 0.0, 0.0)),)))["column"].warnings == ()
    thin = replace(part, tw=1.0, length=700.0, cy=4.0, cz=4.0, ct=4.0, cases=(Case("1", (8540.0, 0.0, 0.0)),))
    assert solved(thin)["onset"].state == BAD and solved(thin)["column"].warnings == ()
    twist = replace(part, cases=(Case("let", (0.0, 390.0, 0.0)),))
    assert len(solved(twist)["column"].warnings) == 1
    assert any(text.startswith("let: ") for text in solve_part(Project((twist,)), twist).told())


def test_older_file_is_a_straight_member():
    data = json.loads(stabfile.to_text(Project((profile(length=800.0),))))
    data["version"] = 8
    del data["parts"][0]["bow"]
    assert stabfile.from_data(data).parts[0].bow == 0.0
