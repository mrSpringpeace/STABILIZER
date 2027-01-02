# Changelog

## 1.2.1

Check again every curved plate with pressure from 1.2.0, and plates with compression in one direction and tension in the other.

- Curved plates with internal pressure: the pressure is converted to the load at which the check is made, like the other loads. 1.2.0 used
  the entered value everywhere, so RF was wrong, too high or too low, whenever the plate must not buckle up to another load than the one
  entered, including a percentage of limit load. Between rivets it could be too high when limit loads were entered
- Curved plates and plates with R/t above 1500: where compression across the plate first cancels the hoop tension, the program could miss the first
  buckling load and report a much higher one, also between rivets
- Strength of plates with compression in one direction and tension in the other, entered or from pressure, now combines the stresses at ultimate
  load also without shear. Earlier versions could give a higher RF
- Five columns without a header are refused for a plate unless the first column clearly holds case names. 1.2.0 took a row of five loads
  as a case name and four loads, so the compression was lost
- A first column with a misspelled load symbol, or with values such as `300 N/mm (limit)` under an unknown heading, is refused instead of
  being read as case names
- A rejected number in the load table stays marked when the radius is entered or deleted. While any value is rejected, the overall result says
  that it belongs to the previous input, and results cannot be copied
- A required RF above 1 no longer gives the message that a part buckles below ultimate load when it buckles above it

## 1.2.0

- Curved plates: internal pressure can be entered for each load case. It raises the buckling stress in compression and in shear by the
  interaction equations of NACA TN 3783, not beyond the range of its tests, the solution of Donnell's equation with hoop tension and, in
  compression, the lower bound of NASA SP-8007 for cylinders. The pressure is constant; RF multiplies only the other loads
- The strength check of a curved plate adds the hoop tension from the pressure and takes the less favourable of the states with and without it.
  Assess the lowest and the highest pressure as separate cases, either can govern
- Curved plates and plates with R/t above 1500 under pressure or with tension: tension that buckling does not count as help now lowers the
  plastic stress, and load across or shear also lowers buckling between rivets of any plate. Before, the result could be too high where
  the sheet buckles near yield. Nothing changes in the elastic range
- Pressure on panels with a curved skin is still not assessed
- Project files of this version cannot be opened in 1.1.0; older files open as before

## 1.1.0

- Profiles: the bow of a member can be entered. New checks compute the column strength of the bowed member, or its tension when the force
  pulls; section buckling counts the bending from the bow. Without a bow these checks do not change
- The column sheet shows RF with a bow of 1/1000 and 1/500 of the length and, with c above 1, RF without fixity. The program warns when a
  bow of 1/1000 or missing fixity would turn a passing result into a failing one
- Section buckling of a profile under compression and bending counts the growth of the deflection, so its RF can be lower than in 1.0.0
- Column buckling of a profile under compression and bending checks also tension on the convex side with the growth of the deflection
- The column strength of a profile does not exceed the value from the tangent modulus. For the built-in materials this lowers it by 4 %
  at most, for soft materials with n of 5 to 10 by up to a quarter
- Project files of this version cannot be opened in 1.0.0; older files open as before

## 1.0.0

First public release. An independent review of the whole program came before it. **Recalculate webs with stiffeners that carry a beam moment.**

- The onset of buckling of a web with stiffeners includes the beam bending that the web shares with the flanges. Before, only shear was
  counted and a web under a large moment could pass although bending alone buckles it. Where bending buckles the web and the stiffeners are
  too flexible to stop the waves, the ultimate strength is not assessed
- Where the rivets of the stiffeners cannot hold a buckled web, their RF ends where shear and bending together buckle it, also without shear.
  The conditions for flanged and ring-reinforced holes that do not depend on the load apply without shear as well
- The required pull strength of stiffener rivets at flanged holes is checked also where diagonal tension cannot be used
- The report lists what the calculation assumes for each kind of part; in the window it is the tooltip of the result. The manual has a new
  chapter on the limits of the calculation
- The result says that the computed checks pass, and an incomplete assessment says so first
- The picture in the report belongs to the governing check when that one has a picture, and the text under it says which check it is
- A plate under combined load notes when the interaction equation of the handbook is stricter than the direct solution
- A material that is not from the library gets a note where strengths from tests are selected by the name of the alloy
- More solved examples of Bruhn among the tests; the About window and the README ask for feedback

