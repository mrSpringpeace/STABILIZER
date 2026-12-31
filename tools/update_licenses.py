"""Rewrites THIRD_PARTY_LICENSES.txt for the versions installed in this environment.

License texts of the Python packages are taken from their installed files. Texts that no package carries
(LGPL and GPL for Qt, components inside Qt, Python, OpenSSL) are kept from the present file.
"""
import re
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).parent.parent
FILE = ROOT / "THIRD_PARTY_LICENSES.txt"
RULE = "=" * 78
KEPT = ("GNU LESSER GENERAL PUBLIC LICENSE 3", "GNU GENERAL PUBLIC LICENSE 3", "COMPONENTS INSIDE QT",
        "PYTHON 3.12", "OPENSSL 3")
PACKAGES = ("numpy", "scipy", "python-docx", "XlsxWriter", "lxml", "typing_extensions", "pyinstaller")
HEAD = """THIRD-PARTY LICENSES OF STABILIZER

STABILIZER itself is licensed under the Apache License 2.0 (see LICENSE). The
Windows executable also contains the libraries listed here. Each of them stays
under its own license; the full texts follow the list.

Component | License | Source
--- | --- | ---
Qt {qt} (Core, Gui, Widgets) | LGPL-3.0 | https://download.qt.io/official_releases/qt/{qt_minor}/{qt}/single/
PySide6 and Shiboken6 {qt} | LGPL-3.0 | https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{qt}-src/
Python 3.12 (with OpenSSL, libffi, bzip2 and others) | PSF-2.0 and others | https://www.python.org
NumPy {numpy} (with OpenBLAS and the GCC runtime) | BSD-3-Clause and others | https://numpy.org
SciPy {scipy} (with OpenBLAS and the GCC runtime) | BSD-3-Clause and others | https://scipy.org
python-docx {docx} | MIT | https://github.com/python-openxml/python-docx
XlsxWriter {xlsx} | BSD-2-Clause | https://github.com/jmcnamara/XlsxWriter
lxml {lxml} (with libxml2, libxslt, zlib and libiconv) | BSD-3-Clause and others | https://lxml.de
typing_extensions {typing} | PSF-2.0 | https://github.com/python/typing_extensions
PyInstaller bootloader {pyinstaller} | GPL-2.0 with the bootloader exception | https://pyinstaller.org
Microsoft Visual C++ runtime | Microsoft Distributable Code terms | https://visualstudio.microsoft.com

LIBRARIES UNDER THE GNU LGPL

STABILIZER uses Qt, PySide6 and Shiboken6. They are taken unchanged from the
PySide6 packages on PyPI, are used as separate shared libraries (DLL files) and
are covered by the GNU Lesser General Public License. Copyright (C) The Qt
Company Ltd. and other contributors. The lxml package contains GNU libiconv,
also under the LGPL (https://www.gnu.org/software/libiconv/).

You may replace these libraries with your own modified versions, and you may
reverse engineer STABILIZER to debug such changes. The complete source code of
STABILIZER and the instructions for building the executable are in its repository
(BUILD_EXECUTABLE.md), so the program can be run from source or built again with
another version of the libraries. The source code of the versions used is at the
addresses above.

The PyInstaller bootloader exception permits distributing the packed program
under any terms.
"""


def sections(text: str) -> dict[str, str]:
    """Title -> body of every part between two rules."""
    found = re.split(rf"\n\n\n{RULE}\n(.+)\n{RULE}\n\n", text)
    return dict(zip(found[1::2], found[2::2], strict=True))


def package_texts(name: str) -> dict[str, str]:
    dist, out = distribution(name), {}
    for file in sorted(dist.files or (), key=str):
        path = str(file).replace("\\", "/")
        inside = path.partition(".dist-info/")[2]
        wanted = re.search(r"licen|copying|notice|ftl|gplv|readme\.ijg|corresponding|exception", inside, re.I)
        if inside and wanted and not path.lower().endswith((".docx", ".rtf", ".py")):
            body = Path(dist.locate_file(file)).read_text(encoding="utf-8", errors="replace")
            out[f"{name.upper()} {dist.version} - {inside.removeprefix('licenses/')}"] = body.strip("\n")
    return out


def main() -> None:
    def version(name: str) -> str:
        return distribution(name).version
    qt = version("PySide6_Essentials")
    head = HEAD.format(qt=qt, qt_minor=qt.rpartition(".")[0], numpy=version("numpy"), scipy=version("scipy"),
                       docx=version("python-docx"), xlsx=version("XlsxWriter"), lxml=version("lxml"),
                       typing=version("typing_extensions"), pyinstaller=version("pyinstaller"))
    texts = {k: v.strip("\n") for k, v in sections(FILE.read_text(encoding="utf-8")).items() if k.startswith(KEPT)}
    if len(texts) != len(KEPT):
        raise SystemExit("The present file lacks one of the kept texts.")
    for name in PACKAGES:
        found = package_texts(name)
        if not found:
            raise SystemExit(f"{name} carries no license text.")
        texts |= found
    parts = [head.rstrip("\n"), *(f"{RULE}\n{title}\n{RULE}\n\n{body}" for title, body in texts.items())]
    FILE.write_text("\n\n\n".join(parts) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(texts)} texts, {FILE.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
