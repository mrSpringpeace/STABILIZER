# STABILIZER – manual

STABILIZER assesses the stability of thin-walled metal parts: when a part starts to buckle and whether it carries the
ultimate load. Dimensions are in millimetres, forces in newtons and stresses in MPa. Compression is positive.

Verify the results by an independent calculation before using them.

## First assessment

![Program window](window.png)

The input is on the left, the drawing and the calculation sheet in the middle, the results on the right.

1. Enter the dimensions of the part, choose the material and the edge supports.
2. Write the load cases into the *Loads* table.
3. Under *When the part may buckle* choose the load up to which it must not buckle and write the reason.
4. The lowest RF, the cases and the checks are on the right. The *Calculation sheet* tab shows the selected check in full.

*File → Examples* opens finished projects.

## Parts

One project can hold several parts. The part list shows the state and the lowest RF of each. The *Copy* button creates
the same part for editing. Whether the loads are ultimate or limit, the factor of safety and the required RF are common
to all parts.

A decimal comma and a decimal point work the same. Enter or leaving the field confirms a change, Esc cancels it.

## Four states of a result

| State | Meaning |
|---|---|
| passes | RF is not below the required value |
| fails | RF is below the required value |
| outside the method | the input is beyond the limits in which the method is valid |
| not assessed | the check concerns the part but the program did not compute it; the reason is below the results |

A part is green only when it passes all the checks that the program has for this kind of part. What the program cannot know
from the input is in the chapter *Limits of the calculation* and in the report under *What the calculation assumes*.

When the assessment is not complete, the RF next to the result is only the lowest one computed. The missing check can be worse.

RF is the number by which the whole load is multiplied to reach the limit state; only the pressure on a curved plate stays
constant in buckling and between rivets. It is always rounded down. For combined
loading it is not the reciprocal of the sum of the ratios.

## When the part may buckle

Buckling of a sheet need not mean failure. The program therefore follows two things separately:

| Limit state | Compared with |
|---|---|
| Onset of buckling | the load you choose |
| Ultimate failure | the ultimate load |

The program never chooses a load by itself. Until you do, the onset of buckling is not assessed. The reason you write is
printed in the report as well.

If a part buckles below ultimate load (or below the required RF times ultimate load, if that is higher), its strength after buckling has to be assessed too.

## Load cases

The table accepts data from Excel by `Ctrl+V`: the case name and the load columns in the same order as in the program.
With a header the columns may come in another order and some may be missing. Pasted cases replace the present ones.
Numbers must not contain a thousands separator; if any row cannot be read, nothing is pasted. For a plate, five
numbers need a header, because they can be a name and four loads or five loads with pressure. A column of numbers under an
unknown heading is refused, so that a misspelled load symbol is not taken for the case name.
Rows with an empty last column are refused too when it is not clear which cell is the name and which a load.

## Plate

A rectangle a × b with thickness t. Each edge can be hinged, clamped, free or held by a stiffener. Choose clamped only if the edge really
resists rotation; a sheet riveted to a thin stiffener is closer to hinged.

| Load | Meaning |
|---|---|
| Nx | compression in x |
| Nb | in-plane bending, value at the edge; positive compresses the top edge |
| Ny | compression in y |
| Nxy | shear |
| p | pressure on the concave side in kPa, only for a curved plate |

The load is entered as a flow in N/mm or as a stress in MPa. Switching converts the numbers.

The program computes the buckling coefficient directly by the Ritz method for the given edges and aspect ratio. Where a
book formula exists, the sheet shows it alongside. If they differ by more than 8 %, the result is not accepted.

For combined loading all components are solved together. In the elastic range this solution governs. Once plasticity
lowers the stress by more than 5 %, the stricter of it and the interaction equation governs. With three or more components
every pair that has an equation is compared.

The drawing shows the buckled shape. The calculation does not give its size.

### Edge with a stiffener

The option *stiffener* lies between hinged and clamped. The stiffener keeps the edge straight and resists its rotation only
by its torsional stiffness. Two values are entered, separately for stiffeners in x and in y:

