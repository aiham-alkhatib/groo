"""The preferences service.

Expose only explicit user preferences, never the whole settings document.
Writes reject stale revisions and malformed configuration instead of resetting it.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import i18n
import settings

# Ink & Edge is the look everything is built on and the one a new panel opens in.
DEFAULTS = {'background': 'layers', 'inside': 'smoke', 'look': 'ink'}

# The panel's looks (ui/looks.js). The page puts this id into a file path, so it is one of
# these or nothing -- not just any id that fits the pattern.
LOOKS = ('ink', 'hanging', 'rail', 'orbit')


class PreferenceError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _read():
    try:
        raw = settings.CONFIG.read_bytes()
    except FileNotFoundError:
        raw = b'{}'
    except OSError as exc:
        raise PreferenceError(i18n.t("server.prefs.error.read"), 503) from exc
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise PreferenceError(i18n.t("server.prefs.error.bad-file"), 409) from exc
    if not isinstance(data, dict):
        raise PreferenceError(i18n.t("server.prefs.error.not-object"), 409)
    return data, hashlib.sha256(raw).hexdigest()


def _view(data, revision):
    ui = data.get('ui', {})
    ui = ui if isinstance(ui, dict) else {}
    appearance = ui.get('appearance', {})
    appearance = appearance if isinstance(appearance, dict) else {}
    return {
        'schema_version': 1,
        'revision': revision,
        'appearance': {key: appearance.get(key, default) for key, default in DEFAULTS.items()},
        'appearance_saved': any(key in appearance for key in DEFAULTS),
    }


def snapshot():
    with settings._lock:
        return _view(*_read())


def save(changes, expected_revision):
    if not isinstance(changes, dict) or not changes or set(changes) - {'appearance'}:
        raise PreferenceError(i18n.t("server.prefs.error.unknown-section"))
    if not isinstance(expected_revision, str) or len(expected_revision) != 64:
        raise PreferenceError(i18n.t("server.prefs.error.refresh"), 409)
    for section, patch in changes.items():
        if not isinstance(patch, dict) or not patch:
            raise PreferenceError(i18n.t("server.prefs.error.bad-patch"))
        if set(patch) - set(DEFAULTS): raise PreferenceError(i18n.t("server.prefs.error.unknown-look-option"))
        for value in patch.values():
            if not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', value):
                raise PreferenceError(i18n.t("server.prefs.error.bad-look-id"))
        if 'look' in patch and patch['look'] not in LOOKS:
            raise PreferenceError(i18n.t("server.prefs.error.unknown-shape"))
    with settings._lock:
        data, revision = _read()
        if expected_revision != revision:
            raise PreferenceError(i18n.t("server.prefs.error.changed-elsewhere"), 409)
        ui = data.setdefault('ui', {})
        if not isinstance(ui, dict): raise PreferenceError(i18n.t("server.prefs.error.bad-ui"), 409)
        for section, patch in changes.items():
            held = ui.setdefault(section, {})
            if not isinstance(held, dict): raise PreferenceError(i18n.t("server.prefs.error.bad-section"), 409)
            held.update(patch)
        encoded = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        temporary = None
        try:
            fd, temporary = tempfile.mkstemp(prefix='preferences-', suffix='.tmp', dir=settings.CONFIG.parent)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, settings.CONFIG)
        except OSError as exc:
            raise PreferenceError(i18n.t("server.prefs.error.save"), 503) from exc
        finally:
            if temporary and Path(temporary).exists():
                Path(temporary).unlink()
        settings._cache = data
        info = settings.CONFIG.stat()
        settings._stamp = (info.st_mtime, info.st_size)
        return _view(data, hashlib.sha256(encoded).hexdigest())


# Where the menu and the notebook sit (drag and drop, kept in the panel's
# settings). settings.json -> ui.layout. The menu goes to a side, the notebook anywhere, never together.
LAYOUT_DEFAULT = {'menu': 'left', 'book': 'right'}
LAYOUT_PLACES = {'menu': ('left', 'right'), 'book': ('left', 'center', 'right')}


def layout_check(value):
    """The layout if it is one the panel can draw, else None."""
    if not isinstance(value, dict) or set(value) != set(LAYOUT_PLACES):
        return None
    if any(value[k] not in LAYOUT_PLACES[k] for k in LAYOUT_PLACES) or value['menu'] == value['book']:
        return None
    return {k: value[k] for k in LAYOUT_PLACES}


def layout_get():
    ui = settings.section('ui')
    return layout_check(ui.get('layout')) or dict(LAYOUT_DEFAULT)


def layout_save(value):
    checked = layout_check(value)
    if checked is None:
        raise PreferenceError(i18n.t("server.prefs.error.bad-order"))
    settings.remember('ui', 'layout', checked)
    return checked
