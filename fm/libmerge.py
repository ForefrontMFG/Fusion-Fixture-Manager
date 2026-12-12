"""Three-way merge of the library files for the shared (Fusion hub) library. No Fusion dependency.

base   = the hub copy this PC last synced with
local  = this PC's file now (its own edits since then)
remote = the hub copy now (other people's edits since then)

Each map (fixtures, presets, machine locations, settings) merges key by key: a key changed on
one side only takes that side's value (a removal counts as a change); a key changed on both
sides takes the one saved last (by its 'updated' time), or this PC's when there is no time.
So two people registering different fixtures at once both keep theirs.
"""

_MISSING = object()


def _stamp(v):
    return v.get('updated') if isinstance(v, dict) else None


def merge_map(base, local, remote):
    base, local, remote = base or {}, local or {}, remote or {}
    out = {}
    for key in set(base) | set(local) | set(remote):
        b, l, r = base.get(key, _MISSING), local.get(key, _MISSING), remote.get(key, _MISSING)
        if l == r:
            v = l
        elif l == b:
            v = r
        elif r == b:
            v = l
        else:
            ls, rs = _stamp(l) if l is not _MISSING else None, _stamp(r) if r is not _MISSING else None
            if l is _MISSING:
                v = r          # removed here, edited there: keep the edit
            elif r is _MISSING:
                v = l
            elif ls and rs and rs > ls:
                v = r
            else:
                v = l
        if v is not _MISSING:
            out[key] = v
    return out


def _others(maps, b, l, r):
    """Top-level keys this version doesn't know, kept as they are (this PC's copy, else the hub's)."""
    out = {}
    for d in (r, l):
        out.update({k: v for k, v in d.items() if k not in maps and k != 'version'})
    return out


def merge_library(base, local, remote):
    """fixture_library.json: {'version', 'fixtures': {urn: entry}}."""
    b, l, r = base or {}, local or {}, remote or {}
    version = max(d.get('version', 1) for d in (b, l, r) if d) if (b or l or r) else 1
    out = _others(('fixtures',), b, l, r)
    out.update({'version': version,
                'fixtures': merge_map(b.get('fixtures'), l.get('fixtures'), r.get('fixtures'))})
    return out


PRESET_MAPS = ('presets', 'locations', 'settings')


def merge_presets(base, local, remote):
    """fixture_presets.json: {'version', 'presets', 'locations', 'settings'}."""
    b, l, r = base or {}, local or {}, remote or {}
    version = max(d.get('version', 1) for d in (b, l, r) if d) if (b or l or r) else 1
    out = _others(PRESET_MAPS, b, l, r)
    out['version'] = version
    for key in PRESET_MAPS:
        out[key] = merge_map(b.get(key), l.get(key), r.get(key))
    return out


MERGERS = {'fixture_library.json': merge_library, 'fixture_presets.json': merge_presets}


def merge(filename, base, local, remote):
    return MERGERS[filename](base, local, remote)


def same(a, b):
    """Equal as library data (an empty file and a missing one are the same)."""
    norm = lambda d: {k: v for k, v in (d or {}).items() if k != 'version' and v}
    return norm(a) == norm(b)