## 0.12.16

- Strength of plates and panel skins at ultimate load: shear is combined with the normal stresses by an ellipse. Before, tension and shear of
  a plate were compared with their strengths one by one. It matters only where yield is close to the strength, e.g. 7075-T6; no example changes
- Manual: a force away from the centroid of a profile has to be entered as a moment too; local yielding at the edge of a plain hole is not reported

## 0.12.15

Comparison with more solved examples and tests. **Recalculate panels with Z, U, L or J stringers, flat and curved.**

- Stringer tripping about the rivet row counts the resistance of the skin, which has to bend between the stringers; half of the bay stiffness
  is taken. Before, the rotation was free and long panels came out at as little as one sixth of the strength measured in NACA TN 2435.
  RF in compression mostly rises; RF in bending by pressure can also fall a little, because less skin acts with the stringer at a higher stress
- Single-row stringers taller than 0.85 of their spacing get a warning: a narrow panel with free side edges can twist as a whole, which the
  program does not assess
- Verification: 53 points and a solved example from NACA TN 2435, crippling examples of Bruhn, lateral buckling of an I-beam from Niu

## 0.12.14

The calculations are the same as in 0.12.13.

- For your own stringer section the program writes what it found in it: the height and thickness of the web, the width of the foot, the
  distance of the rivets and whether it counts as a shape from tests of short panels. The text is in the yellow field under the results, in
  the reports and in Excel; compare it with the drawing

## 0.12.13

An independent check of the 0.12.12 fixes. **Recalculate panels with your own stringer section.** Stringers from the menu are not affected.

- Skin wrinkling: the rivet distance is measured from the web at the foot even when the web has a joggle low above it; before, RF could
  come out too high
- Skin wrinkling: a joggle may fall slightly; the web ended there and RF came out too high
- The foot reaches to where the straight part of a lip meets it, also for stringers without an upper flange and for inclined lips
- Panel column: a Z or U with a slightly rising flange and a hat with a sloped crown keep the limit from tests of short panels; a flange
  with an inclined lip no longer gets it

## 0.12.12

An independent check of the 0.12.11 fixes. **Recalculate panels with your own stringer section.** Stringers from the menu are not affected.

- Skin wrinkling: a web that continues above a joggle by only a short piece is measured whole; RF came out too high (for inclined webs
  new in 0.12.11)
- Panel column: a hat with sides flatter than 45° and a Z whose web joggles out and back keep the limit from tests of short panels; the
  shape now follows from the same web as skin wrinkling
- The foot reaches to a rounded lip; an empty rivet distance put the rivets too close to the web
- Manual: draw the corners of your own section sharp, and what still counts as a joggle

## 0.12.11

An independent check of the 0.12.10 fixes. **Recalculate panels with your own stringer section.** Stringers from the menu are not affected.

- Skin wrinkling: the web no longer depends on how a straight wall is divided into pieces, on the position of the section or on rounding at
  the limits of the rules; slopes near 1 : 2, a joggle as long as the web above it, a transition of two pieces and a rounded foot of a
  shallow hat could give too high RF
- Panel column: a Z stringer whose web has a joggle flatter than 45° keeps the limit from tests of short panels; without it RF came out
  too high
- A bend of exactly 15° does not support a wall, whatever the position of the section

## 0.12.10

An independent check of the 0.12.9 fixes. **Recalculate panels with your own stringer section or with long lips, and webs with flanged
holes whose stiffeners have an upright thinner than the foot.**

- Skin wrinkling: a web is every wall that climbs from the foot, so a wide joggle and a sloped transition of two thicknesses are measured
  whole; before, RF came out too high
- Skin wrinkling: a shallow hat with lips was measured over the crown up to the opposite lip (new in 0.12.9), and a lip almost as high as
  the web still replaced it
- Webs with flanged holes: the slenderness of the upright takes its own thickness, not the thickness of the foot, and the message names
  the right flange
- Panels in compression and shear: without the rivet strength the shear check stays open also when only skin wrinkling needs it

## 0.12.9

An independent check of the 0.12.8 fixes. **Recalculate panels with your own stringer section or with long lips, and webs with flanged
holes whose Z or U stiffeners are close to the slenderness limit.**

- Skin wrinkling: a stringer web with a joggle, or joined to the foot by a sloped wall, is measured whole; before, only the part below
  the joggle counted and RF came out too high
