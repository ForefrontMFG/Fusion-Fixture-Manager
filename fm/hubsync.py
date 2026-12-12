"""Shared library in a Fusion hub folder (default: Fixture Manager / Library). Fusion side; the
merge rules are in libmerge.

The library files on this PC (Documents/FixtureManager, or the path set in Fixture Library) are
the offline copy. With sharing on:

- pull: before the library is read, the hub copies are downloaded when they have a new version
  and merged into this PC's files (three-way, against the hub copy last synced: see libmerge).
- push: after a command that saved the library, the hub copies are pulled once more, merged, and
  this PC's files are uploaded as a new version of the same hub files. Fusion doesn't allow
  uploads inside a command, so this runs from a custom event once the command has finished.
- offline: everything works on this PC's copy; the changes upload with the next push.

Next to the local files: .fm_hub_state.json (hub versions last seen, pending upload, uploads in
flight), .fm_hub_base/ (the hub copies last synced, the merge's common ancestor) and
.fm_hub_upload/ (the copies being uploaded, under their hub names).

An upload counts only once the hub shows it: until then the base stays the old hub copy, so a
failed or interrupted upload is simply uploaded again and never reverts this PC's edits.
"""

import json
import os
import shutil
import tempfile
import threading
import time

import adsk.core

from . import library
from . import libmerge

FILES = ('fixture_library.json', 'fixture_presets.json')
DEFAULT_PROJECT = 'Fixture Manager'
DEFAULT_FOLDER = 'Library'
SYNC_EVENT = 'FixtureManager_HubSync'
CHECK_EVERY_S = 20.0

_last_check = [0.0]
_status = ['']
_uploads = []      # (filename, DataFileFuture) still uploading
_retries = [0]
RETRY_S = 35.0
MAX_RETRIES = 8


class _Busy(Exception):
    """A hub file is still being processed (just saved, or our upload in flight): try again shortly."""


class _Unreadable(Exception):
    """A local file is damaged: don't sync (an empty merge would wipe the shared library)."""


# ------------------------------------------------------------------ settings

def settings():
    hub = library.load_config().get('hub') or {}
    return {'enabled': bool(hub.get('enabled')), 'project': hub.get('project') or DEFAULT_PROJECT,
            'folder': hub.get('folder') or DEFAULT_FOLDER}


def set_enabled(enabled, project=DEFAULT_PROJECT, folder=DEFAULT_FOLDER):
    cfg = library.load_config()
    cfg['hub'] = {'enabled': bool(enabled), 'project': project, 'folder': folder}
    library.save_config(cfg)
    _last_check[0] = 0.0


def enabled():
    return settings()['enabled']


def where():
    s = settings()
    return '{} / {}'.format(s['project'], s['folder'])


def status():
    return _status[0]


# ------------------------------------------------------------------ local files

def _local_dir():
    return os.path.dirname(library.library_path())


def _local(name):
    """This PC's file for a hub file: the library itself (whatever its name), presets next to it."""
    if name == FILES[0]:
        return library.library_path()
    return os.path.join(_local_dir(), name)


def _upload_copy(name):
    return os.path.join(_local_dir(), '.fm_hub_upload', name)


def _base(name):
    return os.path.join(_local_dir(), '.fm_hub_base', name)


def _state_path():
    return os.path.join(_local_dir(), '.fm_hub_state.json')


def _read(path, strict=False):
    """The JSON in path, None when it doesn't exist. strict: a file that exists but can't be read
    raises _Unreadable instead of counting as empty."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as ex:
        if strict:
            raise _Unreadable('{} can\'t be read ({}). Fix or restore it; sharing is paused.'.format(
                os.path.basename(path), str(ex).splitlines()[0][:60]))
        return None


def _write(path, data):
    library._atomic_write_json(path, data)


def _state():
    return _read(_state_path()) or {}


def _save_state(state):
    _write(_state_path(), state)


# ------------------------------------------------------------------ hub

def _app():
    return adsk.core.Application.get()


def _folder(create=False):
    s = settings()
    hub = _app().data.activeHub
    project = next((p for p in hub.dataProjects if p.name == s['project']), None)
    if project is None:
        raise RuntimeError('No project "{}" in the hub "{}".'.format(s['project'], hub.name))
    folder = project.rootFolder.dataFolders.itemByName(s['folder'])
    if folder is None and create:
        folder = project.rootFolder.dataFolders.add(s['folder'])
    return folder


def _hub_file(folder, name):
    if folder is None:
        return None
    for f in folder.dataFiles:
        if f.name == name:
            return f
    return None


SETTLE_S = 30.0   # a version this new can still 404 on download even when isComplete says True


def _just_saved(df):
    try:
        return time.time() - float(df.dateModified) < SETTLE_S
    except Exception:
        return False


def _download(df):
    d = tempfile.mkdtemp(prefix='fm_hub_')
    try:
        path = os.path.join(d, df.name)
        if not df.download(path, None):
            raise RuntimeError('Download of {} failed.'.format(df.name))
        return _read(path)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _upload_running(name):
    """True while this session's upload of name is still going."""
    for n, fut in list(_uploads):
        if n != name:
            continue
        try:
            st = fut.uploadState
        except Exception:
            st = adsk.core.UploadStates.UploadFailed
        if st in (adsk.core.UploadStates.UploadFinished, adsk.core.UploadStates.UploadFailed):
            _uploads.remove((n, fut))
        else:
            return True
    return False


# ------------------------------------------------------------------ sync

