# Building a standalone executable (.exe)

The Windows release is a single `.exe` built with **PyInstaller**.

1. Install the pinned versions: `.venv\Scripts\python -m pip install -r requirements-lock.txt`
2. Build from the project root: `.venv\Scripts\python -m PyInstaller --noconfirm STABILIZER.spec`

The result is `dist\STABILIZER_vX.Y.Z.exe`, with the version taken from `stabilizer/__init__.py`. To get a folder that starts
faster, set `STABILIZER_FOLDER=1` before the same command.

## Check the result

Tests run from source, so they do not see files missing from the package. The executable checks itself:

```
dist\STABILIZER_vX.Y.Z.exe --check report.txt
```

It opens the examples, compares a reference value, goes through the window, the manual, the materials, the reports and
the project files, and writes `ok` or `FAILED` for each. The exit code is 0 when everything works.

## Other generated files

- `python tools/build_data.py` writes the material library, `python tools/build_examples.py` the examples
- `python tools/build_pictures.py` draws the icon and the pictures of the manual
- `python tools/update_licenses.py` rewrites `THIRD_PARTY_LICENSES.txt` after a change in `requirements-lock.txt`

## Publish

Attach `LICENSE` and `THIRD_PARTY_LICENSES.txt` to the release next to the `.exe`. Qt and PySide6 are under the LGPL, which
requires their license to go with the program; the same files are also inside the executable.
