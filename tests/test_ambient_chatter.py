"""Tests for world-wide ambient chatter from NPCs, animals, and enemies."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from ambient_chatter import (  # noqa: E402
    CHATTER_AUDIENCE_RADIUS,
    _speaker_lines,
    update_ambient_chatter,
)


class FirstChoiceRng:
    """Deterministic RNG that makes ambient chatter tests repeatable."""

    @staticmethod
    def choice(values):
        return values[0]

    @staticmethod
    def randint(low, _high):
        return low


def make_entity(*, x=1, y=1, kind="peaceful", char="v", name="Житель",
                profession=None, hp=10, angry=False, livestock_type=None):
    return SimpleNamespace(
        x=x, y=y, kind=kind, char=char, name=name, profession=profession,
        hp=hp, angry=angry, livestock_type=livestock_type,
        chatter=None, chatter_until_tick=0, chatter_next_tick=0,
    )


def make_level(*entities, region_id="heartlands"):
    return SimpleNamespace(region_id=region_id, entities=list(entities))


def make_player(x=1, y=1):
    return SimpleNamespace(x=x, y=y, hp=20)


def test_quarry_guide_has_quarry_specific_lines():
    brann = make_entity(
        kind="peaceful", name="Бран, бывший каменотёс",
        profession="quarry_guide",
    )
    lines = _speaker_lines(brann, "quarry")

    assert "Камень здесь крепкий. Хорошая порода." in lines
    assert "В глубине ещё осталось железо. И кое-что поинтереснее." in lines
    assert any("выработках" in line or "каменоломен" in line for line in lines)


@pytest.mark.parametrize(
    ("kind", "char", "name", "expected"),
    (
        ("enemy", "w", "Волк", "Ауу-у!"),
        ("enemy", "W", "Полярный волк", "Ауу-у!"),
        ("enemy", "g", "Гоблин", "Грк-ва!"),
        ("enemy", "G", "Король гоблинов", "Грк-ва!"),
        ("enemy", "b", "Разбойник", "Эй, кошелёк, сам не отдашь — заберём!"),
        ("enemy", "r", "Крыса", "Пи-и!"),
        ("animal", "m", "Кошка", "Мяу."),
        ("animal", "j", "Собака", "Гав!"),
        ("animal", "c", "Корова", "Мууу..."),
        ("animal", "o", "Овца", "Беее..."),
        ("animal", "h", "Курица", "Ко-ко-ко!"),
    ),
)
def test_speaker_lines_match_creature_type(kind, char, name, expected):
    creature = make_entity(kind=kind, char=char, name=name)

    assert _speaker_lines(creature, "heartlands")[0] == expected


def test_profession_and_region_both_influence_resident_lines():
    farmer = make_entity(profession="crop_farmer")

    lines = _speaker_lines(farmer, "frostlands")

    assert any("грядки" in line or "урожай" in line for line in lines)
    assert any("снег" in line.lower() or "метель" in line.lower() for line in lines)


def test_only_nearby_creatures_speak_and_level_interval_prevents_overlap():
    near = make_entity(x=CHATTER_AUDIENCE_RADIUS, y=0)
    far = make_entity(x=CHATTER_AUDIENCE_RADIUS + 1, y=0)
    another_near = make_entity(x=2, y=1)
    level = make_level(near, far, another_near)
    player = make_player(0, 0)
    rng = FirstChoiceRng()

    first = update_ambient_chatter(level, (player,), 0, rng)
    second = update_ambient_chatter(level, (player,), 1, rng)

    assert first is near
    assert near.chatter is not None
    assert far.chatter is None
    assert second is None
    assert another_near.chatter is None

    second = update_ambient_chatter(level, (player,), 14, rng)

    assert second is another_near
    assert another_near.chatter is not None


def test_bubbles_expire_after_their_short_display_window():
    villager = make_entity()
    level = make_level(villager)
    rng = FirstChoiceRng()

    update_ambient_chatter(level, (make_player(),), 0, rng)
    original_line = villager.chatter

    update_ambient_chatter(level, (make_player(),), 4, rng)
    assert villager.chatter == original_line

    update_ambient_chatter(level, (make_player(),), 5, rng)
    assert villager.chatter is None


def test_dead_entities_and_chests_never_speak():
    dead = make_entity(kind="enemy", char="b", name="Разбойник", hp=0)
    chest = make_entity(kind="chest", char="C", name="Сундук")
    level = make_level(dead, chest)

    speaker = update_ambient_chatter(
        level, (make_player(),), 0, FirstChoiceRng(),
    )

    assert speaker is None
    assert dead.chatter is None
    assert chest.chatter is None


def test_owned_livestock_uses_its_species_voice():
    cow = make_entity(
        kind="livestock", char="?", name="Животное",
        livestock_type="cow",
    )

    assert _speaker_lines(cow, "heartlands")[0] == "Мууу..."


def test_no_player_audience_means_no_new_chatter():
    villager = make_entity()
    level = make_level(villager)

    assert update_ambient_chatter(level, (), 0, FirstChoiceRng()) is None
    assert villager.chatter is None
