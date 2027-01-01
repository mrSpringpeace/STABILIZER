# Changelog

## 0.12.0

An independent review before 1.0 found cases where a part came out better than it should. All are fixed and covered by tests.
**Recalculate parts from older versions, especially those listed here.**

- Pasting load cases: a column of numbers under an unknown heading is refused instead of being read as case names
- Plates: a third load component no longer switches off the interaction equation under plasticity; the gain from curvature no
  longer hides an edge stiffener that twists under its own compression
- Stiffened panels: suction on the skin loads the rivets even without compression; skin and stringers with different elastic
  moduli share tension by stiffness; above R/t = 1500 the whole panel gets no gain from curvature either; under combined
  compression and shear the effective skin width follows NACA TN 2661, Eq. 59 and 60
- Webs with stiffeners: rivets at the stiffener end are checked with flanged holes even outside the range of diagonal tension;
  the end bay uses the cladding reduction for its own thickness
- Diagonal tension: only 2024-T3 and 7075-T6 with their stress-relieved tempers; for a stiffener of another alloy the lower test
  constant applies. When the rivets cannot hold the waves of the sheet, RF ends at buckling
- Missing rivet strengths no longer hide a failure that can already be seen from the other input
- A disconnected or empty section of your own is reported instead of freezing the program, and a very small shear with high
  compression no longer stops the calculation

## 0.11.1

- Webs with stiffeners: when the web does not buckle up to ultimate load, RF above 1 left out the checks that govern after
  buckling and could come out too high. RF now includes them, or ends at the buckling load when the input for them is
  incomplete
- Stiffened panels in shear: when the skin does not buckle up to ultimate load, RF no longer stops at skin buckling if the
  input for diagonal tension is complete, so it can come out higher
- Drawing: long notes wrap in a narrow window and the label of a curved skin no longer covers the stringer

## 0.11.0

- Webs with stiffeners: a round hole in every bay, with a 45° flange or a riveted ring. Buckling with the hole by finite
  elements, collapse, net sections, least stiffener stiffness, the ring with its rivets

## 0.10.0

- Stiffened panels with a curved skin and frames: buckling of curved skin, diagonal tension after buckling, bending of the
  stringers by the skin, riveted or floating frames, and general instability of the stiffened cylinder in shear
- Stiffened panels with a flat skin: the angle of diagonal tension now includes the compression of the stringers from Nx as
  the NACA method does, which raises RF under combined compression and shear by a few percent

## 0.9.0

- Export to Excel: the calculation sheets with live formulas; values that Excel cannot compute are marked, and the sheet says
  when the input differs from the program
- Plates: an edge can be held by a stiffener that resists rotation by its torsional stiffness, reduced by its own compression

## 0.8.0

- Webs with stiffeners: the flanges are assessed for beam bending together with diagonal tension, the load now includes the
  bending moment
- Webs with stiffeners: the end of the web is assessed, either a single end stiffener or an end bay that does not buckle
- Webs from 0.7.0 open as not fully assessed until the flange data are given and the web end is chosen

## 0.7.0

- Webs with stiffeners after buckling by diagonal tension: web strength, forced crippling and column strength of the
  stiffeners, rivets, and the extra load on the flanges
- Stiffened panels whose skin buckles in shear below the ultimate load are now assessed; they need the area of the rib flange

## 0.6.0

- Stiffened panels with air pressure on the skin: bending between ribs magnified by the axial load, rivet pull from suction
- Stiffened panels with shear: combined buckling of the skin, buckling of the whole panel between ribs, combined strength
  as long as the skin does not buckle

## 0.5.0

- Stiffened panels in compression: skin and stringer buckling, column strength with effective skin, inter-rivet buckling
  and skin wrinkling with the load on the rivets
- Fixed: files with plates saved by 0.3.0 and older did not open in 0.4.0

## 0.4.0

- Curved plates in compression, shear and their combination
- Inter-rivet buckling of riveted plate edges

## 0.3.0

- Webs with holes in shear: round with a 45° flange or a bead, plain round, oblong and rectangular cutouts, in a row or
  one in a panel
- Buckling of a web with holes by the finite element method, collapse of flanged and beaded webs from tests
- Strength of the posts between holes and of the strips above them

## 0.2.0

- Profiles U, Z, L, T, I, hat, rectangular tube and sections entered by walls
- Buckling of the whole section by the finite strip method, including distortion of lipped flanges
- Crippling in compression and bending, column buckling by bending and twist, lateral buckling

## 0.1.0

- Flat rectangular plates in compression, shear, in-plane bending and their combination, any edge supports
- Calculation sheet, drawing with the buckled shape, report in PDF, Word and HTML
- Material library from MIL-HDBK-5J with the exponent n and cladding
