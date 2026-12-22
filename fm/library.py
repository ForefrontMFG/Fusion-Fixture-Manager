"""Fixture library: a plain JSON file keyed by Fusion lineage URN.

This module has no dependency on the Fusion API so it can be unit-tested
outside Fusion. The library file can live on a shared drive so a whole shop
uses one list of workholding.
"""

import datetime
import json
import os
import re
import tempfile

SCHEMA_VERSION = 1
PRESETS_FILE = 'fixture_presets.json'
# What a preset remembers: the stack, not the part. Offsets and the jaw opening depend on the
# part, so they stay as they are in the dialog.
PRESET_KEYS = ('fixture_urn', 'mount', 'plate_urn', 'plate_position', 'plate_pattern', 'plate_rotation_deg',
               'jaws_urn', 'jaw_position', 'jaw_count', 'reversed', 'seat', 'location')
# A machine location: a CAM machine and the joint origin in its simulation model that a plate
# sits on (the setup's Table Attach Point). Saved from a setup that is already right.
LOCATION_KEYS = ('machine_id', 'machine_name', 'attach_path', 'attach_name')

_ADDIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(_ADDIN_DIR, 'config.json')
DEFAULT_LIBRARY_PATH = os.path.join(
    os.path.expanduser('~'), 'Documents', 'FixtureManager', 'fixture_library.json')


# Called after this PC saves the library or presets (the shared hub library uploads then).
on_saved = []


def _notify_saved():
    for fn in list(on_saved):
        try:
            fn()
        except Exception:
            pass


def _atomic_write_json(path, data):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.fm_', suffix='.json', dir=folder or None)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# ---------------------------------------------------------------- config

def load_config():
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    _atomic_write_json(CONFIG_PATH, cfg)


def library_path():
    return load_config().get('library_path') or DEFAULT_LIBRARY_PATH


def set_library_path(path):
    cfg = load_config()
    cfg['library_path'] = os.path.expanduser(path.strip())
    save_config(cfg)


# ---------------------------------------------------------------- library

