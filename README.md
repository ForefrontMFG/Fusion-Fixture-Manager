# Fixture Manager for Autodesk Fusion

Fixture Manager is a Fusion add-in for CAM workholding. It keeps a library of your zero point
plates, vises, chucks, hard jaws, soft jaw blanks and custom fixtures, each tracked by its Fusion
file's **URN**. In a CAM design it inserts or swaps the whole stack (plate → vise → jaws) and
**rigidly joins the stock to it**. Swap a 4" vise with 1.000" jaws for a 6" vise with 1.750" jaws
and the part moves to the new seat height, the setups' fixture lists are refreshed, and toolpaths
can be regenerated.

Highlights:

- **No configurations.** Each fixture is its own ordinary Fusion design, placed by named joint
  origins (`FM_*`), so the same library file works in every job.
- **Zero point plates:** stud patterns, plate positions and rotation on the plate.
- **Vises and centering chucks:** jaws slide to the stock width; chucks run 2, 3, 4 or 6 jaws,
  spaced automatically from one main jaw seat.
- **Hard jaws** (normal or reversed, stepped jaws with up to three seats) and **soft jaws**
  (local copies you cut, plus uncut soft jaw stock for the jaw-cutting setup).
- **One station per setup** (3 by default, up to 9): OP1 (the part goes to the fixture) and OP2
  and later (the fixture comes to the part, so each op cuts the previous op's rest stock). Each
  station has its own plate, vise, jaws and WCS, or the stock can sit straight on a plate.
- **CAM aware:** setups are linked to their station by name (`Op 1`, `Op 2`, `Op 3`) and keep
  their fixture and WCS selections across swaps.
- **Job setup tools:** Orient Part (pick the face that sits down and an X edge), Size Stock (box,
  round bar or dovetail stock from per-side allowances, rounded up to a stock size), Cut Soft Jaw
  Pocket (the part's outline cut into soft jaws, with drilled corner reliefs) and per vise/jaw
  clamping range checks.
- **Library tools:** Rig Fixture (click faces, edges and holes on a vendor model to create the
  `FM_*` joint origins) and Add Stud Pattern (52 / 96 mm zero point stud holes with their joint
  origin).
- **Shared library:** a plain JSON file, optionally shared through a Fusion hub folder and merged
  entry by entry, so several people can register fixtures at once.
When you swap, the add-in deletes its own joints, replaces what changed inside its container, and
recreates the joints from the joint origin names. It never tries to repair a joint that a
replaced component broke, so a swap has the same result every time.

---

## 1. Install

**From a release (simplest):**

1. Download `FixtureManager-v<version>.zip` from the
   [Releases](../../releases) page and unzip it somewhere permanent. You get a `FixtureManager`
   folder.
2. In Fusion, open **Utilities > Add-Ins > Scripts and Add-Ins**, select the **Add-Ins** tab,
   click **+**, and choose the `FixtureManager` folder.
3. Select **FixtureManager** and click **Run**. Tick *Run on Startup* to load it every time.
4. A **FIXTURES** tab appears in the Design and Manufacture workspaces with **Apply / Swap
   Fixture**, **Orient Part**, **Size Stock**, **Cut Soft Jaw Pocket**, **Rig Fixture**, **Add Stud
   Pattern**, **Register Fixture**, **Fixture Library**, **Publish Version** and **Check for
   Updates**.

**As a git clone (to get updates from inside Fusion):**

```bash
git clone https://github.com/ForefrontMFG/Fusion-Fixture-Manager.git FixtureManager
```

Add that folder in Scripts and Add-Ins as above. **Check for Updates** then fetches newer
versions from GitHub, lists their notes, and installs them (Stop and Run the add-in afterwards).
**Publish Version** is for maintainers of a fork: it commits, tags and pushes a new version to
the clone's own `origin`.

The library file defaults to `~/Documents/FixtureManager/fixture_library.json`.

### Shared library (Fusion hub)

Tick **Share in Fusion hub** in **Fixture Library** (on each computer). The library, presets,
machine locations and saved defaults (stock rule, stud spec, soft jaw settings) then live in the
hub folder **Fixture Manager / Library** as `fixture_library.json` and `fixture_presets.json`,
shared by everyone who turns sharing on.

- **This PC's files are the offline copy.** Everything keeps working without a connection; changes
  upload with the next save once the hub is reachable.
- **Reading:** before a command reads the library (at most every 20 s), the hub files are
  downloaded when they have a new version and merged into this PC's copy.
- **Saving:** after a command saves the library, it merges with the hub once more and uploads a new
  version of the same hub files (once the command has closed; Fusion doesn't allow uploads inside
  one). The files' version history in the hub is the library's history.
- **Merging, entry by entry:** a fixture, preset, location or setting changed on one computer only
  keeps that change, and a removal counts as a change. Changed on both, the one saved last wins
  (by its `updated` time; this PC's when there's no time). Removed on one and edited on the other,
  the edit is kept. Two people registering different fixtures at the same time both keep theirs.
- **Just after a save:** the hub needs about 30 s before a new version can be downloaded. Until
  then the other computers use their own copy, and an upload waiting on it retries by itself.
- Turning sharing on the first time merges this PC's library with whatever is already in the hub.
  The **Fixture Library** dialog shows the sync status.


## 2. Prepare library files (once per fixture)

Model each piece of workholding as its own, **non-configured** Fusion design, add the joint
origins below, save it, and run **Register Fixture** while it is the active document. Pick its
**Type**, give it a display name, and the URN plus its joint origins are stored in the library.
Re-register after you add, move or rename joint origins.

All joint origins have **Z pointing up** in the file, except where noted. Joint origins inside
child components are found too. When a name repeats, it is shown as `<occurrence>/<name>`.

| Type | Joint origins |
|---|---|
| **Zero point plate** | `FM_PlateMount` where the plate sits on the machine (also the machine-model attachment point). `FM_WCS` at the top center of the plate: the work offset. One receiver per position and stud pattern, `FM_ZP_<position>_<pattern>`, on the top face, e.g. `FM_ZP_Center_96`, `FM_ZP_A_52`, `FM_ZP_B_52` |
| **Vise** (body and master jaws only) | `FM_Center`, `FM_BaseTop`, and `FM_JawSeat_A1/A2` (plus `B1/B2` …) with X pointing toward the center. One stud per pattern it can mount with, `FM_ZP_52` and/or `FM_ZP_96`, on the underside |
| **Centering chuck** (main jaw + jaw count) | `FM_Center` on the chuck axis, `FM_BaseTop`, ONE main jaw seat `FM_JawSeat_A1` on a jaw slot (Z up, X pointing at the axis), and `FM_ZP_96` / `FM_ZP_52` studs. In Register also enter the **Jaw counts** it can run, e.g. `2, 3, 6`. In Apply you pick the **Number of jaws**: jaw 1 goes on the main seat and the others are spaced evenly around the axis (2 = 180°, 3 = 120°, 4 = 90°, 6 = 60°). All jaws slide to the grip width (the bar diameter) from one parameter, and the bar is centered on the axis. Use the Round stock configuration |
| **Vise with more seats** | A vise whose positions have more than two seats (`FM_JawSeat_A1` … `A6`) also works: one jaw per seat, all sliding together |
| **Hard jaw** (one jaw) | `FM_Bolt`, `FM_Grip` (grip edge, centered across the jaw), `FM_GripRev` (the reversed grip edge). Each grip sits where the part sits: at the bottom of the face for a seat on the chuck face, or at the inside corner where the face meets a step. Chuck jaws with steps add `FM_Grip2` / `FM_GripRev2` (jaw step 1) and `FM_Grip3` / `FM_GripRev3` (jaw step 2). Their X axes can point any way: the jaw faces from `FM_Bolt` toward `FM_Grip` |
| **Soft jaw blank** (one jaw) | `FM_Bolt`, `FM_Grip`; also enter the cut opening (spacer width) |
| **Fixture** (single mount point) | `FM_Mount` where the bottom center of the stock sits, plus `FM_ZP_<pattern>` studs if it goes on a plate |

**Clamping ranges** (hard jaws, optional): the range depends on the vise body and the jaws
together, so Register lists every vise and chuck in the library with the same jaw interface, each
with a range and a reversed range: the vendor's smallest and largest grip, e.g. `8.3-78` (mm, or
add `in`). On a chuck it's the diameter. **Any other vise** covers vises not listed (and vises
registered later). Apply uses the range for the vise and jaws picked, shows it under Jaw opening
(`✔ KSC3 80-190 + Grip jaw: 0-190 mm`) and won't run outside it. Blank rows aren't checked. Register
a new vise first, then re-register its jaws to give that pair a range.

