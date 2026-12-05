"""Shared lookup tables for village simulation data."""

from data import LIVESTOCK

ANIMAL_BY_CHAR = {
    cfg['char']: livestock_id for livestock_id, cfg in LIVESTOCK.items()
}
