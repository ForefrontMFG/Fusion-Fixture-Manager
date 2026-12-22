"""Toolbar commands: Apply / Swap Fixture, Register Fixture, Fixture Library."""

import math
import os
import traceback

import adsk.core
import adsk.fusion

from . import dovetail_ops
from . import hubsync
from . import dovetailmath as dm
from . import fusion_ops as ops
from . import jawmath as jm
from . import library
from . import orient_ops
from . import orientmath as om
from . import rig_ops
from . import softjaw_ops
from . import softjawmath as sjm
from . import stud_ops
from . import studmath as st
from . import stock_ops
from . import stockmath as sm
from . import updater

TAB_ID = 'FixtureManagerTab'
TAB_NAME = 'FIXTURES'
PANEL_ID = 'FixtureManagerPanel'
PANEL_NAME = 'Fixture Manager'
WORKSPACES = ['FusionSolidEnvironment', 'CAMEnvironment']
ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources')

NONE_LABEL = '(none - remove fixture)'
NO_PLATE = '(no plate)'
PLATE_ONLY = '(plate only - one-off fixture)'
STOCK_ON_PLATE = '(stock on plate - studs in the stock)'
NO_PRESET = '(pick a preset)'
NO_LOCATION = '(leave setups as they are)'

_handlers = []  # Fusion only keeps weak references to handlers.


def _app():
    return adsk.core.Application.get()


def _ui():
    return _app().userInterface


def _report_exception():
    _ui().messageBox('Fixture Manager error:\n\n' + traceback.format_exc())


def _show(msgs, title='Fixture Manager'):
    _ui().messageBox('\n'.join(msgs) if msgs else 'Done.', title)


# ------------------------------------------------------------------ handler plumbing

class _Created(adsk.core.CommandCreatedEventHandler):
    def __init__(self, cmd_obj):
        super().__init__()
        self.cmd_obj = cmd_obj

    def notify(self, args):
        try:
            cmd = args.command
            self.cmd_obj.inputs = cmd.commandInputs
            for event, cls, fn in ((cmd.execute, _CmdEvent, self.cmd_obj.on_execute),
                                   (cmd.inputChanged, _InputChanged, self.cmd_obj.on_input_changed),
                                   (cmd.validateInputs, _Validate, self.cmd_obj.on_validate),
                                   (cmd.destroy, _CmdEvent, self.cmd_obj.on_destroy)):
                h = cls(fn)
                event.add(h)
                self.cmd_obj.handlers.append(h)
            if hasattr(self.cmd_obj, 'on_preview'):
                h = _Preview(self.cmd_obj.on_preview)
                cmd.executePreview.add(h)
                self.cmd_obj.handlers.append(h)
            self.cmd_obj.on_create(cmd, cmd.commandInputs)
        except ops.FixtureError as ex:
            _ui().messageBox(str(ex), 'Fixture Manager')
        except Exception:
            _report_exception()


class _CmdEvent(adsk.core.CommandEventHandler):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def notify(self, args):
        try:
            self.fn(args)
        except ops.FixtureError as ex:
            _ui().messageBox(str(ex), 'Fixture Manager')
            self._fail(args, str(ex))
        except Exception:
            _report_exception()
            self._fail(args, 'Unexpected error')

    @staticmethod
    def _fail(args, message):
        # On execute, this makes Fusion abort the command and roll back its changes, so a
        # failed apply never leaves a half-mounted fixture behind.
        try:
            args.executeFailed = True
            args.executeFailedMessage = message
        except Exception:
            pass