- Skin wrinkling: an inclined web of two thicknesses and a lip longer than half the web gave too high RF (both new in 0.12.8)
- A foot between two webs with rounded corners: an empty rivet distance means the middle between the webs
- Webs with flanged holes: the slenderness limit of Z and U stiffeners takes the outside height; half the thickness of the top flange was
  missing
- The required rivet strength says that with shear it may have to be higher

## 0.12.8

An independent check of the 0.12.7 fixes. **Recalculate panels with your own stringer section.**

- Skin wrinkling: a foot that is thinner beyond the rivets raised RF (new in 0.12.7). Only the foot between the web and the rivets
  counts now; when its thickness changes there, the worst one governs
- Own stringer section with a rounded corner entered as short walls: a piece of the corner, or a lip at the end of the foot, was taken
  for the web, and RF in skin wrinkling came out too high. The rivet distance is measured from the centre line of the web
- A foot between two webs: the result depended on the direction in which the walls were entered. The nearer web holds the rivets, in
  the middle the worse of both
- The required rivet strength in tension is the least one for the given load and the worst row of rivets. Before, it was the force
  at wrinkling of one of the rows, which could be too low or needlessly high
- Sensitivity to the exponent n is calculated by repeating the whole check, also for plates under combined loading, where the sheet
  could promise a higher RF. It says when the check is not assessed with the changed exponent
- A damaged file without parts or load cases is refused and the open project stays

## 0.12.7

The rest of the sixth round of the review. **Recalculate webs with holes, panels with pressure on your own stringer section, and curved
panels with floating frames.**

- Webs with holes: yield is checked in the section where the elastic stress is highest. Before, it was checked in the section that
  governs the ultimate strength, so RF of the strength check could be a few percent too high
- Panels with pressure: when the stringer has two different feet, the worse of both rivet rows governs bending. Before, only the row
  that governs in compression was checked
- A stringer foot made of several walls, for example with a change of thickness, is one foot: an empty rivet distance means the middle
  of the whole foot, and the thickness is the smallest one. The same applies to stiffeners of webs
- Curved panels with floating frames: the stress in the stringer is even along its length (NACA TN 2661, sec. 10.8); RF in shear was
  too low
- Ring around a hole thicker than the stock of the web: the strength of the matching stock is used, the lower of the two. When the
  library has none, the ring is not assessed
- Sheets of all parts show what a change of an estimated exponent n does to RF, not only the buckling sheet of a plate

## 0.12.6

The sixth round of the review. **Recalculate webs with holes, panels with pressure and panels with your own stringer section.**

- Webs with holes: the yield check at limit load allowed a fully plastic section; now the net section must not yield. RF of the strength
  check is lower by up to a third
- Panels: a stringer whose web changes thickness was taken as having a shorter web in skin wrinkling, so a thinner web raised RF
- Panels with pressure: the pull on the rivets in skin wrinkling is checked also in bending and together with suction. Without the
  tensile strength of a rivet the bending check is not assessed; before, a panel with pressure alone passed
- Webs with flanged holes and weak stiffener rivets: entering the strength of the stiffener end joint turned a failing check into one
  outside the method
- Columns of Z and other skew sections with different end restraints of the two axes: RF could be lower than with the looser restraint
  on both axes, or with a cantilever higher than with the stiffer one
- Report and Excel show the calculation sheet of the case that fails, not of one that is not assessed
- A crash on a panel in tension with a trace of shear and no area of the rib flange
- Excel summary lists the same warnings and reasons as the report, for example a thickness outside the stock

## 0.12.5

The fifth round of the review found 10 more cases. **Recalculate parts from older versions.**

- Clad sections: the cladding no longer stiffens columns, stringers and uprights in column buckling, nor draws load into a stringer
  from the skin; RF of these checks is up to 10 % lower
- Columns with different end restraints in the two directions: distortion is searched up to the half-wave of the loosest direction;
  the reserve could be up to about a third too high. The restraint of one axis no longer helps the other
- Panels with pressure and no axial load: when the wrinkling limit of the skin is out of range of the tests, the bending check says so
  instead of passing without it
- Webs with flanged holes: too small an area of the stiffener is reported also when the web does not buckle
- Sections by walls: an angle with a step in the thickness of a flange lost its buckling check; the result no longer depends on the
  order in which walls are entered. Every section needs one corner of at least 15°; enter a rounded corner as a sharp one
