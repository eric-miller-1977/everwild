"""Read-only level display helpers for the network client."""
from data import XP_BASE, XP_STEP

def xp_to_next(level):
    return XP_BASE + XP_STEP * (int(level) - 1)