class _Preview(adsk.core.CommandEventHandler):
    """Live preview: Fusion undoes it before the next one and before execute. A failed preview
    just shows nothing; the dialog's own text says why."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def notify(self, args):
        try:
            self.fn(args)
        except Exception:
            pass


class _InputChanged(adsk.core.InputChangedEventHandler):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def notify(self, args):
        try:
            self.fn(args)
        except ops.FixtureError as ex:
            _show([str(ex)])
        except Exception:
            _report_exception()


class _Validate(adsk.core.ValidateInputsEventHandler):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def notify(self, args):
        try:
            args.areInputsValid = bool(self.fn(args))
        except Exception:
            args.areInputsValid = False


class BaseCommand(object):
    cmd_id = ''
    name = ''
    tooltip = ''
    icon = ''

    def __init__(self):
        self.inputs = None
        self.handlers = []

    def on_create(self, cmd, inputs):
        pass

    def on_execute(self, args):
        pass

    def on_input_changed(self, args):
        pass

    def on_validate(self, args):
        return True

    def on_destroy(self, args):
        self.handlers = []


def _dropdown(inputs, input_id, label, items, selected=None):
    dd = inputs.addDropDownCommandInput(input_id, label, adsk.core.DropDownStyles.TextListDropDownStyle)
    for i, text in enumerate(items):
        dd.listItems.add(text, text == selected if selected is not None else i == 0)
    if items and not any(li.isSelected for li in dd.listItems):
        dd.listItems.item(0).isSelected = True
    return dd


def _selected_text(dd):
    return dd.selectedItem.name if dd.selectedItem else None


def _load_library():
    hubsync.pull()
    try:
        return library.FixtureLibrary()
    except Exception as ex:
        raise ops.FixtureError('Could not read the fixture library at\n{}\n\n{}'.format(
            library.library_path(), ex))


# ------------------------------------------------------------------ Apply / Swap

ORIENTATIONS = ['Normal', 'Reversed']


class ApplyFixtureCommand(BaseCommand):
    cmd_id = 'FM_ApplyFixture'
    name = 'Apply / Swap Fixture'
    tooltip = ('Insert a fixture or vise from the library (or swap the current one), choose jaws, '
               'and rigidly mount the workpiece. CAM setups are pointed at the fixture container.')
    icon = 'apply'

    def on_create(self, cmd, inputs):
        _, design = ops.active_design()
        self.design = design
        self._picked_workpiece = None
        self.lib = _load_library()
        self.by_label = {library.FixtureLibrary.label(e): e for e in self.lib.mountables()}
        self.plate_by_label = {library.FixtureLibrary.label(e): e for e in self.lib.plates()}
        um = design.unitsManager
        cmd.setDialogMinimumSize(400, 460)
        zero = adsk.core.ValueInput.createByReal(0.0)

        names = ops.stations(design)
        count = inputs.addIntegerSpinnerCommandInput('setup_count', 'Number of setups', 1, jm.MAX_STATIONS, 1,
                                                     len(names))
        count.tooltip = ('How many setups (stations OP1..OPn) this job has; stored in the job\'s FM_Setups '
                         'parameter when you click OK. OP2 and later hang off FM_OP2, FM_OP3, ... on the stock.')
        _dropdown(inputs, 'station', 'Station', names)
        preset = _dropdown(inputs, 'preset', 'Preset', [NO_PRESET] + self.lib.preset_names())
        preset.tooltip = ('Fills in a saved stack: fixture, plate, jaws, orientation and seat. Offsets and '
                          'the jaw opening stay as they are. Save one with "Save as preset" below.')
        inputs.addTextBoxCommandInput('status', 'Current', '', 5, True)
        sel = inputs.addSelectionInput('workpiece', 'Workpiece origin',
                                       'OP1: FM_Stock on the stock (part goes to the fixture). '
                                       'OP2 and later: FM_OP2, FM_OP3, ... on the stock (the fixture comes to the part).')
        sel.addSelectionFilter('JointOrigins')
        sel.setSelectionLimits(0, 1)
        fixture = _dropdown(inputs, 'fixture', 'Fixture / vise', [NONE_LABEL, PLATE_ONLY, STOCK_ON_PLATE] + list(self.by_label.keys()))
        fixture.tooltip = ('"{}": just the zero point plate, its WCS and the machine location, for a fixture '
                           'you model in this file and don\'t register. You place that fixture and the stock '
                           'yourself.\n"{}": stock with its own studs (Add Stud Pattern) sits straight in the plate\'s '
                           'receiver.'.format(PLATE_ONLY, STOCK_ON_PLATE))
        _dropdown(inputs, 'mount', 'Stock mount point', [])
        _dropdown(inputs, 'plate', 'Zero point plate', [NO_PLATE] + list(self.plate_by_label))
        _dropdown(inputs, 'plate_pos', 'Plate position', [])
        _dropdown(inputs, 'plate_rot', 'Rotation on plate', ['{} deg'.format(r) for r in jm.ROTATIONS])
        loc = _dropdown(inputs, 'location', 'Machine location', [NO_LOCATION] + self.lib.location_names())
        loc.tooltip = ('Points this station\'s setups at a saved machine location: its machine, its Table '
                       'Attach Point, and the plate\'s FM_PlateMount as Part Attach Point. Save locations '
                       'in Fixture Library from a setup that is already right.')
        _dropdown(inputs, 'jaws', 'Jaws', [])
        _dropdown(inputs, 'position', 'Jaw position', [])
        _dropdown(inputs, 'jaw_count', 'Number of jaws', [])
        _dropdown(inputs, 'orientation', 'Orientation', ORIENTATIONS)
        _dropdown(inputs, 'seat', 'Seat part on', [])
        # Two inputs, shown one at a time: a command input's label can't be changed later.
        inputs.addValueInput('width', 'Grip width', um.defaultLengthUnits, zero)
        inputs.addValueInput('opening', 'Jaw opening', um.defaultLengthUnits, zero)
        inputs.addTextBoxCommandInput('range_check', 'Clamping range', '', 1, True)
        inputs.addBoolValueInput('new_blank', 'Start from new soft jaw blanks', True, '', False)
        manual = inputs.addBoolValueInput('manual', 'Position stock manually', True, '', False)
        manual.tooltip = ('No joint between this station\'s fixture and the stock. OP1: the stock stays '
                          'where you put it; OP2 / OP3: the stack does. Move it or add your own joint; '
                          'later Applies (swaps too) leave it where it is. Untick to join it again.')
        inputs.addValueInput('xoffset', 'X offset', um.defaultLengthUnits, zero)
        inputs.addValueInput('yoffset', 'Y offset', um.defaultLengthUnits, zero)
        inputs.addValueInput('zoffset', 'Z offset', um.defaultLengthUnits, zero)
        inputs.addValueInput('angle', 'Rotation about Z', 'deg', zero)
        inputs.addBoolValueInput('flip', 'Flip', True, '', False)
        inputs.addBoolValueInput('setups', 'Point setups at container', True, '', True)
        inputs.addBoolValueInput('regen', 'Regenerate toolpaths', True, '', False)
        save = inputs.addStringValueInput('save_preset', 'Save as preset', '')
        save.tooltip = ('Type a name to save this stack as a preset when you click OK (same name '
                        'replaces it). Remove presets in Fixture Library.')
        if not self.by_label:
            inputs.addTextBoxCommandInput('hint', '', 'Library is empty. Open a fixture design and '
                                          'use Register Fixture first.', 2, True)
        self._load_station('OP1')

    def _select(self, input_id, text):
        for li in self.inputs.itemById(input_id).listItems:
            if li.name == text:
                li.isSelected = True
                return

    def _load_station(self, station):
        """Fill the dialog from one station's saved settings."""
        self.station = station
        design, inp = self.design, self.inputs
        with ops.use_station(station):
            self.state = state = ops.load_state(design)
            off = ops.current_offsets(design, state, station=station)
            inp.itemById('status').text = ops.status_text(design, station=station)
            sel = inp.itemById('workpiece')
            sel.clearSelection()
            jo = ops.find_workpiece_origin(design, state)
            if jo:
                sel.addSelection(jo)
        self.jaw_state = state.get('jaws') or {}
        self.plate_state = state.get('plate') or {}
        self.pref = {}  # a picked preset's choices; list refreshes prefer them over the station's
        self._select('preset', NO_PRESET)
        cur = self.lib.get(state.get('fixture_urn', ''))
        labels = [li.name for li in inp.itemById('fixture').listItems]
        if state.get('stock_studs'):
            self._select('fixture', STOCK_ON_PLATE)
        elif state.get('plate_only'):
            self._select('fixture', PLATE_ONLY)
        else:
            self._select('fixture', library.FixtureLibrary.label(cur) if cur else (labels[3] if len(labels) > 3 else NONE_LABEL))
        self._select('plate', next((l for l, e in self.plate_by_label.items()
                                    if e['urn'] == self.plate_state.get('urn')), NO_PLATE))
        self._select('plate_rot', '{} deg'.format(self.plate_state.get('rotation_deg', 0)))
        self._select('location', state.get('location') if state.get('location') in self.lib.locations else NO_LOCATION)
        self._select('orientation', ORIENTATIONS[1] if self.jaw_state.get('reversed') else ORIENTATIONS[0])
        for key, input_id in (('x', 'xoffset'), ('y', 'yoffset'), ('z', 'zoffset'), ('angle', 'angle')):
            inp.itemById(input_id).value = off[key]
        inp.itemById('flip').value = off['flip']
        inp.itemById('manual').value = bool(state.get('manual'))
        self._show_offsets()
        inp.itemById('new_blank').value = False
        self._refresh(initial=True)
        self._refresh_plate(initial=True)

    # --- helpers

    def _entry(self):
        return self.by_label.get(_selected_text(self.inputs.itemById('fixture')))

    def _plate_only(self):
        return _selected_text(self.inputs.itemById('fixture')) == PLATE_ONLY

    def _stock_on_plate(self):
        return _selected_text(self.inputs.itemById('fixture')) == STOCK_ON_PLATE

    def _picked_origin(self):
        sel = self.inputs.itemById('workpiece')
        if sel.selectionCount:
            jo = adsk.fusion.JointOrigin.cast(sel.selection(0).entity)
            if jo is not None:
                return jo
        return getattr(self, '_picked_workpiece', None)

    def _plate_entry(self):
        return self.plate_by_label.get(_selected_text(self.inputs.itemById('plate')))

    def _plate_choice(self):
        """(position, pattern) chosen in the 'plate_pos' list, or None."""
        return getattr(self, 'plate_choice_by_label', {}).get(_selected_text(self.inputs.itemById('plate_pos')))

    def _refresh_plate(self, initial=False):
        entry, plate = self._entry(), self._plate_entry()
        if self._stock_on_plate():
            try:
                studs = ops.stock_studs(self._picked_origin())
            except Exception:
                studs = []
        else:
            studs = (entry or {}).get('stud_patterns') or []
        choices = jm.plate_choices(plate.get('plate_positions') or {}, studs) \
            if ((entry or self._stock_on_plate()) and plate) else []
        self.plate_choice_by_label = {'{} ({} mm)'.format(pos, pat): (pos, pat) for pos, pat in choices}
        pref = None
        if self.pref.get('plate_position'):
            pref = '{} ({} mm)'.format(self.pref['plate_position'], self.pref.get('plate_pattern'))
        elif initial and self.plate_state:
            pref = '{} ({} mm)'.format(self.plate_state.get('position'), self.plate_state.get('pattern'))
        self._fill('plate_pos', list(self.plate_choice_by_label), pref)
        show = bool(entry) or self._stock_on_plate()
        # Plate only: no fixture to place on the plate, so no position or rotation on it.
        self.inputs.itemById('plate').isVisible = show or self._plate_only()
        self.inputs.itemById('plate_pos').isVisible = show and plate is not None
        self.inputs.itemById('plate_rot').isVisible = show and plate is not None

    def _jaw_entry(self):
        return getattr(self, 'jaw_by_label', {}).get(_selected_text(self.inputs.itemById('jaws')))

    def _is_vise(self):
        """Vises and centering chucks: both take jaws."""
        e = self._entry()
        return bool(e) and library.FixtureLibrary.kind(e) in jm.JAWED_KINDS

    def _is_chuck(self):
        e = self._entry()
        return bool(e) and library.FixtureLibrary.kind(e) == jm.KIND_CHUCK

    def _fill(self, input_id, items, preferred=None):
        dd = self.inputs.itemById(input_id)
        dd.listItems.clear()
        for t in items:
            dd.listItems.add(t, t == preferred)
        if items and not dd.selectedItem:
            dd.listItems.item(0).isSelected = True

    def _width_input(self):
        # One "Jaw opening" field for every station and jaw kind (the old separate "Grip width"
        # input stays hidden).
        return self.inputs.itemById('opening')

    def _follows_stock(self, jaw):
        """OP1 hard jaws always close flush on the stock: their opening isn't typed."""
        return self.station == 'OP1' and bool(jaw) and jaw.get('kind') != jm.KIND_SOFT_JAW

    def _default_width(self, jaw):
        """Keep the current value when the same kind of jaws stay on; otherwise start from the
        stock width (hard jaws) or the blank's cut opening (soft jaws). OP1 hard jaws always
        show the stock width they will be linked to."""
        soft = jaw.get('kind') == jm.KIND_SOFT_JAW
        sel = self.inputs.itemById('workpiece')
        jo = adsk.fusion.JointOrigin.cast(sel.selection(0).entity) if sel.selectionCount else None
        if self._follows_stock(jaw) and jo and jo.assemblyContext:
            return ops._hard_jaw_width(self.design, jo, self.inputs.itemById('angle').value)[1]
        with ops.use_station(self.station):
            param = ops.station_name(jm.JAW_OPENING_PARAM if soft else jm.GRIP_WIDTH_PARAM)
        p = self.design.userParameters.itemByName(param)
        if p and (self.jaw_state.get('kind') == jaw.get('kind')):
            return p.value
        if soft:
            return jaw.get('cut_opening_cm') or 0.0
        if jo and jo.assemblyContext:
            ex, ey = ops.workpiece_extents(jo)
            return jm.grip_width(ex, ey, self.inputs.itemById('angle').value)
        return 0.0

    def _refresh(self, initial=False, changed=None):
        entry = self._entry()
        vise = self._is_vise()
        mount = self.inputs.itemById('mount')
        mount.isVisible = bool(entry) and not vise
        if changed in (None, 'fixture') and entry and not vise:
            names = library.stock_mount_candidates(entry.get('mount_points') or []) or entry.get('mount_points') or []
            pref = self.pref.get('mount') or (self.state.get('mount') if initial else None)
            default = entry.get('default_mount') if entry.get('default_mount') in names else None
            self._fill('mount', names, pref if pref in names else default)

        if changed in (None, 'fixture') and vise:
            jaws = self.lib.jaws_for(entry)
            self.jaw_by_label = {'{} ({})'.format(j.get('name'), 'soft' if j.get('kind') == jm.KIND_SOFT_JAW
                                                  else 'hard'): j for j in jaws}
            want = dict(self.jaw_state, **self.pref)
            cur = next((l for l, j in self.jaw_by_label.items() if j['urn'] == want.get('urn')), None)
            self._fill('jaws', list(self.jaw_by_label), cur)
            positions = entry.get('positions') or []
            self._fill('position', positions, want.get('position') if want.get('position') in positions else None)
            seats = jm.seat_options(library.FixtureLibrary.kind(entry))
            self._fill('seat', [label for label, _ in seats],
                       next((label for label, s in seats if s == want.get('seat')), None))
            if self._is_chuck():
                counts = [str(n) for n in (entry.get('jaw_counts') or jm.DEFAULT_JAW_COUNTS)]
                self._fill('jaw_count', counts, str(want.get('count') or ''))
            self._select('orientation', ORIENTATIONS[1] if want.get('reversed') else ORIENTATIONS[0])
        self.inputs.itemById('jaw_count').isVisible = self._is_chuck()
        jaw = self._jaw_entry() if vise else None
        soft = bool(jaw) and jaw.get('kind') == jm.KIND_SOFT_JAW
        for input_id in ('jaws', 'position', 'seat'):
            self.inputs.itemById(input_id).isVisible = vise
        self.inputs.itemById('width').isVisible = False
        opening = self.inputs.itemById('opening')
        opening.isVisible = vise
        # OP1 hard jaws: shown for reference, set from StockY when you click OK.
        opening.isEnabled = not self._follows_stock(jaw)
        self.inputs.itemById('orientation').isVisible = vise and bool(jaw) and not soft and bool(
            jaw.get('reversible'))
        new_blank = self.inputs.itemById('new_blank')
        new_blank.isVisible = vise and soft and self.jaw_state.get('urn') == (jaw or {}).get('urn')
        # The blank was re-registered since these jaws were copied: replacing them is the default.
        if new_blank.isVisible and changed in (None, 'fixture', 'jaws') and jm.blank_is_stale(self.jaw_state, jaw):
            new_blank.value = True
        width = self._width_input()
        if jaw and changed in (None, 'fixture', 'jaws', 'workpiece', 'angle'):
            if not (changed == 'angle' and soft):
                width.value = self._default_width(jaw)
        self._show_range()

    def _reversed(self):
        orient = self.inputs.itemById('orientation')
        return orient.isVisible and _selected_text(orient) == ORIENTATIONS[1]

    def _range_problem(self):
        """Why the chosen hard jaws can't grip the jaw opening, or None."""
        jaw = self._jaw_entry() if self._is_vise() else None
        if not jaw or jaw.get('kind') != jm.KIND_HARD_JAW:
            return None
        return jm.clamp_problem(jaw, self._reversed(), self._width_input().value, self._entry())

    def _show_range(self):
        box = self.inputs.itemById('range_check')
        jaw = self._jaw_entry() if self._is_vise() else None
        vise = self._entry()
        rng, own = jm.clamp_range(jaw, self._reversed(), (vise or {}).get('urn'))
        box.isVisible = bool(rng) and jaw.get('kind') == jm.KIND_HARD_JAW
        if box.isVisible:
            problem = self._range_problem()
            box.text = ('✖ ' + problem) if problem else '✔ {}: {} mm'.format(
                jm.clamp_pair_name(jaw, vise, own), jm.format_clamp_range(rng))

    def on_input_changed(self, args):
        if args.input.id == 'setup_count':
            self._refresh_stations()
            return
        if args.input.id in ('opening', 'orientation'):
            self._show_range()
        if args.input.id == 'station':
            self._load_station(_selected_text(args.input))
            return
        if args.input.id == 'preset':
            self._apply_preset(_selected_text(args.input))
            return
        if args.input.id in ('manual', 'fixture'):
            self._show_offsets()
        if args.input.id in ('fixture', 'jaws', 'workpiece', 'angle'):
            self._refresh(changed=args.input.id)
        if args.input.id in ('fixture', 'plate') or (args.input.id == 'workpiece' and self._stock_on_plate()):
            self._refresh_plate()

    def _show_offsets(self):
        # The offsets are the stock joint's, so they mean nothing without it. Plate only has no
        # stock joint at all.
        plate_only, studs = self._plate_only(), self._stock_on_plate()
        self.inputs.itemById('workpiece').isVisible = not plate_only
        self.inputs.itemById('manual').isVisible = not (plate_only or studs)
        joined = not (plate_only or studs) and not self.inputs.itemById('manual').value
        for input_id in ('xoffset', 'yoffset', 'zoffset', 'angle', 'flip'):
            self.inputs.itemById(input_id).isVisible = joined

    def _refresh_stations(self):
        """Station list for the Number of setups chosen. A station that already has a stack
        stays listed, so lowering the number can't hide it."""
        wanted = jm.station_names(self.inputs.itemById('setup_count').value, ops.used_stations(self.design))
        if wanted == [li.name for li in self.inputs.itemById('station').listItems]:
            return
        keep = self.station if self.station in wanted else wanted[-1]
        self._fill('station', wanted, keep)
        if keep != self.station:
            self._load_station(keep)

    def _apply_preset(self, name):
        """Fill the dialog from a saved preset. Its choices go in self.pref, which every list
        refresh prefers, so the lists rebuilt for the preset's fixture land on its values."""
        preset = self.lib.presets.get(name)
        if not preset:
            return
        missing = self.lib.preset_problems(preset)
        if missing:
            _ui().messageBox('Preset "{}" uses a {} that is no longer in the library.'.format(
                name, ' and '.join(missing)), 'Fixture Manager')
            return
        self.pref = {'urn': preset.get('jaws_urn'), 'position': preset.get('jaw_position'),
                     'count': preset.get('jaw_count'), 'reversed': bool(preset.get('reversed')),
                     'seat': preset.get('seat'), 'mount': preset.get('mount'),
                     'plate_position': preset.get('plate_position'), 'plate_pattern': preset.get('plate_pattern')}
        label_of = lambda urn, labels: next((l for l, e in labels.items() if e['urn'] == urn), None)
        self._select('fixture', label_of(preset['fixture_urn'], self.by_label))
        self._select('plate', label_of(preset.get('plate_urn'), self.plate_by_label) or NO_PLATE)
        self._select('plate_rot', '{} deg'.format(preset.get('plate_rotation_deg', 0)))
        if preset.get('location') in self.lib.locations:
            self._select('location', preset['location'])
        self._refresh(changed='fixture')
        self._refresh_plate()

    def _location(self):
        name = _selected_text(self.inputs.itemById('location'))
        loc = self.lib.locations.get(name)
        return dict(loc, name=name) if loc else None

    def _preset_settings(self, jaws, plate):
        """The dialog's stack as a preset (library.PRESET_KEYS)."""
        out = {'fixture_urn': self._entry()['urn']}
        if jaws:
            out.update({'jaws_urn': jaws['entry']['urn'], 'jaw_position': jaws['position'],
                        'jaw_count': jaws.get('count'), 'reversed': bool(jaws['reversed']), 'seat': jaws['seat']})
        else:
            out['mount'] = _selected_text(self.inputs.itemById('mount'))
        if plate:
            out.update({'plate_urn': plate['entry']['urn'], 'plate_position': plate['position'],
                        'plate_pattern': plate['pattern'], 'plate_rotation_deg': plate['rotation_deg']})
        location = _selected_text(self.inputs.itemById('location'))
        if location in self.lib.locations:
            out['location'] = location
        return out

    def on_validate(self, args):
        if self._plate_only():
            return self._plate_entry() is not None
        if self._stock_on_plate():
            sel = self.inputs.itemById('workpiece')
            if sel.selectionCount == 1:
                self._picked_workpiece = adsk.fusion.JointOrigin.cast(sel.selection(0).entity)
            return (sel.selectionCount == 1 and self._plate_entry() is not None
                    and self._plate_choice() is not None)
        entry = self._entry()
        if entry is None:
            return True  # remove
        sel = self.inputs.itemById('workpiece')
        if sel.selectionCount != 1:
            return False
        self._picked_workpiece = adsk.fusion.JointOrigin.cast(sel.selection(0).entity)
        if self._plate_entry() is not None and self._plate_choice() is None:
            return False  # this vise has no stud pattern that fits the plate
        if self._is_vise():
            jaw = self._jaw_entry()
            if self._range_problem():
                return False  # shown under Jaw opening
            # OP1 hard jaws close flush on the stock by themselves; every other opening is typed.
            return (jaw is not None
                    and self.inputs.itemById('position').selectedItem is not None
                    and (self._follows_stock(jaw) or self._width_input().value > 0))
        return self.inputs.itemById('mount').selectedItem is not None

    def _workpiece_for_execute(self):
        """The picked stock origin. Fusion can empty the selection between OK and execute (when
        the joint origin is rebuilt, e.g. on patterned stock), so fall back to the pick seen at
        the last validation, then to the station's own FM_Stock / FM_OPn."""
        sel = self.inputs.itemById('workpiece')
        if sel.selectionCount:
            return adsk.fusion.JointOrigin.cast(sel.selection(0).entity)
        picked = getattr(self, '_picked_workpiece', None)
        if picked is not None and picked.isValid:
            return picked
        with ops.use_station(self.station):
            jo = ops.find_workpiece_origin(self.design)
        if jo is None:
            raise ops.FixtureError('The workpiece origin pick was lost. Open Apply again and pick FM_Stock '
                                   '(OP1) or FM_OP2 / FM_OP3 on the stock.')
        return jo

    def on_execute(self, args):
        inp = self.inputs
        ops.set_station_count(self.design, inp.itemById('setup_count').value)
        update_setups = inp.itemById('setups').value
        if self._plate_only():
            msgs = ops.apply_plate_only({'entry': self._plate_entry()}, station=self.station,
                                        update_setups=update_setups, regenerate=inp.itemById('regen').value,
                                        location=self._location())
            if inp.itemById('save_preset').value.strip():
                msgs.append('Presets need a fixture from the library, so none was saved.')
            _after_apply_msgs[:] = msgs
            _app().fireCustomEvent(AFTER_APPLY_EVENT)
            return
        if self._stock_on_plate():
            pos, pat = self._plate_choice()
            plate = {'entry': self._plate_entry(), 'position': pos, 'pattern': pat,
                     'rotation_deg': int(_selected_text(inp.itemById('plate_rot')).split()[0])}
            msgs = ops.apply_stock_on_plate(plate, self._workpiece_for_execute(), station=self.station,
                                            update_setups=update_setups, regenerate=inp.itemById('regen').value,
                                            location=self._location())
            if inp.itemById('save_preset').value.strip():
                msgs.append('Presets need a fixture from the library, so none was saved.')
            _after_apply_msgs[:] = msgs
            _app().fireCustomEvent(AFTER_APPLY_EVENT)
            return
        entry = self._entry()
        if entry is None:
            _show(ops.remove_fixture(station=self.station))
            return
        jaws = None
        if self._is_vise():
            jaws = {
                'entry': self._jaw_entry(),
                'position': _selected_text(inp.itemById('position')),
                'reversed': (inp.itemById('orientation').isVisible
                             and _selected_text(inp.itemById('orientation')) == ORIENTATIONS[1]),
                'seat': dict(jm.seat_options(library.FixtureLibrary.kind(entry)))[_selected_text(inp.itemById('seat'))],
                'width_cm': self._width_input().value,
                'new_blank': inp.itemById('new_blank').isVisible and inp.itemById('new_blank').value,
            }
            if self._is_chuck():
                jaws['count'] = int(_selected_text(inp.itemById('jaw_count')))
        plate = None
        if self._plate_entry() is not None:
            pos, pat = self._plate_choice()
            plate = {'entry': self._plate_entry(), 'position': pos, 'pattern': pat,
                     'rotation_deg': int(_selected_text(inp.itemById('plate_rot')).split()[0])}
        msgs = ops.apply_fixture(
            entry,
            _selected_text(inp.itemById('mount')),
            self._workpiece_for_execute(),
            z_offset_cm=inp.itemById('zoffset').value,
            angle_rad=inp.itemById('angle').value,
            flip=inp.itemById('flip').value,
            update_setups=update_setups,
            regenerate=inp.itemById('regen').value,
            x_offset_cm=inp.itemById('xoffset').value,
            y_offset_cm=inp.itemById('yoffset').value,
            jaws=jaws, plate=plate, station=self.station, location=self._location(),
            manual=inp.itemById('manual').value)
        if entry.get('dovetail') and self.station != 'OP1':
            try:
                dims = dovetail_ops.apply_fixture_dims(self.design, entry['dovetail'])
                if dims:
                    msgs.append('Dovetail sizes from {}: {}.'.format(entry.get('name'), '; '.join(dims)))
                if not dovetail_ops.is_built(self.design):
                    msgs.append('This job has no dovetail stock yet: run Size Stock with Stock shape = Dovetail.')
            except ops.FixtureError as ex:
                msgs.append(str(ex))
        preset_name = inp.itemById('save_preset').value.strip()
        if preset_name:
            self.lib.save_preset(preset_name, self._preset_settings(jaws, plate))
            msgs.append('Saved preset "{}".'.format(preset_name))
        # Show the result once the command has finished: a message box here would hold the
        # command open, so Fusion wouldn't commit and redraw the model until it was closed.
        _after_apply_msgs[:] = msgs
        _app().fireCustomEvent(AFTER_APPLY_EVENT)  # runs once this command has finished