- Pasting loads: negative numbers written as `(100)` or with the sign `−`, and numbers with a unit (`0.8 bar`, `100 N / mm`), are
  refused instead of being taken for the name of the load case
- Panels with pressure and shear: when the bending check is out of range, the shear check no longer passes on its own
- A crash on an angle in tension with bending that leaves only a trace of compression
- Curved plates: curvature never gives less than the flat plate. Plates in bending were several times too conservative, and adding
  a small compression across them raised RF. Tension along the plate is no longer counted as help next to compression across it

## 0.12.4

- Webs with flanged holes: the smallest stiffness of the stiffener is checked also when the web does not buckle and the rest of the
  method does not apply, for example with countersunk rivets; such a part could pass before
- Webs with stiffeners: clad sheet between the rivets of a stiffener buckles at the stress in its core, RF of this check is up to
  10 % lower; the weaker of the web and the foot decides, not the thinner
- A section whose walls turn by less than 15° at every corner is refused; 0.12.3 crashed on it

## 0.12.3

A fourth round of the review found 10 more cases. **Recalculate parts from older versions.**

- Pasting loads: a number in a format the program does not read (`1,000.00`) is refused instead of being taken for the name of the
  load case, which dropped the load
- Plates: beyond a plastic reduction of 5 % the interaction equations hold also with a third load component
- Panels: buckling of a clad stringer follows the yield strength of its core at the stress in the core; bending by pressure in the
  skin is found at the load where the skin fails, and a hinge over the rib no longer hides the axial tension there
- Webs with holes: the buckling load comes from two meshes, the error for long rectangular holes fell from 4 % to below 1 %
- Sections by walls: a step in thickness no longer supports a flange; unequal feet of a stiffener count with the thinner one,
  so the mirrored section gives the same result
- Webs with stiffeners: rivets, flanges and the end bay that fail before the web buckles stay visible when the method of diagonal
  tension cannot be used
- A crash at a negligible shear together with pressure on the skin

## 0.12.2

A third round of the review found 15 more cases, mostly rare combinations of input. All are fixed and covered by tests, and a new
test checks that leaving out an input never improves the verdict. **Recalculate parts from older versions.**

- Stiffened panels: if the whole panel buckles in compression and shear before the skin does, no diagonal tension is assumed;
  shear narrows the skin that carries compression; bending by pressure on the skin counts in the strength with shear; wrinkling
  is checked at every rivet row; the limit from tests of short panels holds for the same shape entered by walls; a missing
  rib area or rivet strength no longer hides a weak skin
- Webs with stiffeners: flanges, rivets and the end bay are checked also when the web buckles together with the stiffeners; missing
  strengths of the rivets or the flange do not hide failures that can already be seen
- Plates: a third load component keeps the interaction limit of every pair; above R/t = 1500 a curved plate is exactly a flat one
- Webs with holes: a finer mesh in narrow bays, where the buckling load was up to 7 % too high
- A skin or web thinner than its stock material is announced, as it already was for the stiffener
- Two crashes: tension with pressure and a hinge over the rib, and a profile with negligible compression

## 0.12.1

A second round of the review found 15 more cases. All are fixed and covered by tests. **Recalculate parts from older versions.**

- Plates: transverse compression with shear follows the same interaction equation as axial compression with shear; where the
  combined solution and the equation disagree, the stricter one governs instead of leaving the plate unassessed; inter-rivet
  buckling of clad sheet counts the cladding reduction in the stress as well; curved plates keep the sense of shear
- Webs with holes: plasticity uses the narrower of the two sections through the hole
- Webs with stiffeners: the end bay is checked also when the web does not buckle; missing rivet strengths do not hide rivets too
  weak in tension
- Stiffened panels: the rivet row is held exactly where it was entered; a panel without compression can be printed and exported
- Profiles L and T: plasticity may change which wall buckles first
- A required RF below 1 no longer hides buckling below the ultimate load
- Materials: a sheet thickness between two ranges belongs to the range it rounds to in thousandths of an inch, so 1 mm of 7075-T6
  has the values of the thinner range
- Pasting: a column with an Excel error or an empty last column is refused when it is not clear what the case name is
- Changing between flow and stress waits until the thickness is valid; saving confirms an open cell of the wall table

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
