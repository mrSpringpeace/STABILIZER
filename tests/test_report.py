import zipfile
from dataclasses import replace

import pytest

from stabilizer.calc.solve import solve_part
from stabilizer.gui import report
from stabilizer.model.new import new_part
from stabilizer.model.project import Case, Project


@pytest.fixture
def blocks(app, plate):
    part = replace(plate.parts[0], name="Pole <1>", cases=(Case("A & <B>", (0.0, 0.0, 0.0, 30.0)), Case("C", (5.0, 0.0, 0.0, 30.0))))
    project = replace(plate, title="Křídlo <1>", parts=(part, replace(part, name="Druhé", onset="")))
    return report.build(project, [solve_part(project, p) for p in project.parts], "a.stab")


@pytest.mark.parametrize(("suffix", "head"), [(".pdf", b"%PDF"), (".html", b"<!DOCTYPE"), (".docx", b"PK")])
def test_formats(blocks, tmp_path, suffix, head):
    path = tmp_path / f"protokol{suffix}"
    path.write_bytes(b"old")
    report.write(blocks, path)
    assert path.read_bytes().startswith(head) and path.stat().st_size > 20000
    assert [p.name for p in tmp_path.iterdir() if p.suffix == suffix] == [path.name]


def test_content(blocks, tmp_path):
    html = report.to_html(blocks, lambda _i: "x")
    assert "Křídlo &lt;1&gt;" in html and "A &amp; &lt;B&gt;" in html and "<B>" not in html
    assert "<i>F</i><sub>E</sub>" in html and "MMPDS" in html and "neposouzeno" in html and "Zvolte, do jakého zatížení" in html
    report.write(blocks, tmp_path / "a.docx")
    with zipfile.ZipFile(tmp_path / "a.docx") as z:
        text = z.read("word/document.xml").decode("utf-8")
        assert "Křídlo &lt;1&gt;" in text and 'w:val="subscript"' in text and "sub&gt;" not in text
        assert len([n for n in z.namelist() if n.startswith("word/media")]) >= 1


def test_failed_write_keeps_the_old_report(blocks, tmp_path, monkeypatch):
    path = tmp_path / "a.html"
    path.write_text("old")

    def fail(_blocks, draft):
        draft.write_text("half")
        raise OSError("full")
    monkeypatch.setitem(report.WRITERS, ".html", fail)
    with pytest.raises(OSError):
        report.write(blocks, path)
    assert path.read_text() == "old" and len(list(tmp_path.glob("a*"))) == 1


def test_picture_belongs_to_the_governing_check(app):
    """Štíhlý profil U: rozhoduje vzpěr, obrázek nesmí ukázat boulení stěn."""
    part = replace(new_part("profile", "P", "S"), length=800.0, onset="ultimate", cases=(Case("S", (10000.0, 0.0, 0.0)),))
    project = Project((part,))
    html = report.to_html(report.build(project, [solve_part(project, part)], "a.stab"), lambda _i: "x")
    assert "Na obrázku: Vzpěr, S, RF 1.05." in html
    assert "Prut není prohnutý" in html and "Každá tloušťka je jeden plech" in html
