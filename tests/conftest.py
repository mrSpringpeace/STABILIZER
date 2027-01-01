import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from stabilizer.i18n import set_language
from stabilizer.model.material import Material

KSI, INCH = 6.894757293168, 25.4


def metal(e, fcy, n=10.0, clad="", nu=0.33, ftu=62.0, fty=None, fsu=37.0):
    """Materiál z knihy: modul v Msi, pevnosti v ksi."""
    return Material("book", "sheet", clad, 0.0, 0.0, e * 1000 * KSI, nu, ftu * KSI, (fty or fcy) * KSI, fcy * KSI, fsu * KSI, fcy * KSI, n)


@pytest.fixture(autouse=True)
def czech(tmp_path, monkeypatch):
    """Testy porovnávají zdrojové texty, program sám začíná anglicky. Nastavení je vždy prázdné."""
    monkeypatch.setenv("STABILIZER_CONFIG", str(tmp_path / "config"))
    set_language("cs")
    yield
    set_language("cs")


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def plate():
    from stabilizer.model.material import find
    from stabilizer.model.project import Case, Plate, Project
    return Project((Plate(name="Pole", material=find("2024-T3", 1.0), a=180.0, b=120.0, t=1.0, onset="ultimate",
                          cases=(Case("Stav 1", (0.0, 0.0, 0.0, 20.0, 0.0)),)),))


@pytest.fixture
def window(app, plate):
    from stabilizer.gui.main_window import MainWindow
    from stabilizer.gui.session import Session
    from stabilizer.gui.settings import Settings
    Settings().set("language", "cs")
    w = MainWindow(Session(plate))
    w.show()
    yield w
    w.session.history.mark_saved()
    w.close()
    w.deleteLater()
    app.processEvents()
