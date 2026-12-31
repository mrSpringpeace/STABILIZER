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

A part is green only when everything that concerns it has been assessed.

RF is the number by which the whole load is multiplied to reach the limit state. It is always rounded down. For combined
loading it is not the reciprocal of the sum of the ratios.

## When the part may buckle

Buckling of a sheet need not mean failure. The program therefore follows two things separately:

| Limit state | Compared with |
|---|---|
| Onset of buckling | the load you choose |
| Ultimate failure | the ultimate load |

The program never chooses a load by itself. Until you do, the onset of buckling is not assessed. The reason you write is
printed in the report as well.

If a part buckles below ultimate load, its strength after buckling has to be assessed too.

## Load cases

The table accepts data from Excel by `Ctrl+V`: the case name and the load columns in the same order as in the program.
With a header the columns may come in another order and some may be missing. Pasted cases replace the present ones.
Numbers must not contain a thousands separator; if any row cannot be read, nothing is pasted.

## Flat plate

A rectangle a × b with thickness t. Each edge can be hinged, clamped or free. Choose clamped only if the edge really
resists rotation; a sheet riveted to a thin stiffener is closer to hinged.

| Load | Meaning |
|---|---|
| Nx | compression in x |
| Nb | in-plane bending, value at the edge; positive compresses the top edge |
| Ny | compression in y |
| Nxy | shear |

The load is entered as a flow in N/mm or as a stress in MPa. Switching converts the numbers.

The program computes the buckling coefficient directly by the Ritz method for the given edges and aspect ratio. Where a
book formula exists, the sheet shows it alongside. If they differ by more than 8 %, the result is not accepted.

For combined loading all components are solved together. In the elastic range this solution governs. Once plasticity
lowers the stress by more than 5 %, the stricter of it and the interaction equation governs.

The drawing shows the buckled shape. The calculation does not give its size.

## Material, plasticity and cladding

The library holds values from MIL-HDBK-5J with the table number. The handbook is cancelled and superseded by MMPDS; use
valid data for certification. The *Edit copy* button creates your own material.

The exponent n describes the shape of the compressive stress-strain curve. It is a typical, not a guaranteed value.
Where the handbook does not give it, the library has n = 20 and a question mark. If the result depends on it, the sheet
shows what a change of it does.

Stress above the proportional limit is reduced per Niu, Eq. 11.2.7 for compression and 11.2.8 for shear. The modulus of
elasticity is the tension one everywhere; it is about 2 % lower than in compression.

For clad sheet, buckling uses the thickness reduced per Niu, Fig. 11.2.6, and the yield stress of the core alone. Static
strength is computed on the actual thickness with the values of the clad sheet.

## Calculation sheet

![Calculation sheet](sheet.png)

Every step has a formula, the substitution, the result and the source. The number in the sheet comes from evaluating the
same formula that is written next to it, so the sheet and the calculation cannot differ.

## Report and files

*File → Save report* writes PDF, Word or HTML. It contains the input, the drawing, all checks and the calculation sheets
of the cases in which each check comes out worst.

Projects are saved to a `.stab` file, which is readable JSON text.

## Keyboard shortcuts

| Key | Action |
|---|---|
| `Ctrl+N`, `Ctrl+O`, `Ctrl+S` | new, open, save |
| `Ctrl+Z`, `Ctrl+Y` | undo, redo |
| `Ctrl+D` | add case |
| `Ctrl+K` | materials |
| `Ctrl+R`, `Ctrl+P` | save and print the report |
| `F1` | manual |

## Sources

- M. C. Y. Niu, *Airframe Stress Analysis and Sizing*, Ch. 11
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part I*, NACA TN 3781
- S. P. Timoshenko, J. M. Gere, *Theory of Elastic Stability*
- MIL-HDBK-5J, 2003
