"""Panel-owned settings for both built-in and vault-defined minions."""
import json
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import threading

LOCK = threading.RLock()
# `add_dirs` joined these, when the permissions screen was built: a folder
# grant is a panel action like a tool grant, and it is kept in the panel-owned registry for
# the same reason -- a vault definition must not be able to widen its own reach.
# `name`, `emoji` and `color` joined the same evening, with the screen that edits them. They
# are here for the opposite reason to the grants: not because a vault definition must be
# stopped from setting them, but because a minion defined in the vault has no entry in this
# file to change -- so a minion made on the creation page would have a
# colour the user could not change from anywhere in the program.
FIELDS = {'model', 'models', 'efforts', 'driver', 'tongue', 'allowed_tools', 'add_dirs', 'style',
          'name', 'emoji', 'color'}


def _read(path):
    """The registry as it is. No file yet is a fresh copy -- an empty registry, as bridge.load_minions
    reads it -- and not a crash: the first minion made on the panel is loaded and edited before
    anything has ever written this file. A file that is there and does not parse still raises."""
    path = Path(path)
    if not path.is_file():
        return {'minions': []}
    return json.loads(path.read_text(encoding='utf-8'))


def overrides(path, minion_id):
    with LOCK:
        entry = _read(path).get('extra_settings', {}).get(minion_id, {})
        return {key: value for key, value in entry.items() if key in FIELDS}


def edit(path, minion_id, change, current):
    path = Path(path)
    with LOCK:
        data = _read(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = next((m for m in data.get('minions', []) if m['id'] == minion_id), None)
        if entry is None:
            # A vault definition cannot grant itself tools. Only panel actions
            # write these overrides, kept in the panel-owned registry.
            entry = deepcopy({key: value for key, value in vars(current).items() if key in FIELDS})
            entry.update(data.setdefault('extra_settings', {}).get(minion_id, {}))
            change(entry)
            data['extra_settings'][minion_id] = {k: v for k, v in entry.items() if k in FIELDS}
        else:
            change(entry)
        fd, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