| Value | Meaning |
|---|---|
| J | torsion constant; it is in the calculation sheet of a *Profile* part with the same section |
| Ip | polar moment of the section about the line of contact with the sheet, Ip = Iy + Iz + A·e², e is the distance of the centroid from that line |

Ip is needed for a stiffener in compression: its own compression weakens it in torsion. If it would twist before the sheet
buckles, it does not hold the edge and the result is outside the method.

With *Another panel continues behind the stiffener* checked, half of the stiffener is counted, because the neighbouring
panel needs the other half. The sheet also shows the coefficients for hinged and clamped edges for comparison.

The calculation assumes that the stiffener rotates with the sheet as a rigid section. Flexibility of the flange and the
rivets softens the edge, warping stiffness stiffens it; neither is counted. The agreement with the exact solution is
verified; the sources contain no test with stated stiffener dimensions.

### Curved plate

The radius R turns the plate into a part of a cylinder: the x direction is straight, the width b is measured along the
arc. Curvature raises the buckling stress, but real sheet is not a perfect cylinder and in compression it buckles
suddenly and much earlier than theory says. The program therefore reduces the benefit of curvature in compression per
NASA SP-8007 and in shear to the average of the tests in NACA TN 3783. In compression the result is below the lowest
test points read from the charts of that report, and so it is also far below the usual design curves: about one half in
the example of Bruhn, p. C9.7.

In-plane bending is taken as uniform compression with the value at the more stressed edge. Tension is
not counted as help. If this gives less than a flat plate, the plate is treated as flat, because curvature does not
weaken it. It is also treated as flat for compression in the y direction and for R/t above 1500. All edges must be supported.

#### Internal pressure

Pressure p on the concave side stretches the plate around the circumference and delays its buckling. The program computes
how many times larger it is than the external pressure that would buckle a whole cylinder of the same radius, thickness
and length a (Rp), and multiplies the critical stress in compression and in shear by √(1 + Rp) per NACA TN 3783. The
tests in that report, 58 in compression and 70 in shear, lie on the equation on average, the worst 16 % below it. Three
limits therefore apply to the benefit:

- Rp is counted up to 5; at higher pressures the shear tests do not reach the equation,
- the coefficient does not rise more than in the solution of Donnell's equation with hoop tension, which governs mainly
  for long panels,
- in compression the effect of shape imperfections is reduced at most per NASA SP-8007. That is a lower bound of tests of
  whole cylinders, used here for a skin bay as a further limit; tests of panels do not confirm it.

The sources do not cover compression and shear together with pressure. The program uses the same equation as without
pressure with the raised critical stresses; in all compared cases it came out below a perfect shell under the same pressure.
There are no tests of it.

Pressure does not support a stiffener in an edge. If its own compression twists it before the sheet with pressure buckles,
that stress is the critical one and the sheet says so.

Pressure also stresses the material. Hoop tension adds to compression in x in the equivalent stress, so above a certain
pressure the strength in buckling and between rivets falls again.

When entering the loads, watch for this:

- **Enter separate cases without pressure, with the lowest and with the highest pressure.** Any of them can govern.
- **Enter the pressure like the other loads, limit with limit and ultimate with ultimate.** The program converts it to the
  load at which the check is made: for buckling the load up to which the plate must not buckle, between rivets the ultimate load.
  The ultimate load also decides whether the strength after buckling has to be assessed. Until you choose the buckling limit,
  the entered pressure applies.
- In buckling the pressure converted like this is constant and RF multiplies only the other loads. In the strength check the hoop tension is
  multiplied too, and the worse of the results with and without it governs.
- The program adds the hoop tension p·R/t itself; do not enter it in Ny.
- The program does not know the longitudinal tension from pressure on the ends of the fuselage. For buckling do not subtract
  it from the compression Nx, or RF will not be the load multiplier. For the strength of skin in tension add it to the tension.
- The edges x = 0 and x = a must be frames that keep the circular shape, and the sheet must continue around the
  circumference so that the hoop tension is carried.

