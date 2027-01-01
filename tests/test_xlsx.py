"""Sešit pro Excel: vzorce se vyhodnotí malým počtářem a musí dát totéž co program."""
import math
import re
import zipfile
from dataclasses import replace
from xml.etree import ElementTree

import pytest

from stabilizer.calc.solve import solve_part
from stabilizer.gui.main_window import EXAMPLE_DIR
from stabilizer.i18n import say
from stabilizer.io import xlsx
from stabilizer.io.stabfile import load
from stabilizer.model.material import find
from stabilizer.model.project import Case, Project

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
CALLS = {"SQRT": math.sqrt, "MIN": min, "MAX": max, "ABS": abs, "EXP": math.exp, "TANH": math.tanh, "LOG10": math.log10,
         "PI": lambda: math.pi}


def pages(path):
    """List → {buňka: (vzorec, hodnota)}; text jen u řetězců."""
    with zipfile.ZipFile(path) as z:
        shared = ["".join(t.text or "" for t in s.iter(f"{{{NS['m']}}}t")) for s in
                  ElementTree.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
        names = [s.get("name") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS)]
        out = {}
        for i, name in enumerate(names, 1):
            cells = {}
            for c in ElementTree.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")).iter(f"{{{NS['m']}}}c"):
                f, v = c.find("m:f", NS), c.find("m:v", NS)
                if v is not None:
                    value = shared[int(v.text)] if c.get("t") == "s" else v.text if c.get("t") == "str" else float(v.text)
                    cells[c.get("r")] = f.text if f is not None else None, value
            out[name] = cells
        return out


def recalculated(cells, changed=None):
    """Spočítá vzorce ve sloupci hodnot odshora; každý smí odkazovat jen na buňky nad sebou."""
    values = {}
    for ref in sorted((r for r in cells if re.fullmatch(r"C\d+", r)), key=lambda r: int(r[1:])):
        formula, value = cells[ref]
        if formula:
            code = re.sub(r"\$C\$(\d+)", lambda m: f"v['C{m[1]}']", formula).replace("^", "**")
            value = eval(code, {"__builtins__": {}, "v": values, **CALLS})
        values[ref] = (changed or {}).get(ref, value)
    return values


def saved(path, project):
    results = [solve_part(project, p) for p in project.parts]
    xlsx.write(project, results, "a.stab", path)
    return pages(path), results


@pytest.mark.parametrize("name", [p.name for p in sorted(EXAMPLE_DIR.glob("*.stab"))])
def test_formulas_give_the_numbers_of_the_program(tmp_path, name):
    found, _ = saved(tmp_path / "a.xlsx", load(EXAMPLE_DIR / name))
    count = 0
    for cells in list(found.values())[1:]:
        values = recalculated(cells)
        for ref, (formula, _value) in cells.items():
            if ref in values and int(ref[1:]) > xlsx.TOP + 1:
                assert values[ref] == pytest.approx(cells[f"H{ref[1:]}"][1], rel=1e-12), (ref, formula)
                count += bool(formula)
    assert count > 40


def test_changed_input_reaches_the_reserve(tmp_path, plate):
    """Dvojnásobný tok dá v sešitu poloviční RF a buňka se stavem hlídá sloupec zadání."""
    found, results = saved(tmp_path / "a.xlsx", plate)
    cells = next(c for n, c in found.items() if n.startswith("1.1"))
    rows = {cells[f"A{r}"][1]: r for r in range(9, 60) if f"A{r}" in cells}
    load_cell, rf = f"C{rows['zadané zatížení: Smyk']}", f"C{rows['rezerva do počátku boulení']}"
    assert recalculated(cells)[rf] == pytest.approx(results[0].cases[0].checks[0].rf)
    assert recalculated(cells, {load_cell: 40.0})[rf] == pytest.approx(results[0].cases[0].checks[0].rf / 2)
    guard, text = cells["A6"]
    last = max(int(r[1:]) for r in cells if r[0] == "H")
    assert f"C9:C{last}<>H9:H{last}" in guard.replace("$", "") and text == xlsx.SAME


def test_origin_is_told_apart(tmp_path, plate):
    cells = next(c for n, c in saved(tmp_path / "a.xlsx", plate)[0].items() if n.startswith("1.1"))
    for r in range(9, 60):
        if f"E{r}" in cells:
            assert (cells[f"E{r}"][1] == "vzorec") == bool(cells[f"C{r}"][0])
    assert {cells[f"E{r}"][1] for r in range(9, 60) if f"E{r}" in cells} == {"zadáno", "vzorec", "z programu"}


def test_texts_of_the_user_never_become_formulas(tmp_path, plate):
    part = replace(plate.parts[0], name="=1+1", cases=(Case("=HYPERLINK(\"x\")", (0.0, 0.0, 0.0, 20.0)),))
    front = next(iter(saved(tmp_path / "a.xlsx", replace(plate, title="=2+2", parts=(part,)))[0].values()))
    assert front["A1"] == (None, "=2+2") and front["A7"] == (None, "=1+1") and front["B7"][0] is None


def test_sheet_names_are_allowed():
    name = xlsx.sheet_name("12.10", "a/b: c*[d]? 'velmi dlouhý název kontroly")
    assert len(name) <= 31 and not re.search(r"[\[\]:*?/\\']", name) and name.startswith("12.10 ")


def test_failed_write_keeps_the_old_workbook(tmp_path, plate, monkeypatch):
    path = tmp_path / "a.xlsx"
    path.write_text("old")

    def fail(*args):
        args[-1].write_text("half")
        raise OSError("full")
    monkeypatch.setattr(xlsx, "_write", fail)
    with pytest.raises(OSError):
        xlsx.write(plate, [], "a", path)
    assert path.read_text() == "old" and len(list(tmp_path.glob("a*"))) == 1


def test_summary_lists_warnings_and_reasons(tmp_path, plate):
    part = replace(plate.parts[0], t=0.8, material=find("7075-T6", 2), cases=(Case("T", (-50, 0, 0, 0)),))
    found, results = saved(tmp_path / "a.xlsx", Project((part,)))
    texts = [value for _, value in next(iter(found.values())).values()]
    assert results[0].notes and all(f"{part.name}: {say(n)}" in texts for n in results[0].notes)
