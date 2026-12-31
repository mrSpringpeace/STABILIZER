"""Knihovna proti hodnotám MIL-HDBK-5J, kontrolovaným podle obrazu tabulek."""
import json
from pathlib import Path

import pytest

from stabilizer.model.material import find, library, material_from
from tools.build_data import build

from .conftest import KSI


@pytest.mark.parametrize(("name", "t", "ftu", "fty", "fcy", "fsu", "core", "n"), [
    ("2024-T3", 0.8, 63, 42, 39, 39, 39, 15), ("2024-T3 Alclad", 1.0, 59, 39, 36, 37, 39, 13),
    ("2024-T3 Alclad", 2.0, 61, 40, 37, 38, 39, 13),
    ("2024-T42", 1.0, 62, 38, 41, 37, 41, 20), ("6061-T6", 1.0, 42, 35, 35, 27, 35, 19), ("7075-T6", 1.6, 78, 68, 69, 47, 69, 20),
    ("7075-T6 Alclad", 1.6, 74, 64, 65, 44, 69, 13), ("7075-T6 Alclad", 0.8, 71, 60, 61, 42, 68, 13),
    ("5052-H32", 1.0, 31, 22, 22, 19, 22, 20),
    ("6061-T6511", 3.0, 37, 33, 34, 26, 34, 38), ("2024-T3511", 3.0, 54, 37, 34, 29, 34, 15), ("4130 N", 1.0, 95, 75, 75, 57, 75, 20)])
def test_values(name, t, ftu, fty, fcy, fsu, core, n):
    m = find(name, t)
    assert [round(v / KSI) for v in (m.ftu, m.fty, m.fcy, m.fsu, m.core)] == [ftu, fty, fcy, fsu, core] and m.n == n


def test_data_file_is_built_from_the_transcript():
    path = Path(__file__).parents[1] / "stabilizer" / "data" / "materials.json"
    assert json.loads(path.read_text(encoding="utf-8")) == build()


def test_library_is_sound():
    for m in library():
        assert m.source and m.fcy <= m.core and m.fsu < m.ftu and (m.n_source or m.n == 20) and bool(m.clad) == ("Alclad" in m.name)
    assert len({(m.name, m.form, m.low) for m in library()}) == len(library())


@pytest.mark.parametrize("change", [{"e": 0}, {"nu": 0.5}, {"form": "x"}, {"n": "10"}, {"fty": 1e5}, {"clad": "9999"}])
def test_damaged_material_is_refused(change):
    good = build()[0]
    material_from(good)
    with pytest.raises(ValueError):
        material_from({**good, **change})