Strength after buckling with pressure is not assessed.

### Rivets in edges

When the bottom and top edges are riveted, enter the head type and the pitch. The program checks that the sheet in
compression does not buckle between two rivets. A countersunk head holds the sheet much worse than a universal one and
needs half the pitch.

## Profile

A thin-walled member of length L: U, Z, L, T, I, hat, rectangular tube or your own section. Enter the outer dimensions
from the drawing; the calculation works with the centre lines of the walls and neglects the corner radii. Your own
section is a table of walls with the coordinates of their ends on the centre lines; it can be pasted from Excel.
Switching a section from the list to *own* takes over its walls. Draw the corners sharp: a corner radius entered as short
walls makes the flat walls narrower and RF can come out about a tenth higher.

| Load | Meaning |
|---|---|
| N | axial force at the centroid, compression positive |
| My | bending about the horizontal axis y, positive compresses the upper fibres |
| Mz | bending about the vertical axis z, positive compresses the right fibres |

The moments are taken as constant along the whole length, which is on the safe side.

**A force away from the centroid is also a moment.** The program cannot know it; enter the force times its distance from the
centroid as My or Mz. Even millimetres matter: for a 50 × 25 × 1.6 mm channel 600 mm long, moving the force by 3 mm halves the
reserve in column buckling. Transverse shear forces in a profile are not assessed.

| Check | What it guards |
|---|---|
| Section buckling | the first waves on the walls, or distortion, when a flange moves together with its lip; for compression with bending also the growth of the deflection |
| Crippling | the collapse of a short member after its walls have buckled |
| Column buckling | buckling by bending, twist or both together, lateral buckling |
| Column buckling of a bowed member | the same when a bow of the axis is entered |
| Tension of a bowed member | tension on the convex side, where bending adds to the force; only with a bow |
| Section strength | yield and strength of the material |

The finite strip method computes the buckling of the whole section. Hinges at the corners, which hand formulas assume,
would miss distortion in lipped profiles; the sheet shows the weakest wall alone for comparison. L and T sections, whose
walls start from one point, are computed wall by wall.

Crippling is a weighted average of the allowable stresses of the walls per Niu, Fig. 10.7.10. Against 14 tests from
NACA TN 3784 it comes out 7 % lower on average. A lip too narrow to support the flange (Fig. 10.7.5) does not count as
a support. The book has no general method for bending; the program converts the wall width by the stress distribution
and weights by the compressive force. Against the chart of channels tested in bending it is 7 to 30 % lower.

Column buckling solves bending about both axes and twist together. In open profiles twist often governs and the Euler
formula alone is unsafe. Up to half of the crippling stress the elastic solution holds, above it the Johnson parabola.
For a force with a moment the ratios are added and the bending grows with the deflection.

The coefficient c describes the end supports: the effective length is L/√c. A hinge has c = 1.

### Bowed member and sensitivity

A real member is not perfectly straight. *Bow* is the largest deviation of the axis from the line between the ends, measured or allowed by
the drawing; with c below 1 it is the offset of the free end. It adds the check *Column buckling of a bowed member*: the force bends the
member and the deflection grows as the load approaches the strength of the straight member. So the onset of wall buckling does not come out
higher than that strength either. The worst direction of the bow is
taken. Bending from the bow also counts in section buckling and in tension on the convex side. Without a bow the result is exactly the straight member. For a force with a moment the lower of two
procedures governs, so a small bow need not change the result.

The check was compared with an independent fibre calculation using the stress-strain curve of the material. The comparison covers
I, U, Z and L sections and bows of L/1000 to L/300. For n of 10 and more, slender members came out at most 9 % higher, short ones up to
a half lower. For a soft material with n = 5 it was up to 17 % higher. This holds for buckling by bending; the fibre calculation does not see twist. There are no tests of bowed members among the sources.

If you do not enter a bow, the column sheet shows what the column RF would be with a deviation of L/1000 and L/500. With c above 1 it also shows RF
without fixity. If a bow of L/1000 or missing fixity would turn a passing result into a failing one, the program says so below the results and in
the report.