# ------------------------------------------------------------------ Register

# A type in Rig and Register only: the library keeps it as a fixture with 'dovetail' sizes.
DOVETAIL_LABEL = 'Dovetail fixture'
CLAMPINGS = [('Self-centering', jm.CLAMP_SELF_CENTERING), ('Fixed jaw', jm.CLAMP_FIXED_JAW)]


class RegisterFixtureCommand(BaseCommand):
    cmd_id = 'FM_RegisterFixture'
    name = 'Register Fixture'
    tooltip = ('Add (or update) the active, saved fixture, vise or jaw design in the library. '
               'Its URN is the key; joint origins define how it mounts.')
    icon = 'register'

    def on_create(self, cmd, inputs):
        try:
            self.info = ops.inspect_fixture_document()
            self.info['dovetail'] = rig_ops.saved_dovetail(ops.active_design()[1])
        except ops.FixtureError as ex:
            inputs.addTextBoxCommandInput('err', '', str(ex), 4, True)
            cmd.isOKButtonVisible = False
            self.info = None
            return
        self.lib = _load_library()
        existing = self.lib.get(self.info['urn']) or {}
        cmd.setDialogMinimumSize(400, 380)
        um = _app().activeProduct.unitsManager if _app().activeProduct else None
        self.um = um

        inputs.addTextBoxCommandInput('urn', 'URN', self.info['urn'], 2, True)
        inputs.addStringValueInput('name', 'Display name', existing.get('name', self.info['name']))
        cat = inputs.addStringValueInput('category', 'Category', existing.get('category', ''))
        cats = self.lib.categories()
        cat.tooltip = 'Existing: ' + (', '.join(cats) if cats else '(none yet)')

        kind = existing.get('kind') or self.info['kind_suggestion']
        rigged = self.info.get('dovetail')
        types = [jm.KIND_LABELS[k] for k in jm.KINDS]
        types.insert(1, DOVETAIL_LABEL)
        _dropdown(inputs, 'kind', 'Type', types, DOVETAIL_LABEL if kind == jm.KIND_FIXTURE
                  and dm.is_dovetail_fixture(rigged, existing) else jm.KIND_LABELS[kind])
        iface = inputs.addStringValueInput('iface', 'Jaw interface', existing.get('jaw_interface', ''))
        iface.tooltip = 'Same text on a vise and its jaws, e.g. "KSC3-80". Jaws are only offered for matching vises.'
        _dropdown(inputs, 'clamping', 'Clamping', [c[0] for c in CLAMPINGS],
                  CLAMPINGS[1][0] if existing.get('clamping') == jm.CLAMP_FIXED_JAW else CLAMPINGS[0][0])
        inputs.addValueInput('opening', 'Cut opening (spacer)', um.defaultLengthUnits if um else 'mm',
                             adsk.core.ValueInput.createByReal(existing.get('cut_opening_cm') or 0.0))
        counts = inputs.addStringValueInput('jaw_counts', 'Jaw counts', ', '.join(
            str(n) for n in (existing.get('jaw_counts') or jm.DEFAULT_JAW_COUNTS)))
        counts.tooltip = ('How many jaws this chuck can run, e.g. "2, 3, 6". Apply offers these and '
                          'spaces the jaws evenly from the main jaw (2 = 180 deg, 3 = 120 deg ...).')
        # Clamping ranges: one pair of rows per vise / chuck these jaws fit, plus "any vise".
        ranges = existing.get('clamp_range_cm') or {}
        by_vise = ranges.get('by_vise') or {}
        group = inputs.addGroupCommandInput('ranges', 'Clamping ranges (mm, or add "in")')
        group.isExpanded = True
        rows = group.children
        tip = ('The smallest and largest size {} grips, from the vendor, e.g. "8.3-78". A diameter on a '
               'chuck. Apply won\'t grip outside it. Blank: no check.')
        self.range_rows = []   # (vise entry or None, normal input, reversed input)
        bodies = [e for e in self.lib.sorted_entries() if self.lib.kind(e) in (jm.KIND_VISE, jm.KIND_CHUCK)]
        for i, vise in enumerate(bodies + [None]):
            saved = by_vise.get(vise['urn'], {}) if vise else ranges
            label = vise['name'] if vise else 'Any other vise'
            n = rows.addStringValueInput('vr_{}'.format(i), label, jm.format_clamp_range(saved.get('normal')))
            n.tooltip = tip.format('this jaw set on ' + label if vise else 'this jaw set on a vise not listed above')
            r = rows.addStringValueInput('vrr_{}'.format(i), label + ' reversed',
                                         jm.format_clamp_range(saved.get('reversed')))
            r.tooltip = 'The same with the jaws reversed (on FM_GripRev). Blank: no check.'
            self.range_rows.append((vise, n, r))

        dt = dm.register_defaults(rigged, existing)
        dtg = inputs.addGroupCommandInput('dovetail', 'Dovetail sizes')
        dtg.isExpanded = True
        for key, _, label in dm.FIXTURE_KEYS:
            v = dt.get(key, dm.FIXTURE_DEFAULTS[key])
            size = dtg.children.addValueInput('dt_' + key, label, 'mm', adsk.core.ValueInput.createByReal(v / 10.0))
            size.tooltip = ('Apply on OP2 copies this into the job\'s Dovetail parameters, so the dovetail OP1 '
                            'cuts fits this fixture. Rig Fixture fills in what it measured.')

        names = self.info['mount_points']
        # Only points the stock can sit on: FM_ZP_ studs, FM_PlateMount and the like are left out.
        candidates = library.stock_mount_candidates(names) or names
        default = existing.get('default_mount')
        default = default if default in candidates else library.pick_default_mount(names)
        mount_dd = _dropdown(inputs, 'default_mount', 'Stock mount point', candidates, default)
        mount_dd.tooltip = 'Where the bottom center of the stock sits on this fixture (usually FM_Mount).'
        rows = []
        for n in names:
            z = self.info['heights_cm'].get(n)
            if z is not None and um:
                rows.append('{}: Z = {}'.format(n, um.formatInternalValue(z, um.defaultLengthUnits, True)))
        inputs.addTextBoxCommandInput('heights', 'Joint origins', '\n'.join(rows) or '(none)',
                                      min(max(len(rows), 1), 8), True)
        inputs.addTextBoxCommandInput('problems', 'Check', '', 3, True)
        loose = inputs.addBoolValueInput('lock_loose', 'Lock loose components', True, '', True)
        loose.tooltip = ('These components hold bodies but aren\'t locked to the file or jointed, so they '
                         'would stay behind when the fixture is placed on a plate or at OP2/OP3. Ticked: '
                         'they are grounded to their parent and the file is saved as a new version.')
        loose.isVisible = bool(self.info['loose'])
        inputs.addTextBoxCommandInput('notes', 'Notes', existing.get('notes', ''), 3, False)
        self._refresh()

    def _kind(self):
        label = _selected_text(self.inputs.itemById('kind'))
        return next((k for k, l in jm.KIND_LABELS.items() if l == label), jm.KIND_FIXTURE)

    def _is_dovetail(self):
        return _selected_text(self.inputs.itemById('kind')) == DOVETAIL_LABEL

    def _problems(self):
        kind = self._kind()
        problems = jm.validate(kind, self.info['mount_points'])
        if self.info['loose'] and not self.inputs.itemById('lock_loose').value:
            problems.append('{} not locked to the file, so it would be left behind when the fixture is '
                            'placed. Tick "Lock loose components", or Ground to Parent it yourself.'.format(
                                ', '.join(self.info['loose'])))
        if self.info.get('is_configured'):
            # Apply refuses to insert configured designs, so catch it here instead.
            problems.append('This is a configured design. Rebuild it as an ordinary design and '
                            'register that file.')
        if kind == jm.KIND_FIXTURE and not library.stock_mount_candidates(self.info['mount_points']):
            problems.append('No joint origins found. Add one named "{}" at the part seat.'.format(
                library.MOUNT_PREFIX))
        if self._is_dovetail():
            problems += ['{} must be more than 0.'.format(label) for key, _, label in dm.FIXTURE_KEYS
                         if key != 'pin_offset_mm' and self.inputs.itemById('dt_' + key).value <= 0]
        if kind not in (jm.KIND_FIXTURE, jm.KIND_PLATE) and not self.inputs.itemById('iface').value.strip():
            problems.append('Enter a jaw interface name.')
        if kind == jm.KIND_CHUCK and not jm.parse_jaw_counts(self.inputs.itemById('jaw_counts').value):
            problems.append('Enter the jaw counts this chuck can run, e.g. "2, 3, 6".')
        if kind == jm.KIND_HARD_JAW:
            for _, *pair in self.range_rows:
                for inp in pair:
                    if not inp.isVisible:
                        continue
                    try:
                        jm.parse_clamp_range(inp.value)
                    except ValueError as ex:
                        problems.append('{}: {}'.format(inp.name, ex))
        if kind == jm.KIND_SOFT_JAW and self.inputs.itemById('opening').value <= 0:
            problems.append('Enter the cut opening (the spacer width between the jaws).')
        return problems

    def _refresh(self):
        kind = self._kind()
        self.inputs.itemById('iface').isVisible = kind not in (jm.KIND_FIXTURE, jm.KIND_PLATE)
        self.inputs.itemById('clamping').isVisible = kind == jm.KIND_VISE
        self.inputs.itemById('opening').isVisible = kind == jm.KIND_SOFT_JAW
        self.inputs.itemById('jaw_counts').isVisible = kind == jm.KIND_CHUCK
        self.inputs.itemById('ranges').isVisible = kind == jm.KIND_HARD_JAW
        self.inputs.itemById('dovetail').isVisible = self._is_dovetail()
        iface = self.inputs.itemById('iface').value.strip().lower()
        for vise, normal, rev in self.range_rows:
            fits = vise is None or (vise.get('jaw_interface') or '').strip().lower() == iface
            normal.isVisible = fits
            rev.isVisible = fits and self.info['reversible']
        self.inputs.itemById('default_mount').isVisible = kind == jm.KIND_FIXTURE
        problems = self._problems()
        notes = []
        if kind == jm.KIND_VISE:
            notes.append('Positions found: ' + (', '.join(self.info['positions']) or 'none'))
        if kind == jm.KIND_CHUCK:
            notes.append('Main jaw positions: ' + (', '.join(self.info['chuck_positions']) or 'none'))
        if kind == jm.KIND_HARD_JAW:
            notes.append('Reversible: ' + ('yes' if self.info['reversible'] else 'no - add FM_GripRev'))
        if kind in (jm.KIND_HARD_JAW, jm.KIND_SOFT_JAW):
            notes.append('Grips: ' + ', '.join(jm.jaw_grips(self.info['mount_points'])))
        if kind == jm.KIND_PLATE:
            notes.append('Positions: ' + (', '.join('{} ({})'.format(p, '/'.join(pats))
                                                     for p, pats in self.info['plate_positions'].items()) or 'none'))
        if kind in (jm.KIND_VISE, jm.KIND_CHUCK, jm.KIND_FIXTURE):
            notes.append('Stud patterns: ' + (', '.join(self.info['stud_patterns'])
                                               or 'none (add FM_ZP_52 / FM_ZP_96 to mount on plates)'))
        self.inputs.itemById('problems').text = '\n'.join(problems + notes) or 'OK'

    def on_input_changed(self, args):
        if args.input.id in ('kind', 'iface', 'opening', 'jaw_counts', 'lock_loose') or args.input.id.startswith(('vr', 'dt_')):
            self._refresh()

    def on_validate(self, args):
        return self.info is not None and not self._problems()

    def _ranges(self):
        """clamp_range_cm from the range rows: the "any vise" ranges at the top, the rest under
        by_vise by vise URN (with the vise's name, for the library details). None when empty.
        Rows hidden because the vise's jaw interface doesn't match are dropped."""
        out, by_vise = {}, {}
        for vise, *pair in self.range_rows:
            got = {}
            for key, inp in zip(('normal', 'reversed'), pair):
                rng = jm.parse_clamp_range(inp.value) if inp.isVisible else None
                if rng:
                    got[key] = rng
            if got and vise:
                by_vise[vise['urn']] = dict(got, name=vise['name'])
            elif got:
                out.update(got)
        if by_vise:
            out['by_vise'] = by_vise
        return out or None

    def _dovetail(self):
        if not self._is_dovetail():
            return None
        return {key: round(self.inputs.itemById('dt_' + key).value * 10.0, 4) for key, _, _ in dm.FIXTURE_KEYS}

    def on_execute(self, args):
        if not self.info:
            return
        inp = self.inputs
        fixed = []
        if self.info['loose'] and inp.itemById('lock_loose').value:
            fixed = ops.lock_loose_components(self.info['loose'])
            # The save adds one version; Fusion's DataFile still reports the old number for a while.
            self.info['version'] += 1
        kind = self._kind()
        jaw_kind = kind in (jm.KIND_HARD_JAW, jm.KIND_SOFT_JAW)
        extra = {
            'kind': kind,
            'jaw_interface': (inp.itemById('iface').value.strip()
                              if kind not in (jm.KIND_FIXTURE, jm.KIND_PLATE) else None),
            'plate_positions': self.info['plate_positions'] if kind == jm.KIND_PLATE else None,
            'stud_patterns': ((self.info['stud_patterns'] or None)
                              if kind in (jm.KIND_VISE, jm.KIND_CHUCK, jm.KIND_FIXTURE) else None),
            'clamping': dict(CLAMPINGS)[_selected_text(inp.itemById('clamping'))] if kind == jm.KIND_VISE else None,
            'positions': (self.info['positions'] if kind == jm.KIND_VISE
                          else self.info['chuck_positions'] if kind == jm.KIND_CHUCK else None),
            'jaw_counts': (jm.parse_jaw_counts(inp.itemById('jaw_counts').value)
                           if kind == jm.KIND_CHUCK else None),
            'reversible': self.info['reversible'] if kind == jm.KIND_HARD_JAW else None,
            'cut_opening_cm': inp.itemById('opening').value if kind == jm.KIND_SOFT_JAW else None,
            'clamp_range_cm': self._ranges() if kind == jm.KIND_HARD_JAW else None,
            'dovetail': self._dovetail(),
        }
        metadata = {'mount_heights_cm': self.info['heights_cm'], 'roles': self.info['roles']}
        if jaw_kind:
            metadata['grip_local_cm'] = self.info.get('grip_local_cm', {})
        entry = self.lib.upsert(
            self.info['urn'],
            name=inp.itemById('name').value,
            category=inp.itemById('category').value,
            notes=inp.itemById('notes').text,
            mount_points=self.info['mount_points'],
            default_mount=_selected_text(inp.itemById('default_mount')) if kind == jm.KIND_FIXTURE else '',
            metadata=metadata,
            source={'project': self.info['project'], 'file_name': self.info['name'],
                    'version_at_register': self.info['version']},
            extra=extra)
        self.lib.save()
        _show(fixed + ['Saved "{}" ({}) to\n{}'.format(entry['name'], _selected_text(inp.itemById('kind')), self.lib.path)])