class FixtureLibrary(object):
    """In-memory view of the library file. Call save() after edits."""

    def __init__(self, path=None):
        self.path = path or library_path()
        self.fixtures = {}
        self.presets = {}
        self.locations = {}
        self.settings = {}
        self.load()

    @property
    def presets_path(self):
        """Presets live in their own file next to the library, so a copy of the add-in that
        doesn't know about them can still save the library without losing them."""
        return os.path.join(os.path.dirname(self.path), PRESETS_FILE)

    def load(self):
        self.fixtures = {}
        self.presets = {}
        self.locations = {}
        self.settings = {}
        if os.path.exists(self.path):
            with open(self.path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get('version', 1) > SCHEMA_VERSION:
                raise ValueError('Library file was written by a newer Fixture Manager: ' + self.path)
            self.fixtures = data.get('fixtures', {})
        if os.path.exists(self.presets_path):
            with open(self.presets_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.presets = data.get('presets', {})
            self.locations = data.get('locations', {})
            self.settings = data.get('settings', {})

    def save(self):
        _atomic_write_json(self.path, {'version': SCHEMA_VERSION, 'fixtures': self.fixtures})
        _notify_saved()

    # --- queries

    def get(self, urn):
        return self.fixtures.get(urn)

    def sorted_entries(self):
        return sorted(self.fixtures.values(),
                      key=lambda e: (e.get('category', '').lower(), e.get('name', '').lower()))

    @staticmethod
    def label(entry):
        cat = entry.get('category') or 'Uncategorized'
        return '{}  |  {}'.format(cat, entry.get('name', entry['urn']))

    def categories(self):
        return sorted({e.get('category') or 'Uncategorized' for e in self.fixtures.values()})

    # --- edits

    def upsert(self, urn, name, category='', notes='', mount_points=None,
               default_mount='', metadata=None, source=None, extra=None):
        if not urn:
            raise ValueError('A fixture needs a URN (save the fixture design first).')
        now = datetime.datetime.now().isoformat(timespec='seconds')
        entry = self.fixtures.get(urn, {'urn': urn, 'added': now})
        entry.update({
            'name': name.strip() or urn,
            'category': category.strip(),
            'notes': notes,
            'mount_points': list(mount_points or []),
            'default_mount': default_mount,
            'metadata': dict(metadata or {}),
            'updated': now,
        })
        if source:
            entry['source'] = dict(source)
        # Kind-specific fields: kind, jaw_interface, clamping, positions, reversible,
        # cut_opening_cm, clamp_range_cm (see jawmath.clamp_range). Keys set to None are removed (e.g. a vise re-registered as a fixture).
        for key, value in (extra or {}).items():
            if value is None:
                entry.pop(key, None)
            else:
                entry[key] = value
        self.fixtures[urn] = entry
        return entry

    def remove(self, urn):
        return self.fixtures.pop(urn, None) is not None

    # --- presets: a whole station setup saved under a name, applied in one pick

    def preset_names(self):
        return sorted(self.presets, key=str.lower)

    def save_preset(self, name, settings):
        """Store `settings` (see PRESET_KEYS) under `name`, replacing a preset of that name, and
        write the presets file."""
        name = name.strip()
        if not name:
            raise ValueError('A preset needs a name.')
        preset = {k: settings.get(k) for k in PRESET_KEYS if settings.get(k) is not None}
        preset['updated'] = datetime.datetime.now().isoformat(timespec='seconds')
        self.presets[name] = preset
        self._save_presets()
        return preset

    def _save_presets(self):
        _atomic_write_json(self.presets_path, {'version': SCHEMA_VERSION, 'presets': self.presets,
                                               'locations': self.locations, 'settings': self.settings})
        _notify_saved()

    def remove_preset(self, name):
        if self.presets.pop(name, None) is None:
            return False
        self._save_presets()
        return True

    # --- machine locations (see LOCATION_KEYS)

    def stock_rule(self):
        """The saved stock sizing rule (side_cm, top_cm, round_cm), or None."""
        return self.settings.get('stock_rule')

    def save_stock_rule(self, rule):
        self.settings['stock_rule'] = dict(rule)
        self._save_presets()

    def stud_spec(self):
        """Saved stud hole specs by pattern ({'52': {...}, '96': {...}}, mm and degrees), or None."""
        return self.settings.get('stud_spec')

    def save_stud_spec(self, pattern, spec):
        saved = dict(self.settings.get('stud_spec') or {})
        saved[pattern] = dict(spec)
        self.settings['stud_spec'] = saved
        self._save_presets()

    def soft_jaw_rule(self):
        """Saved soft jaw pocket defaults (see softjawmath.DEFAULTS), or None."""
        return self.settings.get('soft_jaw')

    def save_soft_jaw_rule(self, rule):
        self.settings['soft_jaw'] = dict(rule)
        self._save_presets()

    def location_names(self):
        return sorted(self.locations, key=str.lower)

    def save_location(self, name, location):
        name = name.strip()
        if not name:
            raise ValueError('A machine location needs a name, e.g. "Table" or "TRT".')
        missing = [k for k in LOCATION_KEYS if not location.get(k)]
        if missing:
            raise ValueError('Machine location is missing ' + ', '.join(missing) + '.')
        loc = {k: location[k] for k in LOCATION_KEYS}
        loc['updated'] = datetime.datetime.now().isoformat(timespec='seconds')
        self.locations[name] = loc
        self._save_presets()
        return loc

    def remove_location(self, name):
        if self.locations.pop(name, None) is None:
            return False
        self._save_presets()
        return True

    def preset_problems(self, preset):
        """Library entries a preset names that are gone (re-registered files keep their URN)."""
        missing = []
        for key, label in (('fixture_urn', 'fixture'), ('plate_urn', 'plate'), ('jaws_urn', 'jaws')):
            if preset.get(key) and preset[key] not in self.fixtures:
                missing.append(label)
        return missing

    # --- kinds

    @staticmethod
    def kind(entry):
        return entry.get('kind') or 'fixture'

    def mountables(self):
        """Entries you can apply directly: fixtures, vises and chucks (jaws are chosen per
        vise or chuck, plates separately)."""
        return [e for e in self.sorted_entries() if self.kind(e) in ('fixture', 'vise', 'chuck')]

    def plates(self):
        return [e for e in self.sorted_entries() if self.kind(e) == 'plate']

    def jaws_for(self, vise_entry):
        """Hard jaws and soft jaw blanks with the same jaw interface as `vise_entry`."""
        iface = (vise_entry.get('jaw_interface') or '').strip().lower()
        return [e for e in self.sorted_entries()
                if self.kind(e) in ('hard_jaw', 'soft_jaw')
                and (e.get('jaw_interface') or '').strip().lower() == iface]


# ---------------------------------------------------------------- helpers

MOUNT_PREFIX = 'FM_Mount'
WORKPIECE_ORIGIN_NAME = 'FM_Stock'

# Joint origin names by role. The FM_ names are this add-in's own; the others match the
# AU2024 "Workflow Template" framework (Mestenhauser) so files rigged that way register as-is.
# Matching is case-insensitive on the joint origin's own name (the part after any "/").
ROLE_NAMES = {
    'stock': ['FM_Mount', 'Stock Attachment - Fixturing Assembly', 'Stock Attachment'],
    'zero_point': ['FM_ZeroPoint', 'Zero Point Attachment'],
    'jaw': ['FM_Jaw', 'Jaw Attachment', 'Jaw Position'],
    'wcs': ['FM_WCS', 'WCS Attachment'],
    'machine': ['FM_Machine', 'Machine Model Attachment'],
}


def _leaf(key):
    return key.rsplit('/', 1)[-1]


def _role_of_name(name):
    name = name.lower()
    best, best_len = None, 0
    for role, aliases in ROLE_NAMES.items():
        for alias in aliases:
            a = alias.lower()
            if name.startswith(a) and len(a) > best_len:
                best, best_len = role, len(a)
    return best


def role_of(key):
    """Role of a joint origin from its name, or None. Longest alias wins. If the joint origin's
    own name says nothing, fall back to the container component it sits in (the framework's
    JOC pattern): "Jaw Attachment 1:1/Joint Origin" is a jaw."""
    role = _role_of_name(_leaf(key))
    if role is None and '/' in key:
        container = key.rsplit('/', 1)[0].rsplit('/', 1)[-1].rsplit(':', 1)[0]
        role = _role_of_name(container)
    return role


def classify(keys):
    """{role: [keys]} for every recognised joint origin, in input order."""
    out = {}
    for k in keys:
        r = role_of(k)
        if r:
            out.setdefault(r, []).append(k)
    return out


def joint_origin_keys(items):
    """Stable keys for [(occurrence_path_list, name)]: the bare name when unique, else
    "<path>/<name>". A duplicate at the fixture's top level keeps its bare name."""
    counts = {}
    for _, name in items:
        counts[name] = counts.get(name, 0) + 1
    return [name if counts[name] == 1 or not path else '/'.join(list(path) + [name])
            for path, name in items]


def order_mounts(keys):
    """Stock mount candidates first (in alias priority order), then everything else."""
    def rank(k):
        leaf = _leaf(k).lower()
        for i, alias in enumerate(ROLE_NAMES['stock']):
            if leaf == alias.lower():
                return (0, i, k.count('/'), k)
            if leaf.startswith(alias.lower()):
                return (1, i, k.count('/'), k)
        return (2, 0, k.count('/'), k)
    return sorted(keys, key=rank)


# The add-in's own joint origins that mark how a fixture is placed or built, never where the stock
# sits, so they are never offered as a stock mount.
_STRUCTURAL = re.compile(r'^FM_(ZP_.*|PlateMount|WCS.*|MachinePos|JawSeat_.*|Bolt|Grip|GripRev|Center|BaseTop'
                         r'|OP\d|Stock|Part|PartPlace|SeatsCenter)$', re.IGNORECASE)


def stock_mount_candidates(keys):
    """The joint origins a workpiece can mount on, best first: FM_Mount*, the framework's Stock
    Attachment names, then any other non-structural origin."""
    return order_mounts([k for k in keys if not _STRUCTURAL.match(_leaf(k))])


def pick_default_mount(names):
    """Best stock-mount candidate: exact FM_Mount, then FM_Mount*, then the framework's
    Stock Attachment names, then the first name."""
    candidates = stock_mount_candidates(names)
    return candidates[0] if candidates else ''



def describe(entry, units_label='mm', cm_to_units=10.0):
    lines = [
        'Name: ' + entry.get('name', ''),
        'Category: ' + (entry.get('category') or 'Uncategorized'),
        'URN: ' + entry.get('urn', ''),
        'Mount points: ' + (', '.join(entry.get('mount_points', [])) or '(none cached)'),
        'Default mount: ' + (entry.get('default_mount') or '-'),
    ]
    heights = entry.get('metadata', {}).get('mount_heights_cm', {})
    for name, z in sorted(heights.items()):
        lines.append('  {} height: {:.4f} {}'.format(name, z * cm_to_units, units_label))
    roles = entry.get('metadata', {}).get('roles', {})
    for role in sorted(roles):
        lines.append('  {}: {}'.format(role, ', '.join(roles[role])))
    kind = entry.get('kind') or 'fixture'
    lines.insert(2, 'Kind: ' + ('dovetail fixture' if entry.get('dovetail') else kind.replace('_', ' ')))
    if entry.get('jaw_interface'):
        lines.append('Jaw interface: ' + entry['jaw_interface'])
    if kind == 'vise':
        lines.append('Clamping: {} | Positions: {}'.format(
            (entry.get('clamping') or 'self_centering').replace('_', ' '),
            ', '.join(entry.get('positions') or []) or '-'))
    if kind == 'chuck':
        lines.append('Main jaw positions: {} | Jaw counts: {}'.format(
            ', '.join(entry.get('positions') or []) or '-',
            ', '.join(str(n) for n in entry.get('jaw_counts') or []) or '-'))
    if kind == 'hard_jaw':
        lines.append('Reversible: ' + ('yes' if entry.get('reversible') else 'no (no FM_GripRev)'))
        ranges = entry.get('clamp_range_cm') or {}

        def pair(d):
            return ', '.join('{} {}-{} mm'.format(key, '{:g}'.format(round(d[key][0] * 10, 4)),
                                                  '{:g}'.format(round(d[key][1] * 10, 4)))
                             for key in ('normal', 'reversed') if d.get(key))
        for row in sorted((ranges.get('by_vise') or {}).values(), key=lambda r: r.get('name', '')):
            lines.append('Clamping range on {}: {}'.format(row.get('name', '?'), pair(row)))
        if pair(ranges):
            lines.append('Clamping range{}: {}'.format(' on other vises' if ranges.get('by_vise') else '',
                                                       pair(ranges)))
    if entry.get('dovetail'):
        d = entry['dovetail']
        lines.append('Dovetail: throat {width_mm:g} mm, height {height_mm:g} mm, land {land_mm:g} mm, '
                     'pin {pin_offset_mm:g} mm from center'.format(**d))
    if kind in ('hard_jaw', 'soft_jaw') and entry.get('metadata', {}).get('grip_local_cm'):
        lines.append('Grips: ' + ', '.join(sorted(entry['metadata']['grip_local_cm'])))
    if kind == 'plate':
        lines.append('Positions: ' + (', '.join('{} ({})'.format(pos, '/'.join(pats))
                                              for pos, pats in (entry.get('plate_positions') or {}).items()) or '-'))
    if kind in ('vise', 'chuck', 'fixture') and entry.get('stud_patterns'):
        lines.append('Stud patterns: ' + ', '.join(entry['stud_patterns']))
    if kind == 'soft_jaw' and entry.get('cut_opening_cm') is not None:
        lines.append('Cut opening: {:.4f} {}'.format(entry['cut_opening_cm'] * cm_to_units, units_label))
    src = entry.get('source') or {}
    if src.get('project'):
        lines.append('Project: ' + src['project'])
    if entry.get('notes'):
        lines.append('Notes: ' + entry['notes'])
    lines.append('Updated: ' + entry.get('updated', ''))
    return '\n'.join(lines)