## Web with holes

A web of depth h loaded by the shear flow q. The holes form a row with the pitch b, or there is one in a panel of
length b between two stiffeners. The depth h is measured between rivet lines; for bent flanges between their centroids.

| Hole | Onset of buckling | Strength |
|---|---|---|
| round with a 45° flange | finite elements or NACA tests | Niu, Ch. 13.2, 2024 and 7075-T6 sheet |
| round with a bead | finite elements | NACA tests, 2024 sheet |
| round, oblong, rectangular without a flange | finite elements | only up to the onset of buckling |

The method for flanges and beads is valid only in the range of the tests. Outside it the program says which value does
not comply and leaves the strength unassessed. The flange must have the width per Niu, Fig. 13.2.2; the sheet gives it.

The finite element method computes the buckling of a web with a plain hole. It ignores the flange or bead, so the real
buckling comes later: it was higher in all 18 tests of NACA WR L-323. For a web without a flange that buckles below
ultimate load there is no data and its strength stays unassessed.

The strength of net sections treats the post between the holes and the strip above a hole as short beams in shear and
bending. They must not yield at limit load; at ultimate load the section may be fully plastic. The strip above a hole is
computed without help from the flange of the beam.

The calculation is valid for a web in which the beam flanges carry the bending. Bending that the web shares with the flanges
is not entered here; the web then buckles earlier. Large holes in a beam with high bending
reduce the strength more; such a case needs a test. The sheet also gives the peak stress at the edge of the hole for
a fatigue check; at corners with a small radius the real peak is even higher. The program does not report local yielding in
this peak; the strength check covers the whole net sections.

## Web with stiffeners

A solid beam web between two flanges, divided by upright stiffeners and loaded by the shear flow q and the bending moment
of the beam M. Buckling does not make the web fail: the shear is then carried by slanted tension in the sheet, which compresses the stiffeners and the flanges. The
factor k says what share of the shear is already carried by tension; 0 is pure shear and 1 pure tension. The calculation
follows NACA TN 2661, which is also the basis of Niu, Ch. 12.4.

| Check | What it guards | Basis |
|---|---|---|
| Web buckling | first waves between stiffeners | NACA TN 2661, Sec. 4.2 |
| Web strength | peak shear stress at a rivet row, yield at limit load | NACA TN 2661, Sec. 4 |
| Forced crippling of the stiffener | waves of the sheet bend the stiffener foot | NACA TN 2661, Eq. 36 and 37 |
| Stiffener column strength | buckling of the stiffener between the flanges | NACA TN 2661, Eq. 35 and 38 |
| Rivets | web in the flanges, stiffener end, tension and shear of the stiffener rivets | NACA TN 2661, Sec. 4 |
| Flanges | beam bending, compression from diagonal tension and local bending between stiffeners | Niu, Ch. 12.4 |
| Web end | the end stiffener or end bay pulled by the buckled sheet | Niu, Ch. 12.6 |
| Buckling of the web with its stiffeners | replaces diagonal tension when the stiffeners are too flexible | eigenvalue |

After buckling the stresses do not grow in proportion to the load. RF is therefore the multiple of the load at which the
stress equals the allowable, and the program finds it by repeated calculation. If the web does not buckle up to ultimate load,
the reserve reaches beyond buckling only when everything that governs there is entered and assessed. Otherwise it ends at the
buckling load. Shear of a stiffened panel is treated the same way.

Without rivet strengths the rivet check stays not assessed and the program says how much the rivets must carry. With
stiffeners on both sides the rivets hold the pair together; weak rivets also lower the column strength, but only once you
enter their shear strength.

The tests cover the alloys 2024-T3 and 7075-T6, protruding head rivets, stiffeners closer together than the web depth and
a stiffener foot at least 0.6 of the web thickness. Outside this range the program leaves the strength unassessed and says why.
If the stiffener is of another alloy than the web, the lower of the two test constants is used for forced crippling, because
the tests had no such pair.