# ------------------------------------------------------------------ Rig

_LOC = ('Faces', 'Edges', 'Vertices', 'SketchPoints', 'ConstructionPoints')
_K = jm
_DOVETAIL = 'dovetail_fixture'      # Rig only: a fixture whose mount point and sizes are measured
# id, label, prompt, kinds, required, max picks (several are averaged, or read as hole patterns)
RIG_PICKS = [
    ('pmount', 'Bottom (sits on machine)', 'The underside face, or the locating bore it sits on',
     (_K.KIND_PLATE,), True, 1),
    ('wcs', 'Top face', 'The plate\'s top face (its center is FM_WCS)', (_K.KIND_PLATE,), True, 1),
    ('receivers', 'Receiver holes', 'Every receiver hole\'s top edge, 4 per position (52 or 96 mm square)',
     (_K.KIND_PLATE,), True, 64),
    ('center', 'Center', 'Top center between the jaws / on the chuck axis: a face, edge or point',
     (_K.KIND_VISE, _K.KIND_CHUCK), True, 1),
    ('seat1', 'Jaw 1 mount', 'Where jaw 1 bolts on: a face or point, or both screw holes (averaged)',
     (_K.KIND_VISE, _K.KIND_CHUCK), True, 4),
    ('seat2', 'Jaw 2 mount', 'Where jaw 2 bolts on, the same way as jaw 1', (_K.KIND_VISE,), True, 4),
    ('base_top', 'Base top (optional)', 'The top of the vise body the jaws rest on', (_K.KIND_VISE,), False, 1),
    ('fmount', 'Stock mount point', 'Where the bottom center of the stock sits (becomes FM_Mount)',
     (_K.KIND_FIXTURE,), True, 1),
    ('studs', 'Stud holes (optional)', 'The 4 stud holes of each 52 / 96 mm pattern underneath',
     (_K.KIND_VISE, _K.KIND_CHUCK, _K.KIND_FIXTURE, _DOVETAIL), False, 32),
    ('bolt', 'Mounting point', 'Where the jaw bolts on: both screw holes (averaged), or a face / point',
     (_K.KIND_HARD_JAW, _K.KIND_SOFT_JAW), True, 4),
    ('grip', 'Clamping edge', 'The edge (or face) that grips the part', (_K.KIND_HARD_JAW, _K.KIND_SOFT_JAW),
     True, 1),
    ('grip_rev', 'Reversed edge (optional)', 'The clamping edge used when the jaw is reversed',
     (_K.KIND_HARD_JAW,), False, 1),
    ('grip2', 'Step 1 edge (optional)', 'Chuck jaws with steps: the grip edge of step 1 (FM_Grip2)',
     (_K.KIND_HARD_JAW,), False, 1),
    ('grip_rev2', 'Step 1 reversed (optional)', 'Step 1 grip edge with the jaw reversed (FM_GripRev2)',
     (_K.KIND_HARD_JAW,), False, 1),
    ('grip3', 'Step 2 edge (optional)', 'The grip edge of step 2 (FM_Grip3)', (_K.KIND_HARD_JAW,), False, 1),
    ('grip_rev3', 'Step 2 reversed (optional)', 'Step 2 grip edge with the jaw reversed (FM_GripRev3)',
     (_K.KIND_HARD_JAW,), False, 1),
]
_PICK_KEY = {'pmount': 'mount', 'fmount': 'mount'}
_POINTS = ('receivers', 'studs')            # kept as lists; others are averaged to one point
# Dovetail fixture: id, label, prompt, selection filters, fewest, most
DOVETAIL_PICKS = [
    ('dtop', 'Top face', 'The flat top the stock sits on (any one of its pieces)', ('PlanarFaces',), 1, 1),
    ('dflanks', 'Dovetail flanks', 'The two angled faces that hold the dovetail: one fixed, one on the clamp',
     ('PlanarFaces',), 2, 2),
    ('dpin', 'Pin hole (optional)', 'The alignment pin\'s hole, or the pin itself. FM_Mount\'s X points at it',
     ('CylindricalFaces', 'CircularEdges'), 0, 1),
]