Vises and jaws are matched by the same **Jaw interface** name, for example "KSC3 80". 

Notes:
- **Plates are placed by joint, not by their file origin.** `FM_PlateMount` is joined to a fixed
  `FM_MachinePos` point in the station container, so a plate modelled Y-up or off-origin still
  lands right.
- **Lock every child component to the file's joint origins.** If the joint origins sit in the
  file's top level but the body is in a child component, that child must be *Ground to Parent*
  (or jointed to something that is). That goes for every level: grounding an outer component
  doesn't hold the loose pieces inside it. A free child stays behind when Apply moves the file (on a
  plate, at OP2/OP3), so the model shows in the wrong place while the joints look right.
  **Register checks for this** and offers "Lock loose components" (ticked): it grounds them and
  saves the fixture file as a new version before registering. Apply also warns if one slips by.
- **Stock mount point** (fixtures): where the bottom center of the stock sits, normally
  `FM_Mount`. Register and Apply only offer real stock points, never the `FM_ZP_` studs,
  `FM_PlateMount`, `FM_WCS` or jaw seats.
- **A joint origin's offsets are measured in its own rotated frame.** A seat 60 mm from the center
  with its X turned 90° toward the center is offset X = −60 mm, not Y.
- **Files rigged with the AU2024 framework's names also work** for single-mount fixtures: "Stock
  Attachment" and "Stock Attachment - Fixturing Assembly" are recognized as stock mounts.