The waves of the buckled sheet pull it off the stiffener with a force that does not depend on the load. If the rivets cannot
carry it, the sheet must not buckle and RF ends at the buckling load. If they can, they do not limit RF, which may be above 99.
That is not the reserve of the rivet; the sheet gives it as the ratio of strength to requirement.

Until the web buckles, it bends together with the beam. The onset of buckling therefore includes both shear and bending, with
hinged edges for bending. After buckling the flanges take over the bending. In a deep beam with a thin web and a large moment
bending governs: a 360 × 1 mm web under 4 N/mm and 30 kN·m buckles at 0.11 of the load, without the moment at 1.8.

At ultimate failure the flanges alone carry the beam bending in this calculation. The crippling stress and section modulus of the flange are
entered; a *Profile* part with the same section can calculate the crippling. Until they are given, the flange stays not
assessed and the program says how much it carries. Enter the highest moment at the assessed place; its sign does not matter.
Sideways buckling of the flange and rivet holes are not included.

At the beam end nothing balances the slanted tension of the sheet and it pulls the end stiffener inwards. Under *Web end*
therefore choose:

- *this part is not at the end*, if the web continues past the last panel,
- *a single end stiffener*, which carries the bending and the axial load alone; it is usually much stronger than the others,
- *an end bay that does not buckle*, a narrower or thicker bay that forms a short beam with the end stiffener.

The pull of the sheet raises the shear in the end bay at one of the flanges. Niu checks the thickness at that flange only for
the shear at which the whole bay buckles; the program uses the full raised shear and is therefore stricter. It also includes
the compression in the end stiffener, which the book neglects.

### Holes between stiffeners

Under *Holes between stiffeners* choose a round hole in the middle of every bay. A hole brings buckling forward. The program
calculates it by finite elements without help from the flange and uses the same reduced buckling load for the stiffeners,
rivets and flanges.

| Check | What it guards | Basis |
|---|---|---|
| Strength of the web with holes | collapse of a web with flanged holes | Niu, Ch. 13.3 |
| Strength of net sections | shear and bending of the sheet between and above the holes | Niu, Eq. 13.2.3 and 13.2.4, bending added |
| Stiffener stiffness at holes | least moment of inertia of the stiffener | Niu, Eq. 13.3.3 |
| Ring around the hole | the ring, the net section and the ring rivets | Niu, Ch. 13.4 |

*Round with 45° flange* is valid for 2024 and 7075-T6 sheet, L, Z or U stiffeners on one side and a hole of 0.3 to 0.7 of the
bay depth. The book does not name the tests behind its chart. With large holes and close spacing the chart promises more than
the remaining sheet can carry; the net section check then governs.

*Round with a ring* treats the web as a full one with diagonal tension and the ring by a chart from the book. The ring is on one
side and of the web material, the hole is at most half the web depth and the ring at least 0.35 of the hole diameter wide.
Without the strength of the ring rivets the check stays not assessed and the program says how much they must carry.

Holes with neither flange nor ring, other shapes and a hole in a single bay are not assessed between stiffeners. For holes in
a web that is not meant to buckle use the part *Web with holes*.

### Repeated loads

For repeated loads Niu recommends at most five times the buckling load because of fatigue.

## Stiffened panel

Skin with parallel stringers in compression along the stringers, in shear and with air pressure on the skin. The load Nx
is per unit width of the panel, Nxy is the shear flow in the skin and p the pressure on its outer side; suction is negative. The stringer
stands on the skin with its foot; the foot is always at the bottom, so a T section is turned with its flange to the
skin. In your own section the lowest horizontal walls are the foot.