class RigCommand(BaseCommand):
    cmd_id = 'FM_Rig'
    name = 'Rig Fixture'
    tooltip = ('Click faces, edges and holes on a vendor model to create its FM_ joint origins '
               '(works on models drawn Y-up too). Then Register it.')
    icon = 'rig'

    def on_create(self, cmd, inputs):
        cmd.setDialogMinimumSize(380, 420)
        _dropdown(inputs, 'kind', 'Type', [jm.KIND_LABELS[k] for k in jm.KINDS] + [DOVETAIL_LABEL],
                  jm.KIND_LABELS[jm.KIND_VISE])
        up = inputs.addSelectionInput('up', 'Up (top face)', 'A flat face that faces up as the fixture sits')
        up.addSelectionFilter('PlanarFaces')
        up.addSelectionFilter('ConstructionPlanes')
        up.setSelectionLimits(0, 1)
        xd = inputs.addSelectionInput('xdir', 'X along', 'A straight edge along the fixture\'s X (jaw travel '
                                      'on a vise)')
        for f in ('LinearEdges', 'SketchLines', 'ConstructionLines', 'PlanarFaces'):
            xd.addSelectionFilter(f)
        xd.setSelectionLimits(0, 1)
        inputs.addBoolValueInput('flip_x', 'Flip X', True, '', False)
        for pid, label, prompt, kinds, required, most in RIG_PICKS:
            si = inputs.addSelectionInput(pid, label, prompt)
            for f in _LOC:
                si.addSelectionFilter(f)
            si.setSelectionLimits(0, most)
            si.tooltip = prompt
        for pid, label, prompt, filters, _, most in DOVETAIL_PICKS:
            si = inputs.addSelectionInput(pid, label, prompt)
            for f in filters:
                si.addSelectionFilter(f)
            si.setSelectionLimits(0, most)
            si.tooltip = prompt
        for key, _, label in dm.FIXTURE_KEYS:
            v = inputs.addValueInput('rdt_' + key, label, 'mm',
                                     adsk.core.ValueInput.createByReal(dm.FIXTURE_DEFAULTS[key] / 10.0))
            v.tooltip = ('The height isn\'t measured: enter the dovetail\'s height above the top face.'
                         if key == 'height_mm' else 'Filled in from your picks. Change it if the real fixture differs.')
        inputs.addTextBoxCommandInput('rig_help', '', '', 5, True)
        self._refresh()

    def _kind(self):
        label = _selected_text(self.inputs.itemById('kind'))
        if label == DOVETAIL_LABEL:
            return _DOVETAIL
        return next((k for k, l in jm.KIND_LABELS.items() if l == label), jm.KIND_FIXTURE)

    def _measure(self):
        pin = self._ents('dpin')
        return rig_ops.measure_dovetail(self._ents('dtop')[0], self._ents('dflanks'), pin[0] if pin else None,
                                        self._ents('studs'))

    def _show_dovetail(self):
        """Fill the sizes from the picks and say what was measured, or what's wrong with them."""
        text = ('Makes FM_Mount and FM_ZP_<pattern>, and measures the sizes Register needs. Pick the top face '
                'and the two flanks.')
        self.problem = None
        if self._ents('dtop') and len(self._ents('dflanks')) == 2:
            try:
                m, _ = self._measure()
                for key in ('width_mm', 'land_mm', 'pin_offset_mm'):
                    if m[key] is not None:
                        self.inputs.itemById('rdt_' + key).value = round(m[key] / 10.0, 5)
                text = 'Measured: throat {:.3f} mm, land {:.2f} mm, flanks {:.1f} deg, {}.'.format(
                    m['width_mm'], m['land_mm'], m['angle_deg'],
                    'no pin picked (check the pin offset and which way X points)' if m['pin_offset_mm'] is None
                    else 'pin {:.3f} mm from center'.format(m['pin_offset_mm']))
                text = '\n'.join([text] + m['notes'])
            except (rig_ops.rm.RigError, ops.FixtureError) as ex:
                self.problem = text = str(ex)
        self.inputs.itemById('rig_help').text = text

    def _refresh(self):
        kind = self._kind()
        dovetail = kind == _DOVETAIL
        for iid in ('up', 'xdir'):
            self.inputs.itemById(iid).isVisible = not dovetail      # the faces give both
        for pid, _, _, _, _, _ in DOVETAIL_PICKS:
            self.inputs.itemById(pid).isVisible = dovetail
        for key, _, _ in dm.FIXTURE_KEYS:
            self.inputs.itemById('rdt_' + key).isVisible = dovetail
        for pid, _, _, kinds, _, _ in RIG_PICKS:
            self.inputs.itemById(pid).isVisible = kind in kinds
        if dovetail:
            self._show_dovetail()
            return
        help_text = {
            jm.KIND_PLATE: 'Makes FM_PlateMount, FM_WCS and FM_ZP_<position>_<52|96> from the hole squares.',
            jm.KIND_VISE: 'Makes FM_Center, FM_JawSeat_A1/A2 (X toward the center), FM_BaseTop and FM_ZP_<pattern>.',
            jm.KIND_CHUCK: 'Makes FM_Center, FM_JawSeat_A1 (X toward the axis) and FM_ZP_<pattern>.',
            jm.KIND_HARD_JAW: 'Makes FM_Bolt, FM_Grip, FM_GripRev (and step grips), X from the bolt toward the clamping edge.',
            jm.KIND_SOFT_JAW: 'Makes FM_Bolt and FM_Grip, X from the bolt toward the clamping edge.',
            jm.KIND_FIXTURE: 'Makes FM_Mount and FM_ZP_<pattern>.',
        }[kind]
        self.inputs.itemById('rig_help').text = help_text + ' Existing ones with these names are replaced.'

    def on_input_changed(self, args):
        if args.input.id == 'kind':
            self._refresh()
        elif self._kind() == _DOVETAIL and args.input.id in ('dtop', 'dflanks', 'dpin', 'studs'):
            self._show_dovetail()

    def _ents(self, pid):
        si = self.inputs.itemById(pid)
        return [si.selection(i).entity for i in range(si.selectionCount)]

    def on_validate(self, args):
        kind = self._kind()
        if kind == _DOVETAIL:
            return getattr(self, 'problem', None) is None and all(
                len(self._ents(pid)) >= fewest for pid, _, _, _, fewest, _ in DOVETAIL_PICKS)
        if not self._ents('up') or not self._ents('xdir'):
            return False
        return all(self._ents(pid) for pid, _, _, kinds, required, _ in RIG_PICKS if kind in kinds and required)

    def on_execute(self, args):
        kind = self._kind()
        if kind == _DOVETAIL:
            self._rig_dovetail()
            return
        x = rig_ops.direction(self._ents('xdir')[0])
        if self.inputs.itemById('flip_x').value:
            x = tuple(-v for v in x)
        picks = {'up': rig_ops.up_direction(self._ents('up')[0]), 'x': x}
        for pid, _, _, kinds, _, _ in RIG_PICKS:
            ents = self._ents(pid) if kind in kinds else []
            if not ents:
                continue
            if pid in _POINTS:
                # Holes: where they open onto the seating face, whichever part of the hole was picked.
                out = picks['up'] if pid == 'receivers' else tuple(-v for v in picks['up'])
                points = [rig_ops.hole_location(e, out) for e in ents]
            else:
                points = [rig_ops.location(e) for e in ents]
            picks[_PICK_KEY.get(pid, pid)] = points if pid in _POINTS else rig_ops.rm.mean(points)
        _show(rig_ops.rig(kind, picks), 'Rig Fixture')

    def _rig_dovetail(self):
        m, studs = self._measure()
        x = tuple(-v for v in m['x']) if self.inputs.itemById('flip_x').value else m['x']
        sizes = {key: round(self.inputs.itemById('rdt_' + key).value * 10.0, 4) for key, _, _ in dm.FIXTURE_KEYS}
        msgs = rig_ops.rig(jm.KIND_FIXTURE, {'up': m['up'], 'x': x, 'mount': m['mount'], 'studs': studs})
        rig_ops.save_dovetail(ops.active_design()[1], sizes)
        msgs.append('Dovetail sizes kept for Register: ' + ', '.join(
            '{} {:g} mm'.format(label.lower(), sizes[key]) for key, _, label in dm.FIXTURE_KEYS) + '.')
        _show(msgs + m['notes'], 'Rig Fixture')


# ------------------------------------------------------------------ Orient Part

FACE_MODES = [('Picked face sits down on the jaws', om.SITS_DOWN),
              ('Picked face points up at the spindle', om.FACES_UP)]


ORIENT_FACE, ORIENT_AXES = 'A flat face', 'Round sections / axes'
AXIS_ROLES = [('Runs along X', om.ALONG_X), ('Runs along Y', om.ALONG_Y), ('Points up (Z)', om.UP)]
FACE_INPUTS = ('face', 'mode', 'edge')
AXIS_INPUTS = ('axis1', 'role1', 'axis2', 'role2')