- **Don't register configuration rows.** Register refuses configured designs. Save the fixture as
  an ordinary design first and register that.

### Rig Fixture: make the joint origins by clicking

Instead of placing the joint origins above by hand, open the vendor model and run **Rig Fixture**.
Pick the **Type**, then click:

- **Up**: a flat face that faces up as the fixture sits (models drawn Y-up are fine).
- **X along**: a straight edge along the fixture's X (jaw travel on a vise). **Flip X** turns it round.
- The points the type needs. Each can be a face (its center), a hole edge (its center), an edge
  (its midpoint) or a point. Where up to four are allowed (jaw mounts, a jaw's mounting point) the
  picks are averaged, so click both screw holes. **Receiver holes** and **Stud holes** are read as
  52 / 96 mm squares, 4 holes each; any wall, chamfer or edge of a hole works, and the
  point goes on the face the hole opens onto; plate receivers are named by where they sit (`Center`, `Left`,
  `Right`, `Front`, `Back`).

Rig makes the joint origins in the file's root, replacing any with the same names, with X set by the
rules in the table (jaw seats toward the center, jaws from `FM_Bolt` toward `FM_Grip`). When Up isn't
the file's Z each one hangs off a small hidden `FM rig ...` sketch: keep those. Check the triads,
save, and run **Register Fixture**.

#### Dovetail fixtures

Pick the type **Dovetail fixture** instead of Fixture. It measures what the add-in needs:

| Pick | Gives |
|---|---|
| Top face | Up, the height of `FM_Mount` and the **Land width** (the whole top, even when it's split) |
| Dovetail flanks | The two angled faces: the **Throat width** where they meet the top, and the center line |
| Pin hole (optional) | The **Pin offset**. X points at the pin, so the stock's pin slot lands on it |
| Stud holes (optional) | `FM_ZP_52` / `FM_ZP_96`, and the center along the dovetail |

The sizes fill in as you pick and you can change them; **Height** (the dovetail above the top face) is
typed. Model the clamp where it holds the dovetail, or the width is off. The sizes are kept in the
fixture file, and **Register Fixture** fills them in for you.

### Add Stud Pattern: cut the zero-point studs

For a fixture you draw yourself (or stock that mounts straight on a plate): run **Add Stud
Pattern**, pick the flat face the studs go into, and pick **52 mm (M8)** or **96 mm (M10)**.

| Field | Meaning |
|---|---|
| Center | Optional: a point, vertex or circular edge. Default: the face's center of area (its centroid) |
| X along | Optional: an edge the square's sides run along. Default: the file's X |
| Rotation | Turns the square about its center from that X (counter-clockwise looking at the face), e.g. 45 deg for a diamond. `FM_ZP` turns with it |
| Add FM_ZP joint origin | `FM_ZP_52` / `FM_ZP_96` at the pattern center, Z into the part, ready for Register |
| Hole spec | Counterbore, thread, tap drill, depths (from the face), drill point, chamfer, thread chamfer diameter |
| Save spec as default | Keep the hole spec for that pattern |

The default spec: 6 mm deep counterbore at 12.025 mm (52) or 16.025 mm (96), a 0.7 mm x 45 deg
chamfer at the face, M8 18 mm deep in a 20 mm hole (52) or M10 22 mm deep in a 24 mm hole (96),
140 deg drill point, and a 45 deg chamfer where the tapped hole meets the counterbore floor, out to
8.5 mm (M8) or 10.5 mm (M10), 0.5 mm over the thread's major diameter (0 for none). It cuts one
hole feature (4 holes), the chamfers and a cosmetic thread, all named `FM Stud ...`, so you can
edit them later in the timeline. Fusion's thread sets the bore to
the thread's minor diameter. The preview shows the holes before you click **Cut holes**.

## 3. Prepare a job file

The easiest start is a job template set up as below; save it once and copy it for each job.

- **Everything hangs off the stock.** The template has no part: `Main Component / Model Component`
  is an empty slot whose `FM_Part` point is joined to the stock (`Part in Stock`, offset
  `PartLift` above the stock bottom). To add the part: activate Model Component, insert the part
  into it, and run **Orient Part** (or joint the part's bottom center to `FM_Part` by hand: length
  along X, width along Y, OP1 side up).
- **Every setup's model is `Model Component:1`** (the whole occurrence, never individual
  bodies). Then all setups have identical model selections, which "from preceding setup" stock
  needs, and a part inserted into the slot is picked up by every setup at once. Until a part is
  in, the face ops (stock only) generate and the adaptive ops error.
- **Stock parameters:** `StockX`, `StockY`, `StockZ`, `StockRadius` (= `StockX / 2`). Round bar
  comes from one top-level configuration that suppresses the radius feature; one configuration
  table in the job file is fine.
- **`StockOffsetX`** (optional): slides the stock and part along the jaws, + = the vise's +X
  (the file's +X when the vise isn't turned on its plate). Apply links it into the mount joint,
  so changing it later moves the stock without a re-apply. On OP2 the same thing is
  `StockOffsetX_OP2` / `StockOffsetX_OP3` (they move the hanging vise instead). Leave it out and nothing changes.
- **The stock sketch must be centered on `FM_Stock`** (its rectangle's center pinned to the sketch
  origin), so the stock grows evenly when `StockX`/`StockY` change.
- **`StockY` runs across the jaws.** With no rotation, the jaws grip the stock's Y extent, and
  the grip width is filled from it.
- **`FM_Stock`** (OP1): a joint origin at the **bottom center of the stock**, Z up. This is what
  lands on the OP1 jaws.
- **`FM_OP2`** (OP2): a joint origin on the stock, **flipped so Z points down into the part**,
  where the soft jaw faces sit. The OP2 stack hangs off this point. It is placed from the
  **stock top**: Z offset `-(StockZ - OP2Inset)`, where `OP2Inset` is how far the stock sits in
  the soft jaws (default 5 mm). Changing `StockZ` keeps the inset; changing `OP2Inset` slides the
  whole OP2 stack. (Its offsets follow its own flipped axes, hence the minus sign.)
- **`FM_OP3`** (OP3): the mirror of `FM_OP2` at the other end of the stock: Z offset `OP3Inset`
  up from the stock bottom, Z pointing up into the part. `OP3Inset` is how far the stock sits in
  the OP3 jaws. Anything other than flipping back and forth is a custom setup: move or turn
  `FM_OP3` in the job file.
- **`FM_OP4`, `FM_OP5`, …** (only when the job has more than three setups): one joint origin on
  the stock per extra station, placed where that op's grip point is, Z pointing up from the jaws
  into the part, like `FM_OP3`. Its parameters get the station suffix (`FM_GripWidth_OP4`,
  `StockOffsetX_OP4`, …).
- **Save** the design. Fusion only accepts referenced components into a saved document.
- **CAM setups belong to a station by name:** `Op 1…` → OP1, `Op 2…` → OP2, … up to `Op 9…`.
  Apply sets each setup's fixture to its station's container, and leaves other fixture items you
  added (clamps, …) alone. Put `[noFM]` in a setup's name to skip it. In a file whose setups have
  no station in their name, every setup uses OP1.
- **WCS:** after the first Apply of a station with a plate, pick the setup's WCS from that
  station's WCS component: origin = joint origin `FM_WCS_OP1` / `FM_WCS_OP2`, Z axis = the cube's
  face on the plate side, X axis = a side face. Swaps only re-join the WCS component, so the
  setup's selection survives.
- **OP2 stock:** "From preceding setup". It stays valid because the part never moves between
  setups.
- **Soft jaw cutting:** a separate setup (e.g. "Cut Soft Jaws") with the `FM Soft Jaw` bodies as
  its model, the vise as its fixture and the station's WCS. Give it no station in its name. Cut
  the profile into the `FM Soft Jaw` bodies with **Cut Soft Jaw Pocket** (see below).
- **Soft jaw stock:** with soft jaws, Apply also makes `FM Soft Jaw Stock 1`, `2`, …: uncut copies
  of the blank, one per jaw, joined bolt to bolt to their jaw so they follow it, and hidden. The
  soft jaw cutting setup gets them as its stock (stock mode "From solid"), so CAM cuts from the
  real blank to your profile. They're rebuilt with fresh blanks, and added to existing jaws on
  the next Apply.

## 4. Use it

**Apply / Swap Fixture** (Design or Manufacture workspace):

| Input | Meaning |
|---|---|
| Number of setups | how many stations this job has, 1–9 (3 by default). Saved in the job's `FM_Setups` parameter when you click OK, so you can also change it under Parameters. A station that already has a stack stays listed when you lower it |
| Station | **OP1** (the part goes to the fixture; the stack is grounded), **OP2** and later (the fixture comes to the part; the stack hangs off `FM_OP2`, `FM_OP3`, …). Each station keeps its own settings; switching reloads them |
| Preset | fills in a saved stack in one pick: fixture, plate, plate position and rotation, jaws, jaw position, number of jaws, orientation and seat. Offsets and the jaw opening belong to the part, so they stay as they are. A preset works on any station |
| Workpiece origin | prefilled with the stored origin, or `FM_Stock` (OP1) / `FM_OP2` (OP2) |
| Fixture / vise | pick from the library; `(none)` removes that station's stack; `(plate only - one-off fixture)` places just the plate; `(stock on plate - studs in the stock)` seats stock with its own studs in the plate (see below) |
| Zero point plate | `(no plate)` or a registered plate |
| Plate position | the plate's positions with a stud pattern this vise has, e.g. `Center (96 mm)` |
| Rotation on plate | 0 / 90 / 180 / 270° |
| Machine location | a saved machine location (e.g. *Table*, *TRT*), or leave setups as they are. Right after Apply, the station's setups get that location's **machine**, its **Table Attach Point**, and the plate's `FM_PlateMount` as **Part Attach Point**. Remembered per station and saved in presets |
| Mount point | (plain fixtures) joint origins of that fixture |
| Jaws, Jaw position, Orientation, Seat part on | (vises and chucks) jaws that fit; bolt position; normal or reversed (hard jaws); on a vise, **Jaw step** (`FM_Grip` / `FM_GripRev`) or **Top of jaw base** (`FM_BaseTop`); on a chuck, **Chuck face** (`FM_Grip` / `FM_GripRev`), **Jaw step 1** (`FM_Grip2` / `FM_GripRev2`) or **Jaw step 2** (`FM_Grip3` / `FM_GripRev3`) |
| Number of jaws | (chucks) how many jaws, from the chuck's registered jaw counts. Changing it replaces the jaws and respaces them; the seats live in a small local `FM Chuck Seats` component joined to the chuck |
| Jaw opening | Every station and jaw kind. **OP1 hard jaws** always close flush on the stock: the field shows the stock width and is locked, and `FM_GripWidth` is set to `StockY` (`StockX` when the stock is turned 90°), so changing the stock or switching to round bar moves the jaws with no re-apply (without `StockX`/`StockY` parameters it is measured at Apply). **OP2/OP3 hard jaws** use the width you enter (`FM_GripWidth_OP2` / `_OP3`), since they grip what the earlier ops left. **Soft jaws** use the cut opening you enter (`FM_JawOpening`, `_OP2`, `_OP3`) |
| Start from new soft jaw blanks | replaces cut soft jaws with fresh copies of the blank; otherwise they are kept. Soft jaws are local copies, so Get Latest never updates them: after editing a blank, re-register it and Apply with this ticked. It's ticked for you when the blank was re-registered since the jaws were made. Setups that machine the old jaws (their models are the jaw bodies, or they're named "…soft jaw…" and lost their models) are pointed at the new copies |
| Position stock manually | no stock joint for this station: OP1's stock (or an OP2 / OP3 stack) stays where you move it or joint it yourself, and later Applies and swaps leave it there. For the odd op that isn't a standard setup. Untick and Apply to join it again |
| X / Y / Z offset, Rotation, Flip | per-job adjustment on top of the seat. On a vise, X runs along the jaw faces and Y toward the part, however the jaw file's `FM_Grip` is turned; on a fixture or chuck they follow the mount point's own axes. Filled from the current joint, so edits you made to the mount joint by hand are kept |
| Point setups at container | links setups to their station's container, as described above |
| Regenerate toolpaths | starts regenerating all toolpaths |
| Save as preset | type a name to save this stack as a preset when you click OK (the same name replaces it) |