| Check | What it guards | Basis |
|---|---|---|
| Skin buckling | first waves between rivet rows, edges as hinges | Niu, Ch. 11.3 |
| Stringer buckling | stringer walls and its tripping about the rivet row | finite strip method |
| Panel column strength | collapse of the stringer with the skin that still carries load after buckling | Niu, Ch. 14; NACA TN 3785 |
| Inter-rivet buckling | the sheet between two rivets of one row | Niu, Ch. 14.3 |
| Skin wrinkling | the skin wrinkles together with the stringer foot and pulls on the rivets | NACA TN 3785 |
| Bending by pressure on the skin | compression or tension in the skin and at the stringer end, at midspan and over the rib | Niu, Ch. 14.4 |
| Panel shear | combined compression and shear, also buckling of the whole panel between ribs | Niu, Ch. 11.5; eigenvalue |
| Skin in diagonal tension | strength of the skin after it buckles in shear | NACA TN 2661, Sec. 9; Niu, Ch. 12.5 |
| Rivets in diagonal tension | rivet tension from skin waves | NACA TN 2661, Eq. 42 |
| Rivets under suction | rivet tension from suction on the skin, even without compression | equilibrium |
| General instability of the cylinder | instability of the whole fuselage in shear, curved skin only | NACA TN 2661, Fig. 34 |

After buckling the skin carries load only near the rivet rows. The effective width depends on the stress and the stress on
the effective width; the program solves both together and highlights the effective skin in the drawing.

On p. 633 to 638 Niu calculates the same panel by two procedures and the results differ by 21 %. The program decides by the
lower one, which includes stringer crippling; the sheet shows the other only for comparison. For U, Z and hat stringers
the strength is also limited by a formula from tests of short panels. The program recognises the shape by its walls, so this
holds for a stringer entered as your own section too.

The web of a stringer is every wall that climbs from the foot. A flatter wall between two climbing ones is a joggle of the
same web as long as it is at most a third of their total length; a longer one is taken as the flange where the web ends.

**With your own section always read the yellow field under the results.** The program can only estimate from the coordinates
what is the web and what is the foot, so it writes there the height and thickness of the web, the width of the foot and the
distance of the rivets it found, and whether the stringer counts as a shape from tests of short panels. Compare them with
the drawing. If they do not fit, do not use the checks of skin wrinkling and of the panel column. The reports and the Excel
file contain the same text.

A stringer with a single rivet row can trip about that row. The skin resists it, because it has to bend between the
stringers. The program counts only half of the bending stiffness of the bay, because buckled skin is more flexible, and even
less when the rivet pitch exceeds half of the stringer spacing. The sheet also shows the strength without tripping, so you
can see how much it matters.

Tests of flat panels with Z stringers (NACA TN 2435) cover rivets three diameters apart. As long as the stringer is lower
than 0.85 of the stringer spacing, the calculation gives 0.6 to 1.13 times the measured strength: it is cautious for short
panels, and for long ones, where column buckling governs, it mostly comes out 5 to 10 % higher. Keep a reserve of at least
15 % for long panels. **Tall stringers close together** get a warning. A narrow panel with free side edges can twist as a whole
and in the tests it then carried up to 30 % less than the program calculates. A panel whose side edges are held by a spar or
by more skin does not twist like this.

Skin wrinkling needs the tensile strength of one rivet. Until you enter it, the check stays not assessed and the program
says how much the rivet must carry.

Pressure on the skin bends the stringer with the skin between ribs and the axial load magnifies the bending, so the reserve
does not fall in proportion to the load. RF is the multiplier of all loads at once, including the air pressure. The fixity
for this bending is entered separately: Niu recommends cm = 2 for the moment at midspan and cs = 3.5 over the rib. Positive
pressure compresses the skin at midspan and the free end of the stringer over the rib; suction does the opposite.
The bending stress in the skin also counts in the strength with shear. A hinge over the rib carries no bending, but the whole
axial load acts there.

If the skin buckles below the ultimate load, the shear is carried by diagonal tension, as in a web with stiffeners. The
stringer then carries both the panel compression and the compression from diagonal tension, and their utilisations are added.
Shear also narrows the skin that helps to carry the compression. If the whole panel buckles in compression and shear first,
no diagonal tension develops and RF ends there. The program needs the area of the rib flange; when it matters and is missing,
the check stays not assessed. The rib itself is not
assessed; the sheet *Panel shear* shows the compression in its flange. The method is valid for the alloys 2024-T3 and 7075-T6
and protruding head rivets. For different alloys and weak rivets the same applies as for a web with stiffeners.