class OrientPartCommand(BaseCommand):
    cmd_id = 'FM_OrientPart'
    name = 'Orient Part'
    tooltip = ('Turn the part in Model Component by picking the face that sits down (or faces up) and '
               'the edge that runs along X, or round sections and which way each one runs. Its bottom center goes on FM_Part; optionally sizes the stock.')
    icon = 'orient'

    def on_create(self, cmd, inputs):
        self.turns, self.flip, self.problem = 0, False, None
        try:
            _, self.design = ops.active_design()
            self.lib = _load_library()
            orient_ops.find_part(self.design)
        except ops.FixtureError as ex:
            inputs.addTextBoxCommandInput('err', '', str(ex), 4, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        cmd.setDialogMinimumSize(380, 300)
        cmd.okButtonText = 'Place part'
        by = _dropdown(inputs, 'by', 'Orient by', [ORIENT_FACE, ORIENT_AXES])
        by.tooltip = 'Use Round sections / axes when the part has no flat face towards the top or bottom.'
        face = inputs.addSelectionInput('face', 'Face', 'A flat face on the part')
        face.addSelectionFilter('PlanarFaces')
        face.setSelectionLimits(1, 1)
        _dropdown(inputs, 'mode', 'Face is', [l for l, _ in FACE_MODES])
        edge = inputs.addSelectionInput('edge', 'X along', 'A straight edge that should run along the stock\'s X '
                                        '(optional: the face\'s longest edge). Leave it empty on a round part')
        for f in ('LinearEdges', 'SketchLines', 'ConstructionLines'):
            edge.addSelectionFilter(f)
        edge.setSelectionLimits(0, 1)
        on_part = ('CylindricalFaces', 'ConicalFaces', 'CircularEdges', 'PlanarFaces')
        for n, label, tip, extra in (
                (1, 'First axis', 'A round face, circular edge or side face on the part; this one is held exactly', ()),
                (2, 'Second axis', 'Another round face, or an edge, flat face, sketch line or construction axis '
                 '(optional: the part\'s own axes)', ('LinearEdges', 'SketchLines', 'ConstructionLines'))):
            axis = inputs.addSelectionInput('axis{}'.format(n), label, tip)
            for f in on_part + extra:
                axis.addSelectionFilter(f)
            axis.setSelectionLimits(0, 1)
            _dropdown(inputs, 'role{}'.format(n), label + ' is', [l for l, _ in AXIS_ROLES], AXIS_ROLES[n - 1][0])
        for input_id, label in (('turn_left', 'Turn left 90'), ('turn_right', 'Turn right 90'), ('flip', 'Flip over')):
            inputs.addBoolValueInput(input_id, label, False, os.path.join(ICON_DIR, 'orient'), False)
        size = inputs.addBoolValueInput('size_stock', 'Size the stock too', True, '', True)
        size.tooltip = 'Run Size Stock with your saved allowances after placing the part.'
        off = inputs.addBoolValueInput('dovetail_off', 'Turn off dovetail stock', True, '', True)
        off.tooltip = ('This job has dovetail stock switched on. Ticked, it is switched off so the stock is a plain '
                       'box or round bar. To use a dovetail, run Size Stock with Stock shape = Dovetail.')
        off.isVisible = self._dovetail()
        inputs.addTextBoxCommandInput('result', 'Result', 'Pick a face on the part.', 5, True)
        self._show_inputs(inputs)

    def _by_axes(self, inputs=None):
        return _selected_text((inputs or self.inputs).itemById('by')) == ORIENT_AXES

    def _show_inputs(self, inputs):
        by_axes = self._by_axes(inputs)
        # A hidden selection input must not ask for a pick.
        inputs.itemById('face').setSelectionLimits(0 if by_axes else 1, 1)
        inputs.itemById('axis1').setSelectionLimits(1 if by_axes else 0, 1)
        for ids, shown in ((FACE_INPUTS, not by_axes), (AXIS_INPUTS, by_axes)):
            for i in ids:
                inputs.itemById(i).isVisible = shown

    def _main_pick(self):
        """The input whose pick holds the part."""
        return self.inputs.itemById('axis1' if self._by_axes() else 'face')

    def _plan(self):
        if self._by_axes():
            first, second = self.inputs.itemById('axis1'), self.inputs.itemById('axis2')
            if not first.selectionCount:
                return None
            roles = dict(AXIS_ROLES)
            return orient_ops.plan_axes(
                self.design, first.selection(0).entity, roles[_selected_text(self.inputs.itemById('role1'))],
                second.selection(0).entity if second.selectionCount else None,
                roles[_selected_text(self.inputs.itemById('role2'))], self.turns, self.flip)
        sel = self.inputs.itemById('face')
        if not sel.selectionCount:
            return None
        edge = self.inputs.itemById('edge')
        mode = dict(FACE_MODES)[_selected_text(self.inputs.itemById('mode'))]
        return orient_ops.plan(self.design, sel.selection(0).entity,
                               edge.selection(0).entity if edge.selectionCount else None,
                               mode, self.turns, self.flip)

    def _stock_lines(self):
        if not self.inputs.itemById('size_stock').value:
            return []
        if self._dovetail():
            return ['Stock: not resized (dovetail stock is on)']
        try:
            _, result = stock_ops.plan(self.lib.stock_rule())
        except ops.FixtureError as ex:
            return ['Stock: ' + str(ex)]
        um = self.design.unitsManager
        return sm.describe(result, lambda cm: um.formatInternalValue(cm, um.defaultLengthUnits, True))[:1]

    def on_input_changed(self, args):
        if self.design is None:
            return
        i = args.input.id
        if i == 'turn_left':
            self.turns += 1
        elif i == 'turn_right':
            self.turns -= 1
        elif i == 'flip':
            self.flip = not self.flip
        elif i == 'by':
            self.turns, self.flip = 0, False
            for old in ('face', 'edge', 'axis1', 'axis2'):
                self.inputs.itemById(old).clearSelection()
            self._show_inputs(self.inputs)
            self._main_pick().hasFocus = True
        prompt = 'Pick a round section on the part.' if self._by_axes() else 'Pick a face on the part.'
        try:
            result = self._plan()
            self.problem = None
            text = prompt if result is None else om.describe(result['size'])
            if result is not None:
                text += '\nTurned {} deg{}'.format((self.turns % 4) * 90, ', flipped' if self.flip else '')
                if result.get('round_face'):
                    text += '\nRound face: X is the part\'s own axis. No X edge needed.'
                if result.get('off_square', 0.0) > 0.01:
                    text += '\nThe axes are {:.2f} deg off square: the first one is held exactly.'.format(
                        result['off_square'])
        except ops.FixtureError as ex:
            self.problem, text = str(ex), str(ex)
        self.inputs.itemById('result').text = text

    def on_validate(self, args):
        return self.design is not None and self.problem is None and self._main_pick().selectionCount == 1

    def _do(self):
        result = self._plan()
        msgs = orient_ops.place(self.design, result, self._main_pick().selection(0).entity)
        if self.inputs.itemById('dovetail_off').value and self._dovetail():
            msgs.extend(dovetail_ops.switch_off(self.design))
        if self.inputs.itemById('size_stock').value:
            if self._dovetail():
                msgs.append('Stock not resized: this job uses dovetail stock. Run Size Stock with '
                            'Stock shape = Dovetail.')
            else:
                _, size = stock_ops.plan(self.lib.stock_rule())
                msgs.extend(stock_ops.write(self.design, size))
        return msgs

    def _dovetail(self):
        try:
            return dovetail_ops.is_built(self.design)
        except ops.FixtureError:
            return False

    def on_preview(self, args):
        self._do()
        lines = self._stock_lines() if self.inputs.itemById('size_stock').value else []
        if lines:
            box = self.inputs.itemById('result')
            box.text = box.text.split('\nStock')[0] + '\n' + lines[0]
        args.isValidResult = False

    def on_execute(self, args):
        _show(self._do(), 'Orient Part')


# ------------------------------------------------------------------ Add Stud Pattern

STUD_PATTERNS = [('52 mm (M8)', '52'), ('96 mm (M10)', '96')]
# (field, label, unit) for the hole spec inputs; 'thread' is text.
STUD_FIELDS = [('cbore_dia', 'Counterbore diameter', 'mm'), ('cbore_depth', 'Counterbore depth', 'mm'),
               ('thread', 'Thread', None), ('tap_dia', 'Tap drill', 'mm'),
               ('thread_depth', 'Thread depth', 'mm'), ('hole_depth', 'Hole depth', 'mm'),
               ('tip_angle', 'Drill point', 'deg'), ('chamfer', 'Chamfer (45 deg)', 'mm'),
               ('thread_chamfer_dia', 'Thread chamfer dia', 'mm')]


class StudPatternCommand(BaseCommand):
    cmd_id = 'FM_StudPattern'
    name = 'Add Stud Pattern'
    tooltip = ('Cut four zero-point stud holes (52 or 96 mm square) into a flat face, and add the '
               'matching FM_ZP joint origin for Register.')
    icon = 'studs'

    def on_create(self, cmd, inputs):
        self.problem = None
        try:
            _, self.design = ops.active_design()
            self.lib = _load_library()
        except ops.FixtureError as ex:
            inputs.addTextBoxCommandInput('err', '', str(ex), 4, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        if self.design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
            inputs.addTextBoxCommandInput('err', '', 'Add Stud Pattern needs design history (a parametric design).', 2, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        cmd.setDialogMinimumSize(380, 400)
        cmd.okButtonText = 'Cut holes'
        face = inputs.addSelectionInput('face', 'Face', 'The flat face the studs go into (a fixture\'s underside, or the stock\'s bottom)')
        face.addSelectionFilter('PlanarFaces')
        face.setSelectionLimits(1, 1)
        _dropdown(inputs, 'pattern', 'Pattern', [l for l, _ in STUD_PATTERNS])
        center = inputs.addSelectionInput('center', 'Center', 'Pattern center (optional: the middle of the face)')
        for f in ('Vertices', 'SketchPoints', 'ConstructionPoints', 'CircularEdges'):
            center.addSelectionFilter(f)
        center.setSelectionLimits(0, 1)
        edge = inputs.addSelectionInput('xedge', 'X along', 'An edge the pattern\'s sides run along (optional: the file\'s X)')
        for f in ('LinearEdges', 'SketchLines', 'ConstructionLines'):
            edge.addSelectionFilter(f)
        edge.setSelectionLimits(0, 1)
        rot = inputs.addValueInput('rotation', 'Rotation', 'deg', adsk.core.ValueInput.createByString('0 deg'))
        rot.tooltip = ('Turns the square about its center, counter-clockwise looking at the face (e.g. 45 deg '
                       'for a diamond). Added to the X along direction.')
        jo = inputs.addBoolValueInput('origin', 'Add FM_ZP joint origin', True, '', True)
        jo.tooltip = 'FM_ZP_52 / FM_ZP_96 at the pattern center, Z into the part, for Register and Apply.'
        grp = inputs.addGroupCommandInput('spec', 'Hole spec (depths from the face)')
        grp.isExpanded = False
        for fid, label, unit in STUD_FIELDS:
            if unit is None:
                grp.children.addStringValueInput('s_' + fid, label, '')
            else:
                grp.children.addValueInput('s_' + fid, label, unit, adsk.core.ValueInput.createByString('0 ' + unit))
        inputs.addBoolValueInput('save_spec', 'Save spec as default', True, '', False)
        inputs.addTextBoxCommandInput('result', 'Result', 'Pick the face.', 3, True)
        self._load_spec()

    def _pattern(self):
        return dict(STUD_PATTERNS)[_selected_text(self.inputs.itemById('pattern'))]

    def _load_spec(self):
        spec = st.spec_from(self.lib.stud_spec(), self._pattern())
        for fid, _, unit in STUD_FIELDS:
            inp = self.inputs.itemById('s_' + fid)
            if unit is None:
                inp.value = spec[fid]
            elif unit == 'deg':
                inp.expression = '{:g} deg'.format(spec[fid])
            else:
                inp.expression = '{:g} mm'.format(spec[fid])

    def _spec(self):
        out = {}
        for fid, _, unit in STUD_FIELDS:
            inp = self.inputs.itemById('s_' + fid)
            if unit is None:
                out[fid] = inp.value.strip()
            elif unit == 'deg':
                out[fid] = math.degrees(inp.value)
            else:
                out[fid] = inp.value * 10.0
        return out

    def _ent(self, input_id):
        """The picked entity. After a preview has cut into the face Fusion can hand back an empty
        pick, so keep each pick's entity token and look it up again when that happens."""
        tokens = self.__dict__.setdefault('_tokens', {})
        inp = self.inputs.itemById(input_id)
        if not inp.selectionCount:
            tokens.pop(input_id, None)
            return None
        ent = inp.selection(0).entity
        if ent is not None and getattr(ent, 'isValid', True):
            try:
                tokens[input_id] = ent.entityToken
            except Exception:
                pass
            return ent
        tok = tokens.get(input_id)
        found = self.design.findEntityByToken(tok) if tok else []
        if not found:
            raise ops.FixtureError('The {} pick was lost. Pick it again.'.format(
                {'face': 'face', 'center': 'center', 'xedge': 'X edge'}[input_id]))
        return found[0]

    def _plan(self):
        face = self._ent('face')
        if face is None:
            return None
        return stud_ops.plan(face, self._ent('center'), self._ent('xedge'), self._pattern(),
                             math.degrees(self.inputs.itemById('rotation').value))

    def on_input_changed(self, args):
        if self.design is None:
            return
        if args.input.id == 'pattern':
            self._load_spec()
        spec = self._spec()
        problems = st.check(spec) if all(isinstance(v, float) for k, v in spec.items() if k != 'thread') else []
        if not spec['thread']:
            problems.append('Enter the thread, e.g. M8x1.25.')
        try:
            result = self._plan()
        except ops.FixtureError as ex:
            problems.append(str(ex))
            result = None
        self.problem = '\n'.join(problems) or None
        text = self.problem or (st.describe(spec, self._pattern()) if result else 'Pick the face.')
        self.inputs.itemById('result').text = text

    def on_validate(self, args):
        return self.design is not None and self.problem is None and self.inputs.itemById('face').selectionCount == 1

    def _do(self):
        return stud_ops.cut(self._ent('face'), self._plan(), self._pattern(), self._spec(),
                            self.inputs.itemById('origin').value)

    def on_preview(self, args):
        self._do()
        args.isValidResult = False

    def on_execute(self, args):
        msgs = self._do()
        if self.inputs.itemById('save_spec').value:
            self.lib.save_stud_spec(self._pattern(), self._spec())
            msgs.append('Saved this hole spec as the default for the {} mm pattern.'.format(self._pattern()))
        _show(msgs, 'Add Stud Pattern')


# ------------------------------------------------------------------ Soft jaw pocket

class SoftJawPocketCommand(BaseCommand):
    cmd_id = 'FM_SoftJawPocket'
    name = 'Cut Soft Jaw Pocket'
    tooltip = ('Cut the part\'s outline into a station\'s soft jaws: grip depth, clearance across and along the '
               'jaws, corner reliefs for the end mill, and reliefs for features below the floor.')
    icon = 'softjaw'

    def on_create(self, cmd, inputs):
        self.problem = None
        self.ctx = None
        try:
            _, self.design = ops.active_design()
            self.lib = _load_library()
            stations = softjaw_ops.soft_stations(self.design)
            if not stations:
                raise ops.FixtureError('No station has soft jaws. Apply a soft jaw blank on OP2 (or another '
                                       'station) first.')
        except ops.FixtureError as ex:
            inputs.addTextBoxCommandInput('err', '', str(ex), 4, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        if self.design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
            inputs.addTextBoxCommandInput('err', '', 'Cut Soft Jaw Pocket needs design history (a parametric design).',
                                          2, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        cmd.setDialogMinimumSize(400, 420)
        cmd.okButtonText = 'Cut pocket'
        rule = sjm.rule_from(self.lib.soft_jaw_rule())
        units = self.design.unitsManager.defaultLengthUnits
        _dropdown(inputs, 'station', 'Station', stations, 'OP2' if 'OP2' in stations else stations[0])
        face = inputs.addSelectionInput('rest', 'Resting face',
                                        'The part face that sits on the pocket floor (optional: its largest face '
                                        'facing the jaws)')
        face.addSelectionFilter('PlanarFaces')
        face.setSelectionLimits(0, 1)
        V = lambda parent, i, label, unit, cm, tip: setattr(parent.addValueInput(
            i, label, unit, adsk.core.ValueInput.createByReal(cm)), 'tooltip', tip)
        V(inputs, 'grip', 'Grip depth', units, rule['grip_cm'],
          'Pocket floor below the jaw tops. The station\'s stack slides so the resting face sits on the floor.')
        V(inputs, 'clear_closing', 'Clearance across jaws', units, rule['clear_closing_cm'],
          'Added each side in the vise\'s closing direction (0 = line to line).')
        V(inputs, 'clear_along', 'Clearance along jaws', units, rule['clear_along_cm'],
          'Added each side along the jaws.')
        V(inputs, 'tool', 'End mill', 'in', rule['tool_cm'],
          'The end mill that profiles the pocket; the corner reliefs are sized for it (0 = no reliefs). '
          'Type "6 mm" for metric.')
        V(inputs, 'overlap', 'Relief overlap', units, rule['overlap_cm'],
          'The drilled corner relief reaches this far past the corner and past where the end mill meets each '
          'wall, so the mill never runs into the corner.')
        grp = inputs.addGroupCommandInput('below', 'Below the floor')
        grp.isExpanded = False
        grp.children.addBoolValueInput('boss', 'Relieve features below the floor', True, '', rule['boss']).tooltip = (
            'Bosses or other features of the part that reach below the resting face get their own deeper pockets.')
        V(grp.children, 'boss_clear', 'Clearance', units, rule['boss_clear_cm'], 'Added around those features.')
        V(grp.children, 'boss_extra', 'Extra depth', units, rule['boss_extra_cm'], 'Cut this much below them.')
        inputs.addTextBoxCommandInput('result', 'Result', '', 6, True)
        inputs.addBoolValueInput('save_rule', 'Save as default', True, '', False).tooltip = (
            'Use these clearances and tools the next time (the grip depth starts from where the part sits).')
        self._measure(set_grip=True)

    def _station(self):
        return _selected_text(self.inputs.itemById('station'))

    def _rest(self):
        inp = self.inputs.itemById('rest')
        if not inp.selectionCount:
            self._rest_cache = None
        elif inp.selection(0).entity is not None and inp.selection(0).entity.isValid:
            self._rest_cache = softjaw_ops.rest_of(inp.selection(0).entity)
        return getattr(self, '_rest_cache', None)

    def _rule(self):
        v = lambda i: self.inputs.itemById(i).value
        return {'grip_cm': v('grip'), 'clear_closing_cm': v('clear_closing'), 'clear_along_cm': v('clear_along'),
                'tool_cm': v('tool'), 'overlap_cm': v('overlap'), 'boss': v('boss'), 'boss_clear_cm': v('boss_clear'),
                'boss_extra_cm': v('boss_extra')}

    def _measure(self, set_grip=False):
        try:
            self.ctx = softjaw_ops.Context(self.design, self._station(), self._rest())
        except ops.FixtureError as ex:
            self.ctx = None
            self.problem = str(ex)
            self.inputs.itemById('result').text = self.problem
            return
        if set_grip:
            self.inputs.itemById('grip').value = self.ctx.grip_now
        self._refresh()

    def _refresh(self):
        if self.ctx is None:
            return
        rule = self._rule()
        problems = sjm.check(rule, self.ctx.jaw_top, self.ctx.part_hi)
        self.problem = '\n'.join(problems) or None
        if self.problem:
            self.inputs.itemById('result').text = self.problem
            return
        um = self.design.unitsManager
        fmt = lambda cm: um.formatInternalValue(cm, um.defaultLengthUnits, True)
        name = softjaw_ops.inset_param(self._station())
        p = self.design.userParameters.itemByName(name)
        old = p.value if p is not None else 0.0
        new = old + (rule['grip_cm'] - self.ctx.grip_now)
        corners, bands = softjaw_ops.plan_counts(self.ctx, rule)
        self.inputs.itemById('result').text = sjm.describe(rule, self.ctx.grip_now, name, old, new, corners, bands, fmt)

    def on_input_changed(self, args):
        if self.design is None:
            return
        if args.input.id in ('station', 'rest'):
            self._measure(set_grip=True)
        else:
            self._refresh()

    def on_validate(self, args):
        return self.design is not None and self.ctx is not None and self.problem is None

    def on_preview(self, args):
        softjaw_ops.cut(self.design, self._station(), self._rule(), self._rest())
        args.isValidResult = False

    def on_execute(self, args):
        rule = self._rule()
        msgs = softjaw_ops.cut(self.design, self._station(), rule, self._rest())
        if self.inputs.itemById('save_rule').value:
            self.lib.save_soft_jaw_rule(rule)
            msgs.append('Saved these settings as the default.')
        _show(msgs, 'Cut Soft Jaw Pocket')


# ------------------------------------------------------------------ Size Stock

SHAPES = [('Box', sm.SHAPE_BOX), ('Round bar', sm.SHAPE_ROUND), ('Dovetail', dm.SHAPE_DOVETAIL),
          ('Dovetail on round bar', dm.SHAPE_DOVETAIL_ROUND)]
# Dovetail fields: (input id, label, parameter it reads/writes, default cm, tooltip)
DOVETAIL_FIELDS = [
    ('dt_gap', 'Part to mounting surface', 'DovetailGap', 0.3,
     'Least stock between the part and the dovetail\'s mounting surface (land). Rounding the stock\'s '
     'length up adds to it.'),
    ('dt_height', 'Dovetail height', 'DovetailHeight', 0.25, 'Dovetail height above the mounting surface.'),
    ('dt_facing', 'Facing above dovetail', 'DovetailFacing', 0.05,
     'OP1 facing above the dovetail. Exact: the rounding extra goes under the dovetail instead.'),
    ('dt_land', 'Land width', 'DovetailLand', 2.4, 'Mounting surface width; Apply on OP2 sets it from the dovetail fixture.'),
]


class SizeStockCommand(BaseCommand):
    cmd_id = 'FM_SizeStock'
    name = 'Size Stock'
    tooltip = ('Work out StockX/Y/Z and PartLift from the part in Model Component: stock on each side, on '
               'top and underneath, rounded up to a size step. Writes plain values you can still edit.')
    icon = 'stock'

    def on_create(self, cmd, inputs):
        self.result = None
        self.radius = None
        try:
            self.lib = _load_library()
            _, self.design = ops.active_design()
            self.um = self.design.unitsManager
            stock_ops.check_params(self.design)
            self.lo, self.hi = stock_ops.measure(self.design)
        except ops.FixtureError as ex:
            inputs.addTextBoxCommandInput('err', '', str(ex), 4, True)
            cmd.isOKButtonVisible = False
            self.design = None
            return
        cmd.setDialogMinimumSize(380, 260)
        rule = sm.rule_from(self.lib.stock_rule())
        units = self.um.defaultLengthUnits
        V = lambda i, label, cm, tip: setattr(inputs.addValueInput(
            i, label, units, adsk.core.ValueInput.createByReal(cm)), 'tooltip', tip)
        V('side', 'Each side (X/Y)', rule['side_cm'], 'Stock left on every side of the part, at its widest.')
        V('top', 'On top (facing)', rule['top_cm'], 'Stock above the part, faced off in OP1.')
        V('bottom', 'Under the part', rule['bottom_cm'],
          'Stock below the part: what the OP1 jaws hold and OP2 faces off. Sets PartLift.')
        rnd = inputs.addValueInput('round', 'Round up to', 'in', adsk.core.ValueInput.createByReal(rule['round_cm']))
        rnd.tooltip = ('Round each size up to this step (in inches; type "3 mm" for metric). 0 = exact. '
                       'In Z the extra goes under the part, so the facing stays as set.')
        keep = inputs.addBoolValueInput('keep_lift', 'Keep PartLift', True, '', False)
        keep.tooltip = 'Leave PartLift as it is: "Under the part" is ignored and the Z rounding goes on top.'
        shape = stock_ops.current_shape(self.design)
        try:
            if dovetail_ops.is_built(self.design):
                shape = dm.SHAPE_DOVETAIL_ROUND if dovetail_ops.is_round(self.design) else dm.SHAPE_DOVETAIL
        except ops.FixtureError:
            pass
        _dropdown(inputs, 'shape', 'Stock shape', [l for l, _ in SHAPES],
                  next(l for l, v in SHAPES if v == shape))
        for iid, label, pname, default, tip in DOVETAIL_FIELDS:
            p = self.design.userParameters.itemByName(pname)
            V(iid, label, p.value if p is not None else default, tip)
        inputs.addTextBoxCommandInput('result', 'Result', '', 5, True)
        save = inputs.addBoolValueInput('save_rule', 'Save as default', True, '', False)
        save.tooltip = 'Use these allowances the next time Size Stock opens (saved with the library presets).'
        self._refresh()

    def _rule(self):
        val = lambda i: max(0.0, self.inputs.itemById(i).value)
        return {'side_cm': val('side'), 'top_cm': val('top'), 'bottom_cm': val('bottom'),
                'round_cm': val('round')}

    def _dims(self):
        v = lambda i: max(0.0, self.inputs.itemById(i).value)
        return {'gap': v('dt_gap'), 'height': v('dt_height'), 'facing': v('dt_facing'), 'land': v('dt_land')}

    def _refresh(self):
        shape = dict(SHAPES)[_selected_text(self.inputs.itemById('shape'))]
        units = self.um.defaultLengthUnits
        fmt = lambda cm: '{:g} {}'.format(round(self.um.convert(cm, 'cm', units), 3), units)
        dovetail = shape in dm.DOVETAIL_SHAPES
        round_bar = shape in (sm.SHAPE_ROUND, dm.SHAPE_DOVETAIL_ROUND)
        for iid, _, _, _, _ in DOVETAIL_FIELDS:
            self.inputs.itemById(iid).isVisible = dovetail
        self.inputs.itemById('keep_lift').isVisible = not dovetail
        try:
            keep = self.inputs.itemById('keep_lift').value and not dovetail
            self.inputs.itemById('bottom').isEnabled = not keep and not dovetail
            radius = None
            if round_bar:
                if getattr(self, 'radius', None) is None:
                    self.radius = stock_ops.measure_radius(self.design)
                radius = self.radius
            if dovetail:
                self.result = dm.size(self.lo, self.hi, self._rule(), self._dims(), round_bar=round_bar,
                                      radius=radius)
                text = '\n'.join(dm.describe(self.result, fmt))
            else:
                self.result = sm.size(self.lo, self.hi, self._rule(), shape, keep_lift=keep, radius=radius)
                text = '\n'.join(sm.describe(self.result, fmt))
        except sm.StockError as ex:
            self.result, text = None, str(ex)
        self.inputs.itemById('result').text = text

    def on_input_changed(self, args):
        if self.design is not None and args.input.id in ('side', 'top', 'bottom', 'round', 'shape', 'keep_lift',
                                                         'dt_gap', 'dt_height', 'dt_facing', 'dt_land'):
            self._refresh()

    def on_validate(self, args):
        return self.design is not None and self.result is not None

    def on_execute(self, args):
        shape = dict(SHAPES)[_selected_text(self.inputs.itemById('shape'))]
        msgs = stock_ops.set_shape(self.design, sm.SHAPE_ROUND if shape in (
            sm.SHAPE_ROUND, dm.SHAPE_DOVETAIL_ROUND) else sm.SHAPE_BOX)
        msgs += stock_ops.write(self.design, self.result)
        if isinstance(self.result, dm.DovetailSize):
            msgs += self._write_dovetail()
        else:
            msgs += dovetail_ops.switch_off(self.design)
        if self.inputs.itemById('save_rule').value:
            self.lib.save_stock_rule(self._rule())
            msgs.append('Saved these allowances as the default.')
        _show(msgs, 'Size Stock')


    def _write_dovetail(self):
        design, um = self.design, self.um
        msgs = dovetail_ops.ensure_params_msgs(design)
        values = {dovetail_ops.INSET_PARAM: self.result.inset}
        for iid, _, pname, _, _ in DOVETAIL_FIELDS:
            values[pname] = self.inputs.itemById(iid).value
        for pname, cm in values.items():
            p = design.userParameters.itemByName(pname)
            new = stock_ops._length_text(um, cm, p.unit)
            if p.expression != new:
                msgs.append('{}: {} -> {}'.format(pname, p.expression, new))
                p.expression = new
        problems = dm.check(self.result.size[0], self.result.size[1], dovetail_ops.values(design),
                            self.result.round_bar)
        if problems:
            # raised inside the command, so Fusion rolls back the sizes written above
            raise ops.FixtureError('Dovetail not built, nothing changed: ' + ' '.join(problems))
        msgs += dovetail_ops.build(design, self.result.round_bar)
        msgs += dovetail_ops.add_to_op1_model(ops.active_design()[0], design)
        return msgs


# ------------------------------------------------------------------ Library

ACTIONS = ['Close (save library path)', 'Open fixture design', 'Remove from library',
           'Verify all URNs', 'Remove preset', 'Save machine location from setup', 'Remove machine location']


class LibraryCommand(BaseCommand):
    cmd_id = 'FM_Library'
    name = 'Fixture Library'
    tooltip = 'Browse, open, verify or remove fixtures, and set the library file location.'
    icon = 'library'

    def on_create(self, cmd, inputs):
        cmd.setDialogMinimumSize(420, 360)
        inputs.addStringValueInput('libpath', 'Library file', library.library_path()).tooltip = (
            'This PC\'s library file. With sharing on, it is the offline copy of the shared library.')
        share = inputs.addBoolValueInput('share', 'Share in Fusion hub', True, '', hubsync.enabled())
        share.tooltip = ('Keep the library, presets, machine locations and defaults in the hub folder {}, shared by '
                         'every PC and person using Fixture Manager. Saves merge entry by entry.'.format(hubsync.where()))
        self._reload()
        inputs.addTextBoxCommandInput('hubstatus', '', hubsync.status() or 'Library on this PC only.', 2, True)
        _dropdown(inputs, 'fixture', 'Fixture', list(self.by_label.keys()) or ['(library empty)'])
        inputs.addTextBoxCommandInput('details', 'Details', '', 9, True)
        names = self.lib.preset_names() if self.lib else []
        _dropdown(inputs, 'preset', 'Preset', names or ['(no presets)'])
        locs = self.lib.location_names() if self.lib else []
        _dropdown(inputs, 'location', 'Machine location', locs or ['(no machine locations)'])
        try:
            setups = ops.setup_names_with_machine(ops.active_design()[0])
        except ops.FixtureError:
            setups = []
        dd = _dropdown(inputs, 'loc_setup', 'From setup', setups or ['(no setups with a machine)'])
        dd.tooltip = ('Save machine location from setup: saves this setup\'s machine and Table Attach Point '
                      'under the name below, for Apply / Swap.')
        inputs.addStringValueInput('loc_name', 'New location name', '')
        _dropdown(inputs, 'action', 'On OK', ACTIONS)
        self._refresh_details()

    def _reload(self, path=None):
        if path is None:
            hubsync.pull(force=True)
        try:
            self.lib = library.FixtureLibrary(path)
        except Exception as ex:
            self.lib = None
            self.load_error = str(ex)
            self.by_label = {}
            return
        self.load_error = ''
        self.by_label = {library.FixtureLibrary.label(e): e for e in self.lib.sorted_entries()}

    def _entry(self):
        return self.by_label.get(_selected_text(self.inputs.itemById('fixture')))

    def _refresh_details(self):
        box = self.inputs.itemById('details')
        if self.load_error:
            box.text = 'Could not read library:\n' + self.load_error
            return
        e = self._entry()
        if not e:
            box.text = 'No fixtures yet. Library file:\n' + self.lib.path
            return
        units, factor = 'mm', 10.0
        prod = _app().activeProduct
        if prod and hasattr(prod, 'unitsManager'):
            units = prod.unitsManager.defaultLengthUnits
            factor = prod.unitsManager.convert(1.0, 'cm', units)
        box.text = library.describe(e, units, factor)

    def on_input_changed(self, args):
        if args.input.id == 'libpath':
            self._reload(os.path.expanduser(args.input.value.strip()))
            dd = self.inputs.itemById('fixture')
            dd.listItems.clear()
            labels = list(self.by_label.keys()) or ['(library empty)']
            for i, t in enumerate(labels):
                dd.listItems.add(t, i == 0)
            dd = self.inputs.itemById('preset')
            dd.listItems.clear()
            for i, t in enumerate((self.lib.preset_names() if self.lib else []) or ['(no presets)']):
                dd.listItems.add(t, i == 0)
        if args.input.id in ('fixture', 'libpath'):
            self._refresh_details()

    def on_execute(self, args):
        path = self.inputs.itemById('libpath').value.strip()
        if path and path != library.library_path():
            library.set_library_path(path)
        share = self.inputs.itemById('share').value
        if share != hubsync.enabled():
            hubsync.set_enabled(share)
            if share:
                hubsync.mark_changed()   # first sync: merge with the hub and upload once the dialog closes
        action = _selected_text(self.inputs.itemById('action'))
        entry = self._entry()
        if action == ACTIONS[1] and entry:
            ops.open_fixture(entry['urn'])
        elif action == ACTIONS[2] and entry and self.lib:
            if _ui().messageBox('Remove "{}" from the library?\n(The Fusion file is not touched.)'.format(
                    entry['name']), 'Fixture Manager', adsk.core.MessageBoxButtonTypes.YesNoButtonType
                    ) == adsk.core.DialogResults.DialogYes:
                self.lib.remove(entry['urn'])
                self.lib.save()
        elif action == ACTIONS[3] and self.lib:
            bad = []
            for e in self.lib.sorted_entries():
                try:
                    ops.find_data_file(e['urn'])
                except ops.FixtureError:
                    bad.append(e['name'])
            _show(['All {} fixtures resolve.'.format(len(self.lib.fixtures))] if not bad
                  else ['These fixtures no longer resolve:'] + bad)
        elif action == ACTIONS[4] and self.lib:
            name = _selected_text(self.inputs.itemById('preset'))
            if name in self.lib.presets and _ui().messageBox(
                    'Remove preset "{}"?'.format(name), 'Fixture Manager',
                    adsk.core.MessageBoxButtonTypes.YesNoButtonType) == adsk.core.DialogResults.DialogYes:
                self.lib.remove_preset(name)
        elif action == ACTIONS[5] and self.lib:
            setup = _selected_text(self.inputs.itemById('loc_setup'))
            name = self.inputs.itemById('loc_name').value.strip()
            if not name:
                raise ops.FixtureError('Type a name for the machine location (e.g. "Table" or "TRT").')
            try:
                loc = self.lib.save_location(name, ops.location_from_setup(ops.active_design()[0], setup))
            except ValueError as ex:
                raise ops.FixtureError(str(ex))
            _show(['Saved machine location "{}": {}, attach point {} ({}).'.format(
                name, loc['machine_name'], loc['attach_name'], loc['attach_path'].split('+')[-1])])
        elif action == ACTIONS[6] and self.lib:
            name = _selected_text(self.inputs.itemById('location'))
            if name in self.lib.locations and _ui().messageBox(
                    'Remove machine location "{}"?'.format(name), 'Fixture Manager',
                    adsk.core.MessageBoxButtonTypes.YesNoButtonType) == adsk.core.DialogResults.DialogYes:
                self.lib.remove_location(name)



# ------------------------------------------------------------------ Publish / Update

def _updater_call(fn, *args):
    try:
        return fn(*args)
    except updater.UpdateError as ex:
        raise ops.FixtureError(str(ex))


class PublishCommand(BaseCommand):
    cmd_id = 'FM_Publish'
    name = 'Publish Version'
    tooltip = 'Save the add-in as a new version on GitHub: bumps the version, commits, tags and pushes.'
    icon = 'publish'

    def on_create(self, cmd, inputs):
        cmd.setDialogMinimumSize(460, 320)
        cmd.okButtonText = 'Publish'
        self.info = updater.status(fetch=True)
        inputs.addTextBoxCommandInput('status', 'Status', updater.describe(self.info), 7, True)
        current = self.info['version']
        base = max([current, self.info.get('latest') or current], key=updater.parse_version)
        self.part_by_label = {'{} ({})'.format(p.capitalize(), updater.bump(base, p)): p
                              for p in updater.PARTS}
        _dropdown(inputs, 'part', 'New version', list(self.part_by_label))
        inputs.addTextBoxCommandInput('note', 'What changed', '', 3, False)

    def on_validate(self, args):
        info = self.info
        return (info['is_repo'] and not info['error'] and not info.get('behind')
                and bool(info.get('changed') or info.get('ahead'))
                and bool(self.inputs.itemById('note').text.strip()))

    def on_execute(self, args):
        part = self.part_by_label[_selected_text(self.inputs.itemById('part'))]
        _show(_updater_call(updater.publish, self.inputs.itemById('note').text, part))


class UpdateCommand(BaseCommand):
    cmd_id = 'FM_Update'
    name = 'Check for Updates'
    tooltip = 'Install the latest Fixture Manager version published on GitHub.'
    icon = 'update'

    def on_create(self, cmd, inputs):
        cmd.setDialogMinimumSize(460, 280)
        self.latest, notes, error = None, [], ''
        try:
            self.latest, notes = updater.available_update()
        except updater.UpdateError as ex:
            error = str(ex)
        current = updater.read_version()
        if error:
            text = 'Installed version: {}\n\n{}'.format(current, error)
        elif self.latest:
            text = 'Installed version: {}\nAvailable: {}\n\n{}'.format(current, self.latest, '\n'.join(notes))
            cmd.okButtonText = 'Install {}'.format(self.latest)
        else:
            text = 'Version {} is the latest published version.'.format(current)
        inputs.addTextBoxCommandInput('info', 'Updates', text, 8, True)

    def on_execute(self, args):
        if self.latest:
            _show(_updater_call(updater.install_update))


# ------------------------------------------------------------------ UI registration

COMMANDS = [ApplyFixtureCommand, OrientPartCommand, SizeStockCommand, SoftJawPocketCommand, RigCommand, StudPatternCommand, RegisterFixtureCommand, LibraryCommand, PublishCommand, UpdateCommand]
AFTER_APPLY_EVENT = 'FixtureManager_AfterApply'
_live = []
_after_apply_msgs = []  # Apply's result, shown once the command has finished


class _AfterApply(adsk.core.CustomEventHandler):
    """Follow-up work that must run outside the Apply command (re-linking soft jaw setups)."""

    def notify(self, args):
        try:
            msgs = ops.run_pending_relinks() if ops.has_pending_relinks() else []
            result, _after_apply_msgs[:] = list(_after_apply_msgs), []
            if result:
                _show(result + msgs)
            elif any('could not' in m for m in msgs):
                _show([m for m in msgs if 'could not' in m])
        except Exception:
            _report_exception()


def start():
    ui = _ui()
    app = _app()
    hubsync.start()
    library.on_saved[:] = [hubsync.mark_changed]
    try:
        app.unregisterCustomEvent(AFTER_APPLY_EVENT)
    except Exception:
        pass
    event = app.registerCustomEvent(AFTER_APPLY_EVENT)
    h = _AfterApply()
    event.add(h)
    _handlers.append(h)
    for cls in COMMANDS:
        cmd_obj = cls()
        cmd_def = ui.commandDefinitions.itemById(cls.cmd_id)
        if cmd_def:
            cmd_def.deleteMe()
        icon = os.path.join(ICON_DIR, cls.icon)
        cmd_def = ui.commandDefinitions.addButtonDefinition(
            cls.cmd_id, cls.name, cls.tooltip, icon if os.path.isdir(icon) else '')
        h = _Created(cmd_obj)
        cmd_def.commandCreated.add(h)
        _handlers.append(h)
        _live.append(cmd_obj)

    for ws_id in WORKSPACES:
        ws = ui.workspaces.itemById(ws_id)
        if not ws:
            continue
        tab = ws.toolbarTabs.itemById(TAB_ID) or ws.toolbarTabs.add(TAB_ID, TAB_NAME)
        panel = tab.toolbarPanels.itemById(PANEL_ID) or tab.toolbarPanels.add(PANEL_ID, PANEL_NAME)
        for cls in COMMANDS:
            if not panel.controls.itemById(cls.cmd_id):
                ctrl = panel.controls.addCommand(ui.commandDefinitions.itemById(cls.cmd_id))
                ctrl.isPromoted = ctrl.isPromotedByDefault = True


def stop():
    ui = _ui()
    library.on_saved[:] = []
    hubsync.stop()
    for ws_id in WORKSPACES:
        ws = ui.workspaces.itemById(ws_id)
        if not ws:
            continue
        tab = ws.toolbarTabs.itemById(TAB_ID)
        if not tab:
            continue
        panel = tab.toolbarPanels.itemById(PANEL_ID)
        if panel:
            for cls in COMMANDS:
                ctrl = panel.controls.itemById(cls.cmd_id)
                if ctrl:
                    ctrl.deleteMe()
            panel.deleteMe()
        tab.deleteMe()
    for cls in COMMANDS:
        d = ui.commandDefinitions.itemById(cls.cmd_id)
        if d:
            d.deleteMe()
    try:
        _app().unregisterCustomEvent(AFTER_APPLY_EVENT)
    except Exception:
        pass
    del _handlers[:]
    del _live[:]
