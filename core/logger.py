"""Lightweight rotating file + console logger (no Sublime imports)."""
import datetime
import os
import threading

MAX_BYTES = 512 * 1024
_lock = threading.Lock()
_log_path = None
_enabled = True


def configure(path, enabled=True):
    global _log_path, _enabled
    _log_path = path
    _enabled = bool(enabled)


def path():
    return _log_path


def write(msg):
    if not _enabled:
        return
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = "[DataCrag {}] {}".format(ts, msg)
    print(line)
    if not _log_path:
        return
    with _lock:
        try:
            parent = os.path.dirname(_log_path)
            if parent and not os.path.isdir(parent):
                os.makedirs(parent, exist_ok=True)
            if os.path.isfile(_log_path) and os.path.getsize(_log_path) >= MAX_BYTES:
                backup = _log_path + ".1"
                if os.path.isfile(backup):
                    os.remove(backup)
                os.replace(_log_path, backup)
            with open(_log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