### Curved fuselage skin

When you fill in the *Radius of curvature R*, the skin is a part of a cylinder and the stringers run inside along its axis.
The area of the whole frame is entered instead of the rib flange. Compared with a flat skin this changes:

- The skin buckles later. The gain from curvature is reduced as for a curved plate and is not counted above R/t = 1500.
- Diagonal tension grows faster and is flatter, so the stringers take more compression and the frames less.
- The skin pulls the stringers inward and bends them. The bending stress is added and is magnified by the axial load.
- The check *General instability of the cylinder* is added, based on torsion tests, NACA TN 2661, Fig. 34. It needs the
  radius of gyration of the frame with skin of width L. Until you enter it, the program says how large it must be.

A frame riveted to the skin also supports the skin edge. A *floating* frame rests on the stringers only: the skin buckles
earlier and the stringer forces bend the frame. The stringer stress is then even along its length. The frame section is not assessed; the sheet *Panel shear* gives its
compression and bending moment.

Calculate the shear flow from fuselage torsion on the polygon between stringers. Its area is smaller than that of the circle,
by about 4.5 % with twelve stringers.

The tests cover a stringer spacing of at most 0.53 of the radius, that is about twelve stringers around the circumference, and
stringers closer together than the frames. Five NACA cylinders with Z stringers in torsion, in compression and in their
combination failed at 1.5 to 2.1 times the predicted load. The calculation is this cautious because it adds up the lowest
allowables, the stringer bending and its tripping.

Air pressure on a curved skin is not assessed. The effect of internal pressure on the buckling of one skin bay can be computed
as a curved plate. The program does not replace a stability analysis of the whole fuselage in
bending: it assumes that the frames are stiff enough to stay in place.

### What the panel calculation leaves out

Local bending of the skin between stringers by the pressure, eccentricity of the axial load and rivet holes in a section in
tension are not included.

## Limits of the calculation

The program computes the model you enter. Whether the model matches the real part has to be judged by a person. An independent
review of the whole program found these to be the most likely traps:

| Assumption | What happens when it is not true |
|---|---|
| A thickness is one sheet | Two loose 1 mm sheets buckle elastically at a quarter of the load of a 2 mm sheet, or earlier if the thinner sheets lose more by cladding. Riveted ones are in between; do not add thicknesses |
| The thickness is the smallest real one | A flat 0.95 mm plate instead of 1 mm buckles elastically at a flow lower by 14 %, a thin clad sheet even earlier |
| The member is not bowed more than entered | A bow of 1/1000 of the length takes 13 % off the strength of a 50 × 25 × 1.6 channel 800 mm long, 1/500 takes 22 % |
| Stiffeners of panels and webs are not of a soft material | Their column curve has no tangent-modulus limit. For the built-in materials it is at most 4 % high, for entered ones with n below 10 up to a third |
| The ends hold as c says | A channel 800 mm long has a reserve of 1.5, 2.4 and 3.1 with c = 1, 2 and 4. If the restraint is not certain, enter c = 1 |
| A tube is closed | A lengthwise seam that does not carry shear can lower the torsional stiffness a thousand times |
| Skin and stringers share the load | At a stringer end and at a splice the skin carries more. If it carries everything, the buckling RF drops for example from 1.15 to 0.67 |
| The rivets transfer what they should | The shear of rivets between stringer and panel skin is not assessed, nor are the flange rivets of a web with holes; for flanged holes the required flow is in the sheet |
| No other forces enter the beam stiffeners | Add the force from a fitting, hinge or support and check the stiffener separately |
| Diagonal tension is anchored | A splice, a cutout or an interrupted flange next to the bay takes the anchorage away |
| The flange or bead of a hole is as in the sheet | A lower or cracked flange loses a part of the strength measured in tests |
| The alloy is the one it is named after | Some strengths are selected by the name; they do not follow edited values, and the program warns about it |
| The part has no internal stress | Heating by 10 °C against surroundings that prevent expansion adds about 17 MPa of compression in aluminium |

