"""Profession definitions for autonomous bots."""
from __future__ import annotations

import secrets

ROLES = {
    "explorer": {"name": "Исследователь", "focus": "exploration"},
    "hunter": {"name": "Охотник", "focus": "wildlife"},
    "lumberjack": {"name": "Лесоруб", "focus": "wood"},
    "miner": {"name": "Шахтёр", "focus": "ore"},
}


def random_role():
    """Choose a role without consuming the agent's navigation RNG."""
    return secrets.choice(tuple(ROLES))
