"""
Is there room to save a recording? (25 Dec, custom mode.)  A full disk must never lose answers in silence.
CHATBOT_MIN_FREE_MB (300): below it no new custom interview starts; below a third of it a running one is saved and stopped.
A 40-minute interview needs up to about 80 MB, and the same again for a moment while it is written.
"""
import os, shutil
from pathlib import Path

STOPPED = "the server could not save (storage full)"           # stop_reason; custom_live.js shows its own words for it
NO_ROOM = "There is no space left on the server to save recordings, so nothing was started. Please tell the person in charge."


def _free_mb(folder):
    p = Path(folder)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e6


def room(folder, running=False):
    least = float(os.environ.get("CHATBOT_MIN_FREE_MB", "300"))
    try:
        return _free_mb(folder) >= (least / 3 if running else least)
    except OSError:
        return True                                      # cannot be measured: the saving itself will tell