The calculation does not cover fatigue, repeated buckling, damage, temperature or creep. Check joints, stringer ends, fittings
and the surrounding structure separately.

Load combinations are verified mostly by calculation. Few tests stand behind panels under compression, shear and air pressure
at once, beam bays with large bending and diagonal tension, and holes reinforced by a ring.

## Material, plasticity and cladding

The library holds values from MIL-HDBK-5J with the table number. The handbook is cancelled and superseded by MMPDS; use
valid data for certification. The *Edit copy* button creates your own material.

The exponent n describes the shape of the compressive stress-strain curve. It is a typical, not a guaranteed value.
Where the handbook does not give it, the library has n = 20 and a question mark. If the result depends on it, the sheet
shows how RF changes with an exponent 1.5 times smaller and larger.

Stress above the proportional limit is reduced per Niu, Eq. 11.2.7 for compression and 11.2.8 for shear. The modulus of
elasticity is the tension one everywhere; it is about 2 % lower than in compression.

For clad sheet, buckling uses the thickness reduced per Niu, Fig. 11.2.6, and the yield stress of the core alone. The
stiffness of clad columns and stiffeners in column buckling is reduced in the same way, because the cladding yields before
the column buckles. Static strength is computed on the actual thickness with the values of the clad sheet.
The equivalent stress guards yield at limit load; at ultimate load normal stresses and shear are combined by an ellipse.

## Calculation sheet

![Calculation sheet](sheet.png)

Every step has a formula, the substitution, the result and the source. The number in the sheet comes from evaluating the
same formula that is written next to it, so the sheet and the calculation cannot differ. Eigenvalues, roots of equations and
readings from curves have no short formula; the sheet gives only the value and the method, and Excel marks them *from the
program*.

## Report and files

*File → Save report* writes PDF, Word or HTML. It contains the input, the drawing, all checks and the calculation sheets
of the cases in which each check comes out worst.

Projects are saved to a `.stab` file, which is readable JSON text.

## Export to Excel

*File → Save calculation to Excel* writes a workbook with a summary and the calculation sheet of every check for the case
in which it comes out worst.

| Origin of the value | Meaning |
|---|---|
| input | entered value, can be overwritten |
| formula | live formula, Excel recalculates it |
| from program | a value Excel cannot compute: a coefficient from an eigenvalue, a root of an equation, a reading from a curve |

After a change of the input only the formulas are recalculated. A warning appears above the table that the values from the
program and the choice of formulas hold for the original input. Such a workbook shows the effect of the change
approximately; for an assessment enter the change in the program.

## Keyboard shortcuts

| Key | Action |
|---|---|
| `Ctrl+N`, `Ctrl+O`, `Ctrl+S` | new, open, save |
| `Ctrl+Z`, `Ctrl+Y` | undo, redo |
| `Ctrl+D` | add case |
| `Ctrl+K` | materials |
| `Ctrl+R`, `Ctrl+P` | save and print the report |
| `Ctrl+E` | save the calculation to Excel |
| `F1` | manual |

## Sources

- M. C. Y. Niu, *Airframe Stress Analysis and Sizing*, Ch. 10 to 14
- P. Kuhn, J. P. Peterson, L. R. Levin, *A Summary of Diagonal Tension, Part I*, NACA TN 2661, 1952
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part I*, NACA TN 3781
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part III*, NACA TN 3783
- NASA SP-8007, *Buckling of Thin-Walled Circular Cylinders*
- G. Gerard, *Handbook of Structural Stability, Part IV*, NACA TN 3784
- G. Gerard, *Handbook of Structural Stability, Part V*, NACA TN 3785
- P. Kuhn, NACA WR L-402 and L-323, 1942
- J. P. Grosskurth et al., *Shear Buckling of Square Perforated Plates*, NASA CR-132548
- S. P. Timoshenko, J. M. Gere, *Theory of Elastic Stability*
- MIL-HDBK-5J, 2003