What Apply builds for a station with a plate:

```
FM Fixture  (OP1)                      FM OP2  (OP2, nothing grounded)
├── <plate>    FM_PlateMount → FM_MachinePos     ├── <plate>
├── <vise>     FM_ZP_<pattern> → plate receiver  ├── <vise>
├── jaws       FM_Bolt → FM_JawSeat_*            ├── FM Soft Jaw 1 / 2 (local copies)
└── FM OP1 WCS FM_WCS_OP1 → plate FM_WCS         └── FM OP2 WCS
stock FM_Stock → jaw 1 grip                      jaw 1 grip → stock FM_OP2
```

**Don't use Undo to reverse an Apply that involves jaws.** Undo can bring the old jaws back as
broken references. To go back, select the previous settings and run Apply again. (Undo of a plain
fixture swap, with no jaws, was tested and works.)

**One-off fixtures** (used for one job, not worth registering): pick `(plate only - one-off
fixture)` and a plate. Apply places the plate, its WCS and the machine location as usual, with no
fixture, jaws or stock joint. Model or insert the one-off fixture yourself, outside the `FM …`
container, joint the stock to it, and add it to the setups' fixtures (Apply keeps fixture
selections you added). On OP2 / OP3, move the plate into place along with it; later Applies leave
it there. If the fixture doesn't use the plate at all, leave the add-in out of that op: `(none)` on
the station and `[noFM]` in the setup's name.