def pull(force=False):
    """Bring this PC's files up to date with the hub. Returns a short status line ('' when sharing
    is off). Never raises: offline, it keeps working on this PC's copy."""
    if not enabled():
        _status[0] = ''
        return ''
    if not force and time.time() - _last_check[0] < CHECK_EVERY_S:
        return _status[0]
    _last_check[0] = time.time()
    try:
        _pull()
    except _Busy:
        _last_check[0] = 0.0
        _status[0] = 'Shared library: the hub is still processing a save; using this PC\'s copy for now.'
    except _Unreadable as ex:
        _status[0] = 'Shared library paused: {}'.format(ex)
    except Exception as ex:
        _status[0] = 'Shared library offline ({}): using this PC\'s copy.'.format(str(ex).splitlines()[0][:80])
    return _status[0]


def _pull():
    state = _state()
    folder = _folder(create=False)
    versions = state.setdefault('versions', {})
    uploading = state.setdefault('uploading', {})    # name -> hub version before our upload
    changed_here = False
    for name in FILES:
        df = _hub_file(folder, name)
        base = _read(_base(name), strict=True)
        local = _read(_local(name), strict=True)
        hub_version = df.versionNumber if df is not None else 0
        if name in uploading:
            if hub_version <= uploading[name]:
                if _upload_running(name):
                    raise _Busy(name)         # ours is still on its way
                del uploading[name]           # failed or Fusion closed: upload again
            elif df is not None and (not df.isComplete or _just_saved(df)):
                raise _Busy(name)
            else:
                del uploading[name]           # it landed (perhaps with someone else's after it)
                versions.pop(name, None)
        if df is None:
            if not libmerge.same(local, None):
                changed_here = True           # nothing on the hub yet: upload ours
            continue
        if versions.get(name) == df.versionNumber and base is not None:
            remote = base
        elif not df.isComplete or _just_saved(df):
            raise _Busy(name)
        else:
            remote = _download(df)
            if remote is None:
                raise RuntimeError('The hub copy of {} can\'t be read.'.format(name))
        newer = remote.get('version', 1) if isinstance(remote, dict) else 1
        if newer > library.SCHEMA_VERSION:
            raise RuntimeError('the hub library was saved by a newer Fixture Manager; update this add-in')
        merged = libmerge.merge(name, base, local, remote)
        if not libmerge.same(merged, local):
            _write(_local(name), merged)
        _write(_base(name), remote)
        versions[name] = df.versionNumber
        if not libmerge.same(merged, remote):
            changed_here = True
    state['pending'] = changed_here
    _save_state(state)
    _status[0] = 'Shared library: {} ({}).'.format(
        where(), 'changes waiting to upload' if changed_here else 'up to date')


def mark_changed():
    """This PC saved the library: upload when the command is done."""
    if not enabled():
        return
    state = _state()
    state['pending'] = True
    _save_state(state)
    _retries[0] = 0
    try:
        _app().fireCustomEvent(SYNC_EVENT, '')
    except Exception:
        pass


def push():
    """Merge with the hub and upload this PC's files. Run outside commands. Returns a status line."""
    if not enabled():
        return ''
    try:
        _last_check[0] = 0.0
        _pull()
        state = _state()
        if not state.get('pending'):
            return _status[0]
        folder = _folder(create=True)
        uploading = state.setdefault('uploading', {})
        for name in FILES:
            local = _read(_local(name), strict=True)
            if local is None or name in uploading:
                continue
            df = _hub_file(folder, name)
            base = _read(_base(name), strict=True)
            if df is not None and libmerge.same(local, base):
                continue                      # the hub already has it
            copy = _upload_copy(name)         # uploaded under its hub name, whatever the local name
            _write(copy, local)
            _uploads.append((name, folder.uploadFile(copy)))
            uploading[name] = df.versionNumber if df is not None else 0
            _save_state(state)                # per file: a failure on the next one keeps this one
        _retries[0] = 0
        _status[0] = 'Shared library: {} (uploading).'.format(where())
        _retry_later()                        # confirm it landed, merging anything that came with it
    except _Busy:
        _status[0] = 'Shared library: the hub is still processing a save; syncing shortly.'
        _retry_later()
    except _Unreadable as ex:
        _status[0] = 'Shared library paused: {}'.format(ex)
    except Exception as ex:
        _status[0] = 'Shared library offline ({}): changes will upload later.'.format(str(ex).splitlines()[0][:80])
    return _status[0]


def _retry_later():
    if _retries[0] >= MAX_RETRIES:
        return
    _retries[0] += 1
    t = threading.Timer(RETRY_S, lambda: _app().fireCustomEvent(SYNC_EVENT, ''))
    t.daemon = True
    t.start()


class _SyncHandler(adsk.core.CustomEventHandler):
    def notify(self, args):
        try:
            # A dialog that is open holds the library in memory and would save over a merge.
            if _app().userInterface.activeCommand != 'SelectCommand':
                _retry_later()
                return
            push()
        except Exception:
            pass


_handlers = []


def start():
    app = _app()
    try:
        app.unregisterCustomEvent(SYNC_EVENT)
    except Exception:
        pass
    event = app.registerCustomEvent(SYNC_EVENT)
    h = _SyncHandler()
    event.add(h)
    _handlers.append(h)
    if enabled() and _state().get('pending'):
        app.fireCustomEvent(SYNC_EVENT, '')


def stop():
    try:
        _app().unregisterCustomEvent(SYNC_EVENT)
    except Exception:
        pass
    _handlers[:] = []
