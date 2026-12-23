"""Tiny JSON persistence layer, keyed by mode (sim / real)."""

import json
import os

DEFAULT_DIR = os.path.join(os.path.expanduser("~"), ".paper_trading")
DEFAULT_FILE = os.path.join(DEFAULT_DIR, "state.json")


def load_state(path=DEFAULT_FILE):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state, path=DEFAULT_FILE):
    dirname = os.path.dirname(path)
    if dirname:
        os.makedirs(dirname, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)
