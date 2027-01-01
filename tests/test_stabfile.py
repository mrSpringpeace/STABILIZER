"""Soubor projektu: co se uloží, to se otevře, a poškozený soubor se odmítne."""
import json
from dataclasses import replace

import pytest

from stabilizer.gui.main_window import EXAMPLE_DIR
from stabilizer.io.stabfile import FileError, from_data, load, save, to_text
from stabilizer.model.new import new_part
from stabilizer.model.project import KINDS, Case, Project


def test_round_trip_of_every_kind(tmp_path):
    parts = tuple(new_part(k, k, "a") for k in KINDS)
    project = Project(parts, "Křídlo", False, 1.4, 1.1)
    path = tmp_path / "a.stab"
    save(path, project)
    assert load(path) == project and not list(tmp_path.glob("*.tmp"))


def test_examples_are_what_the_tool_builds(tmp_path):
    from tools.build_examples import EXAMPLES
    assert sorted(p.name for p in EXAMPLE_DIR.glob("*.stab")) == sorted(EXAMPLES)
    for name, build in EXAMPLES.items():
        assert load(EXAMPLE_DIR / name) == build()


@pytest.mark.parametrize("change", [
    lambda d: d.pop("parts"), lambda d: d.pop("ultimate"), lambda d: d["parts"][0].pop("a"), lambda d: d["parts"][0].update(kind="x"),
    lambda d: d["parts"][0].update(a="1"), lambda d: d["parts"][0].update(edges="SSS"), lambda d: d["parts"][0].update(edges="SSSX"),
    lambda d: d["parts"][0].update(onset="x"), lambda d: d["parts"][0]["cases"][0].update(loads=[1, 2]),
    lambda d: d["parts"][0]["material"].pop("n"), lambda d: d["parts"][0].update(flow=1), lambda d: d.update(safety=float("nan")),
    lambda d: d.update(format="x"), lambda d: d.update(version=99), lambda d: d.update(version="1")])
def test_damaged_files_are_refused(plate, tmp_path, change):
    data = json.loads(to_text(plate))
    change(data)
    path = tmp_path / "a.stab"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FileError):
        load(path)


@pytest.mark.parametrize("content", [b"", b"\xff\xfe\x00", b"[1]", b"{}", b"[" * 100000])
def test_foreign_files_are_refused(tmp_path, content):
    path = tmp_path / "a.stab"
    path.write_bytes(content)
    with pytest.raises(FileError):
        load(path)


def test_save_refuses_what_it_could_not_open(plate, tmp_path):
    path = tmp_path / "a.stab"
    save(path, plate)
    part = replace(plate.parts[0], cases=(Case("x", (1e13, 0, 0, 0)),))
    with pytest.raises(FileError):
        save(path, replace(plate, parts=(part,)))
    assert load(path) == plate


def test_files_from_older_versions_open():
    """Verze 1 neznala zakřivení ani nýty; díl z ní je rovná deska."""
    data = json.loads(to_text(Project((new_part("plate", "A", "S"),))))
    data["version"] = 1
    data["parts"][0]["cases"][0]["loads"].pop()                      # přetlak přibyl ve verzi 10
    for name in ("radius", "rivets", "pitch"):
        del data["parts"][0][name]
    part = from_data(data).parts[0]
    assert (part.radius, part.rivets, part.pitch) == (0.0, "", 0.0)
    data["version"] = 2
    with pytest.raises(FileError):
        from_data(data)


def test_panels_from_version_2_had_only_compression():
    data = json.loads(to_text(Project((new_part("panel", "A", "S"),))))
    data["version"], part = 2, data["parts"][0]
    del part["cm"], part["cs"]
    part["cases"][0]["loads"] = [50.0]
    found = from_data(data).parts[0]
    assert found.cases[0].loads == (50.0, 0.0, 0.0) and (found.cm, found.cs) == (2.0, 3.5)


def test_girder_from_version_four_opens_with_open_questions():
    """Verze 0.7 neznala moment, materiál pásnic ani konec stojiny. Nic z toho se nesmí tiše vydávat za posouzené."""
    data = json.loads(to_text(Project((new_part("girder", "A", "S"),))))
    data["version"] = 4
    part = data["parts"][0]
    for name in ("chord", "crush", "modulus", "end", "bay", "bay_t", "bay_h", "post", "post_out", "post_in", "post_w", "post_crush"):
        del part[name]
    part["cases"][0]["loads"] = part["cases"][0]["loads"][:1]
    opened = from_data(data).parts[0]
    assert opened.cases[0].loads == (50.0, 0.0) and opened.chord == opened.material
    assert (opened.end, opened.crush) == ("", 0.0)


def test_plate_from_version_five_has_no_edge_stiffeners():
    data = json.loads(to_text(Project((new_part("plate", "A", "S"),))))
    data["version"] = 5
    data["parts"][0]["cases"][0]["loads"].pop()
    for name in ("jx", "ix", "jy", "iy", "shared"):
        del data["parts"][0][name]
    part = from_data(data).parts[0]
    assert (part.jx, part.ix, part.jy, part.iy, part.shared) == (0.0, 0.0, 0.0, 0.0, True)
