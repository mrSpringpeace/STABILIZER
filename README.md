<h1>
  <img src="stabilizer/data/icon.png" alt="" width="44" valign="middle">
  STABILIZER
</h1>

**Desktop application for the stability of thin-walled metal parts.** Enter a part, its supports and load cases;
STABILIZER finds when it starts to buckle, whether it carries the ultimate load, and shows the whole calculation.

Python · PySide6 · NumPy · SciPy · python-docx.

Current release: **1.2.0** · **[⬇ Download STABILIZER for Windows (.exe)](https://github.com/mrSpringpeace/STABILIZER/releases/latest)**

**In development.** Functions, results and the project file format may still change between versions. Please try it on parts
whose answer you know and tell us what does not fit: a part you could not enter, a result you do not trust, an unclear text.

[![Discord](https://img.shields.io/badge/Discord-join%20the%20chat-5865F2?logo=discord&logoColor=white)](https://discord.gg/qHYEwrkfWm)

> ⚠️ This repository is **read-only**. [Issues](https://github.com/mrSpringpeace/STABILIZER/issues) are welcome, but external pull
> requests are not accepted at this time.
>
> 💬 Questions, feedback or ideas? Join the [Discord server](https://discord.gg/qHYEwrkfWm), shared with
> [BEAMER](https://github.com/mrSpringpeace/BEAMER), [SECTIONER](https://github.com/mrSpringpeace/SECTIONER) and
> [LUGGER](https://github.com/mrSpringpeace/LUGGER).

![STABILIZER – a web panel in shear and bending: the input, the buckled shape and the results](assets/window.png)

> ### ⚠️ Disclaimer
>
> STABILIZER is an **engineering aid**, not a certified design tool. It is provided **as is**, without any warranty (see
> [LICENSE](LICENSE)). Results may contain errors. **Always verify any result with an independent method** before using
> it in design, analysis or certification.

---

## Features

- **Flat plates** — compression, shear, in-plane bending, biaxial load and any combination of them; every edge hinged,
  clamped, free or held by a stiffener with its torsional stiffness. The buckling coefficient is computed directly and checked by textbook formulas.
- **Curved plates** — skin panels with a radius in compression and shear, with the reduction for real imperfect shape;
  buckling of the sheet between rivets. Internal pressure on a curved plate delays buckling within the range of tests.
- **Profiles** — U, Z, L, T, I, hat, tube or your own section in compression and bending: buckling of the whole section
  by finite strips including distortion, crippling, and column buckling by bending and twist together, also of a bowed member.
- **Webs with holes** — shear in webs with flanged, beaded or plain round holes, oblong and rectangular cutouts: buckling
  by the finite element method, collapse from NACA tests, net sections and the load for the rivets.
- **Webs with stiffeners** — beam webs that keep carrying shear after buckling by diagonal tension: web strength, forced
  crippling and column strength of the stiffeners, rivets, flanges with beam bending, and the end bay or end stiffener;
  also with a flanged or ring-reinforced hole in every bay.
- **Stiffened panels** — skin with stringers in compression, shear and air pressure: skin and stringer buckling, column
  strength with effective skin, bending between ribs, inter-rivet buckling, wrinkling, the pull on the rivets, and diagonal
  tension once the skin buckles in shear, for flat skins and for curved fuselage skins with frames.
- **Calculation sheet** — every step with the formula, the substitution, the result and the source. The number is
  evaluated from the very formula that is printed next to it.
- **Two limit states** — the onset of buckling and the ultimate failure are kept apart. You choose the load up to which
  a part must not buckle and write why; the program never picks it silently.
- **Four states of a result** — passes, fails, outside the method, not assessed. A part turns green only when it passes all the
  checks the program has for it; the report lists what the calculation assumes.
- **Plasticity and cladding** — with the sensitivity to the exponent of the stress-strain curve.
- **Materials** — aluminium alloys and steel from MIL-HDBK-5J with the table they come from, plus your own.
- **Load cases** — limit or ultimate, as flow or stress, pasted from Excel.
- **Report** — PDF, Word or HTML with the drawing, all checks and the calculation sheets.
- **Export to Excel** — the calculation sheets with live formulas. Values that Excel cannot compute, such as an eigenvalue,
  are marked, and the sheet warns when the input no longer matches the program.
- **English and Czech** user interface, light, grey and dark theme.

## Running from source

Python 3.12 or newer on Windows:

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
STABILIZER.bat
```

[BUILD_EXECUTABLE.md](BUILD_EXECUTABLE.md) describes how to build the `.exe`.

## Documentation

The manual is inside the program under `F1`, in [English](stabilizer/data/manual/en/manual.md) and in
[Czech](stabilizer/data/manual/cs/manual.md). *File → Examples* opens finished projects.

## Verification

The rows are of three kinds and do not prove the same thing. Exact solutions and worked examples show that the methods are
programmed correctly. Rows marked *test* compare the result with measured failures or with points read from charts of tests, and
say how good the methods themselves are. The least favourable of them are panels with tall stringers close together, 1.42 of the
measured load, flat panels with lower stringers, 1.13, and short panels, 1.15 of the formula from tests. Few or no tests stand
behind combined compression, shear and air pressure on a panel, beam bays with large bending and diagonal tension, and the
load transfer at stringer ends.

| Case | Source | Source value | STABILIZER |
|---|---|---:|---:|
| Plate in compression, a/b = √2, coefficient *k* | exact solution | 4.500 | 4.500 |
| Square plate in shear, hinged, *k* | Timoshenko, Gere | 9.34 | 9.32 |
| Square plate in shear, clamped, *k* | Timoshenko, Gere | 14.71 | 14.64 |
| Long plate in compression, edges elastically restrained, ε = 1 / 5 / 20 | NACA TN 3781, Fig. 15 | 4.36 / 5.13 / 6.04 | 4.34 / 5.12 / 6.06 |
| Plate between stiffeners stiff in torsion, 12 cases | exact solution | – | within 0.1 % |
| Plate 8 × 6 × 0.04 in, one edge free / shear / bending | Niu, p. 462–463 | 400 / 3 111 / 9 600 psi | 391 / 3 070 / 9 800 psi |
| Wing skin panel, compression and with shear, margin of safety | Bruhn, p. C5.11 | 1.32 / 0.69 | 1.31 / 0.71 |
| Clad plate 9 × 3 × 0.125 in, compression | Niu, p. 463 | 35.0 ksi | 35.4 ksi |
| The same plate, shear | Niu, p. 464 | 22.7 ksi | 22.6 ksi |
| Compression with shear, RF | Niu, p. 471 | 1.15 | 1.14 |
| Curved plate R = 50 in, compression / shear | Niu, p. 468 | 35.5 / 23.0 ksi | 35.4 / 22.6 ksi |
| Curved plate R = 20 in, compression | Bruhn, p. C9.7, design curve of NACA TN 1928 | 7.85 ksi | 4.18 ksi, stays below the lowest tests |
| Curved plate R = 20 in, internal pressure 5 psi: Rp / increase of the critical stress in compression and shear | Bruhn, p. C9.8 | 2.06 / 1.75 / 1.75 | 2.08 / 1.66 / 1.51 with hinged edges, 1.53 / 1.38 clamped; limited by shell theory and NASA SP-8007 |
| Curved plates with internal pressure, interaction equation against tests, 58 points in compression / 70 in shear | tests, NACA TN 3783, Figs. 43, 50 | read from chart | test to equation 1.04 / 1.00 on average, 0.84 at worst; the program stops at five times the external buckling pressure |
| Curved plates in shear, 9 chart points | NACA TN 3783, Fig. 49 | chart | within 6 % |
| Curved plates in compression, 8 lowest test points | NACA TN 3783, Fig. 38 | read from chart | lower, 40–100 % of the test |
| Rivet pitch, universal / countersunk head, 32 ksi | Niu, p. 615 | 1.68 / 0.84 in | 1.72 / 0.86 in |
| Effective skin width, b/t = 160 / 60 | Niu, p. 612 | 2.58 / 2.20 in | 2.58 / 2.20 in |
| Panel with J stringers, column strength | Niu, p. 636 | 10 738 lb/in | 10 515 lb/in |
| The same panel, second procedure of the book | Niu, p. 637 | 13 011 lb/in | 13 148 lb/in, shown for comparison |
| The same panel, pull on one rivet | Niu, p. 638 | 433 lb | 418 lb |
| The same panel with lateral load 50 lb/in | Niu, p. 640 | 9 434 lb/in | 9 274 lb/in |
| Wide orthotropic plate in shear, *k*, 8 stiffness ratios | Timoshenko, Gere | 13.17 to 8.125 | within 0.4 % |
| Short panels with Z stringers, 174 shapes | formula from tests, NACA TN 3785 | ±10 % scatter | 0.68 to 1.15 of the formula, then limited by it |
| Solved panel with Z stringers, average stress at failure | NACA TN 2435, p. 6 | 30.0 ksi | 26.3 ksi |
| The same panel, skin buckling | NACA TN 2435, p. 7 | 14.5 ksi | 13.5 ksi |
| Flat panels with Z stringers lower than 0.85 of their spacing, 30 chart points | tests, NACA TN 2435, Figs. 13, 16, 17 | read from chart | 0.61 to 1.13 of the test, 0.96 on average |
| The same with taller stringers, narrow specimens, 23 chart points | tests, NACA TN 2435, Figs. 13, 16, 17 | read from chart | 0.61 to 1.42 of the test, the program warns |
| Beam I-40-4Da, stiffener stress / column allowable | NACA TN 2661, example 1 | 16.9 / 16.5 ksi | 17.2 / 16.4 ksi |
| The same beam at its failing load, RF | test, column failure of the stiffener | 1 | 0.89, the same failure |
| Beam V-12-10S at its failing load, RF | NACA TN 2661, example 2, web ruptured | 1 | 0.89 stiffener crippling, 0.91 web |
| Web with single angles, stiffener stress / crippling allowable | Niu, p. 498 | 12.3 / 15.0 ksi | 11.7 / 14.0 ksi |
| The same beam, flange with bending, RF | Niu, p. 504 | 1.03 | 1.04 |
| The same beam, end bay 3 in wide, buckling stress / highest shear flow | Niu, p. 525 | 32.5 ksi / 3 910 lb/in | 34.4 ksi / 3 745 lb/in |
| Web with flanged holes between stiffeners, RF | Niu, p. 545 | 1.02 | 1.02 |
| The same beam, rivets in the flange / at the stiffener end | Niu, p. 545 | 2 160 lb/in / 1 134 lb | 2 160 lb/in / 1 134 lb |
| Ring around a hole, sum of thicknesses / force on rivets | Niu, p. 548 | 0.31 in / 19 070 lb | 0.32 in / 19 070 lb |
| Buckling of a plate with a ring around the hole, 2 tests, to a plate without a hole | NASA CR-132548 | 1.69 / 0.93 | 0.83 / 0.71 |
| Panel stringer in diagonal tension, peak to average stress | Niu, p. 518 | 1.22 | 1.22 |
| Beam web in diagonal tension: k / average / maximum stiffener stress / peak web shear | Bruhn, p. C11.20 to C11.21 | 0.69 / 16.9 / 19.8 / 19.6 ksi | 0.67 / 18.1 / 21.5 / 19.3 ksi |
| Fuselage bay in bending and shear: k / stress added to the stringer / to the frame | Bruhn, p. C11.39 | 0.75 / 6.09 / 7.61 ksi | 0.72 / 6.08 / 6.74 ksi |
| Cylinder in torsion, stringer stress at failure | NACA TN 2661, example 1 | 20.6 ksi, measured 20.2 | 20.7 ksi |
| The same cylinder with compression, stringer stress from the axial load | NACA TN 2661, example 2 | 10.55 ksi | 10.54 ksi |
| Skin buckling of 7 stiffened cylinders in torsion | NACA TN 2662, Table 8 | calculated by NACA | within 10 % before the reduction of the curvature gain |
| Five cylinders with Z stringers, torsion and compression | test, NACA TN 2662 | failing load | predicted 49 to 68 % of the failing load |
| Three cylinders that failed in the skin, skin strength alone | test, NACA TN 2662 | failing load | predicted 75 to 88 % of the failing load |
| Extruded zed, crippling | Niu, p. 445 | 66.4 ksi | 66.3 ksi |
| Johnson-Euler column, L'/ρ = 42, n = 20 | Niu, p. 450 | 33.0 ksi | 32.8 ksi |
| Crippling of an angle, a channel, a square tube and a lipped hat, 2024-T3 | Bruhn, p. C7.7 to C7.9 | 21.6 / 29.4 / 25.6 / 32.8 ksi | 21.4 / 28.5 / 23.8 / 30.1 ksi |
| Crippling of the angle and the channel, 7075-T6, and of a zed | Bruhn, p. C7.7, C7.25 | 28.0 / 38.2 / 30.6 ksi | 29.1 / 38.7 / 32.3 ksi |
| Bowed members I, U, Z and L, slenderness 0.5 to 2.2, bow 1/1000 to 1/300 of the length, n 10 to 20 | independent fibre calculation | – | 0.48 to 1.09 of it, short members lowest; up to 1.17 for n = 5 |
| I-beam, lateral buckling under a force at midspan | Niu, p. 414 | 29.8 ksi | 22.7 ksi, the program assumes a constant moment |
| Formed sections, crippling, 14 tests | NACA TN 3784 | measured | 7 % lower on average, at most 12 % |
| Channel in bending, 16 points | Niu, Fig. 10.7.13 | tests | 7 to 30 % lower |
| Square plate with a hole, d/b = 0.2 / 0.4 / 0.6, buckling | NASA CR-132548 | 3940 / 3014 / 2482 lb | 3737 / 2890 / 2448 lb |
| Web with flanged holes | Niu, p. 538 | 377 lb/in | 387 lb/in |
| Webs with flanged holes, 18 tests | NACA WR L-323 | measured | lower in every test within the range of the method |
| Webs with beaded holes, 12 tests | NACA WR L-402 | measured | 7 to 22 % lower |

The plate values depend on the exponent n of the stress-strain curve, which the book does not state; the table uses n = 17.

## Tests

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -n auto
```

## License

Apache License 2.0, see [LICENSE](LICENSE). The libraries in the executable keep their own licenses, listed in
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