**Stock on a plate** (studs cut into the stock with **Add Stud Pattern**): pick `(stock on plate -
studs in the stock)`, the workpiece origin, a plate, a **Plate position** (only receivers that
match the stock's `FM_ZP_52` / `FM_ZP_96` are listed) and a rotation. Apply places the plate, its
WCS and the machine location, and joints the stock's stud origin into the receiver, turned by the
rotation; that joint is the station's `FM Mount`. There are no offsets: the studs fix the
position. Size Stock and PartLift changes keep it seated. (Tested on OP1.)

**Machine locations** are saved from a setup that is already right: in **Fixture Library**, pick
the setup under *From setup*, type a name under *New location name* (e.g. "Table"), choose *Save
machine location from setup* and click OK. It stores the setup's machine and its Table Attach
Point (a joint origin in that machine's simulation model, found again by its path under the
Manufacture *Machines* component). Remove one with *Remove machine location*. The machine's
simulation model must be in the job file (pick that machine in any setup once).

**Presets** (and machine locations) are stored in `fixture_presets.json` next to the library
file, so a shared library shares them too. Remove one in **Fixture Library** (*Remove preset*). A preset whose
fixture, plate or jaws was removed from the library tells you so when you pick it.

**Speed:** Apply's message ends with how long it took and which steps were slow, e.g.
`Took 2.4 s (fixture 1.0, insert jaws 1.0)`. Re-applying with nothing swapped takes well under a
second; each newly inserted file costs Fusion about 0.8 s (a jaw set counts once, however many
jaws).

**Fixture Library:** set the library path, share it in the Fusion hub, look at fixture details, open a fixture's design, remove
an entry (the Fusion file is not touched), remove a preset, or check that every URN still resolves.

### Orient Part

Instead of jointing the part to `FM_Part` by hand: insert the part into Model Component, then run
**Orient Part**.

| Field | Meaning |
|---|---|
| Orient by | **A flat face**, or **Round sections / axes** when no flat face points towards the top or bottom |
| Face | A flat face on the part |
| Face is | **Sits down on the jaws** (the face goes to the bottom) or **Points up at the spindle** |
| X along | A straight edge that should run along the stock's X. Optional: the face's longest edge. Leave it empty on a round part: a round face has no straight edge, so X comes from the part's own axes (Turn left / right 90 still work) |
| First axis | (Round sections) A round face, circular edge or side face on the part. It is held exactly |
| Second axis | (Round sections) Another round face, or an edge, flat face, sketch line or construction axis. Optional: the part's own axes |
| ... axis is | **Runs along X**, **Runs along Y** or **Points up (Z)**. For two round sections at 90 deg that both lie flat, use X for one and Y for the other |
| Turn left / right 90, Flip over | Quarter turns about Z, and turning the part over about X |
| Size the stock too | Run Size Stock with your saved allowances in the same step (on by default) |
| Turn off dovetail stock | Only shown when the job has dovetail stock switched on. Ticked by default: the stock goes back to a box or round bar. Untick it to keep the dovetail when re-orienting; the stock is then not resized |

The preview shows the part (and stock) in place. **Place part** moves the part so the bottom
center of its box sits on `FM_Part`, with the picked edge along X, held by a rigid joint named
`FM Part` (from the picked face to `FM_Part`, with the offsets and angle it needs). The template's
`Part in Stock` joint and `PartLift` carry it from there. A round section that lies flat is
held on a joint origin named `Part Side Mount`, made at `FM_Part` in Model Component. Joints that
held the part before are removed (they would pull it back). With a component pattern of the part,
the first copy is moved and the copies follow. Run it again any time to re-orient.

### Size Stock

**Size Stock** works out `StockX`, `StockY`, `StockZ` and `PartLift` from the part in Model
Component and writes them as plain values, so you can still type over them in Change Parameters.

| Field | Meaning |
|---|---|
| Each side (X/Y) | Stock left beside the part at its widest point, on every side. Default 1 mm |
| On top (facing) | Stock above the part, faced off in OP1. Default 0.5 mm |
| Under the part | Stock below the part: what the OP1 jaws hold and OP2 faces off. Sets `PartLift`. Default 6.35 mm (1/4") |
| Round up to | Round each size up to this step, in inches (type `3 mm` for metric). Default 1/8"; 0 = exact. In Z the extra goes under the part, so the facing stays as set |
| Keep PartLift | Leave `PartLift` alone: Under the part is ignored and the Z rounding goes on top |
| Stock shape | Box, Round bar (`StockX` = `StockY` = the diameter), Dovetail or Dovetail on round bar. Starts on what the job uses |
| Save as default | Keep these allowances for next time (stored with the library presets) |

- The part is measured where it sits, in the stock's own frame (`FM_Stock`), so an off-center part
  still gets the full side allowance; the stock grows about its center.
- `StockZ` = part height + top + under, rounded up; `PartLift` = what's left under the part
  after rounding. The dialog shows both before anything changes.
- **Round bar** is sized from the part's real outline (its farthest point from the stock's axis),
  not its bounding box, so a round part isn't oversized. On OK the stock is switched to match: in
  the job template's configuration table the **Round** row (Round Bar fillet on) or the **Square**
  row; without a configuration table the Round Bar feature is turned on or off directly.
- A multi-part setup made with a component pattern in Model Component is sized for one part
  (the lowest-numbered copy).
- Run it again after changing the part: it doesn't follow the part on its own.

### Dovetail stock

For parts that OP2 holds on a dovetail fixture: OP1 cuts the dovetail on top of the stock, and
OP2 starts from the dovetailed stock.

1. **Orient the part upside down for OP1**: with Orient Part, its OP2 top faces the stock bottom.
2. **Size Stock** with Stock shape = **Dovetail**, or **Dovetail on round bar** (same profile, with
   every cut running out to the bar's edge; the diameter is sized to the part, not the land, and a
   land wider than the bar covers all of it). Extra fields:

   | Field | Meaning | Default |
   |---|---|---|
   | Part to mounting surface | Least stock between the part and the dovetail's land (`DovetailGap`); the rounding extra is added here | 3 mm |
   | Dovetail height | Above the land (`DovetailHeight`) | 2.5 mm |
   | Facing above dovetail | OP1 facing above the dovetail (`DovetailFacing`), exactly | 0.5 mm |
   | Land width | Mounting surface width (`DovetailLand`); Apply on OP2 sets it from the fixture | 24 mm |

   Heights from the stock bottom: OP2 top facing (On top, 0.5 mm = `PartLift`), the part, the gap,
   the land, the dovetail, then the OP1 facing. `StockZ` is rounded up, with the
   extra left in the gap; `OP2Inset` (stock above the land) is the dovetail height plus the facing, so
   `FM_OP2` sits on the land. `StockY` is at least the land plus a side
   allowance each side.
3. On OK it adds the `Dovetail*` parameters and builds the dovetailed stock in its own component,
   **FM Dovetail Stock**, nested inside Main Stock (so it moves with the stock and is copied when
   Main Stock is patterned). The component is hidden; turn on its light bulb under Stock > Main
   Stock to see it. It has the land (the face steps down `DovetailRelief` outside it), the 60 deg dovetail
   (`DovetailWidth` measured at the throat, `DovetailTop` wide at the top) and the pin slot. Each
   throat corner is drawn for easy CAM selection: the flank runs into an arc of the cutter's corner
   radius (`DovetailToolRadius`), which turns down into a short vertical wall meeting the land
   square, so the land and flanks stay clean faces. Jobs built by an older version (the dovetail
   as a body in Main Stock, or the radius filleted straight into the land) are rebuilt the next
   time you run Size Stock with Dovetail; check any OP1 selections on the dovetail afterwards. The component is added to OP1's model, so OP1 machines it
   and OP2 (stock from the previous setup) starts from it.
4. **Apply on OP2** with a dovetail fixture copies the fixture's throat width, height, land width and
   pin offset into the job.

Everything is parametric: change `StockX/Y/Z`, `OP2Inset` or any `Dovetail*` parameter and the body
follows. Choosing Box or Round bar in Size Stock suppresses the dovetail features again.

**Pin slot:** `DovetailPinDia` (4.025 mm, for a 4 mm pin) wide, in from the -Y flank at
`DovetailPinOffset` (5 mm) from center along X, ending in a half round `DovetailSlotEnd` (0.75 mm)
past the center line. The entry flares out at `DovetailFlareAngle` (60 deg from the dovetail's outer
edge) over the last `DovetailFlareDepth` (1.5 mm), and the slot's vertical corners (wall to flare,
flare to dovetail) are rounded `DovetailSlotRadius` (1 mm). Jobs built before the flare was added
get the new slot the next time you run Size Stock with Dovetail.

**Shifting the part on the fixture:** `DovetailShift` moves the pin slot and `FM_OP2` together, so the
part sits that far along the fixture and the pin still fits. Apply's X offset moves the stock without
moving the slot.

**Register a dovetail fixture:** set the Type to **Dovetail fixture** and check its throat width,
height, land width and pin offset (mm). After **Rig Fixture** with the same type, Register starts on it
with the measured sizes filled in.

### Cut Soft Jaw Pocket

Cuts the part's outline into a station's soft jaws. Apply a soft jaw blank on the station first
(usually OP2): the jaws stand at the cut opening and the part already sits where that station holds it.

| Field | |
|---|---|
| Station | The stations that have soft jaws |
| Resting face | The part face that sits on the pocket floor. Leave it empty for the part's largest flat face facing the jaws |
| Grip depth | The pocket floor's depth below the jaw tops. It starts at where the part sits now; change it and the station's stack slides (`OP2Inset` / `OP3Inset`) so the resting face lands on the floor |
| Clearance across jaws | Added each side in the closing direction (default 0, line to line) |
| Clearance along jaws | Added each side along the jaws (default 1 mm) |
| End mill | The end mill that profiles the pocket; the corner reliefs are sized for it (default 1/4"; type `6 mm` for metric; 0 = no reliefs) |
| Relief overlap | How far the drilled relief reaches past the corner and past the end mill's tangent points (default 0.25 mm) |
| Below the floor | **Relieve features below the floor** (bosses on the resting side), with a clearance (0.5 mm) and extra depth (0.5 mm) |
| Save as default | Keeps the clearances, tool and below-the-floor settings for next time |

The result box shows the floor, the stack's move, and how many corner reliefs and relief depths it
will cut; the preview shows the cut jaws. On **Cut pocket** each jaw gets these timeline features:

- **FM Pocket Floor:** a hidden construction plane at the floor.
- **FM Pocket** / **FM Pocket Cut:** the part's outline through the grip, cut from the floor up
  through the jaw tops. The outline is the part's widest section anywhere in the grip, so tapers and
  undercuts are covered. Every sharp outside corner of the part gets a **drilled relief**: a circle
  centered on the corner's bisector, inside the pocket, that passes `Relief overlap` past the corner
  tip and crosses each wall `Relief overlap` past the point where the end mill, profiling the pocket,
  becomes tangent to that wall. Drill the corners first; the end mill then never runs into a corner
  with full engagement. For a 1/4" end mill and 0.25 mm the relief is 4.867 mm at a square corner
  (the result box shows it).
- **FM Pocket Relief N** / **FM Pocket Relief Cut N:** deeper pockets for part features below the
  floor, each as deep as its feature plus the extra. Ones that miss the jaws are left out.

Running it again replaces the pocket. The sections are taken from a snapshot of the part, so the
pocket doesn't follow later part changes: run it again after changing the part. The clearances
are exact for square sides; on angled or curved sides they're approximate.

## Limits and notes

- **Don't use Undo to reverse an Apply with jaws.** It can bring old jaws back as broken
  references. Re-apply the previous settings instead.
- **After updating the add-in's files, Stop and Run it** in Scripts and Add-Ins.
- **Library files are inserted at their latest version.** If one changes later, use Get Latest.
  If that fails for a reference inside a station container, delete the occurrence and Apply
  again with the same settings.
- **The machine isn't set by the add-in.** Pick each setup's machine yourself.
- **One stack per station**, up to nine stations per file (`FM_Setups`, 3 by default).
- If a joint can't be solved, Apply stops with Fusion's message and rolls the whole command back.

## Layout

```
FixtureManager/
  FixtureManager.py / .manifest   add-in entry point
  fm/library.py                   JSON library (no Fusion dependency, unit-testable)
  fm/jawmath.py                   naming, jaw and plate placement math (no Fusion dependency)
  fm/fusion_ops.py                insert / swap / joint / station / WCS / CAM logic
  fm/commands.py                  toolbar commands and dialogs
  fm/updater.py                   publish to / update from GitHub via git (no Fusion dependency)
  fm/hubsync.py, libmerge.py      shared library in a Fusion hub folder; entry-by-entry merge
  fm/stockmath.py, stock_ops.py   Size Stock
  fm/orientmath.py, orient_ops.py Orient Part
  fm/rigmath.py, rig_ops.py       Rig Fixture
  fm/studmath.py, stud_ops.py     Add Stud Pattern
  fm/dovetailmath.py, dovetail_ops.py   dovetail stock
  fm/softjawmath.py, softjaw_ops.py     Cut Soft Jaw Pocket
  (the *math.py modules have no Fusion dependency and are unit-tested)
  resources/                      icons (regenerate with tools/make_icons.py)
  tests/                          run: python3 -m unittest discover tests
```

## License

MIT. See [LICENSE](LICENSE).
