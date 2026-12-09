"""Interactive Pygame UI for the experimental Everwild graphical client.

All state-changing operations are sent to the existing authoritative server.
This module owns presentation and input only; it does not simulate gameplay.
"""
from __future__ import annotations

import math

import pygame

from keymap import (
    HOTKEYS, direction_for_char, normalize_pygame_event, pygame_control_rows,
)

from game_support import data as game_data

ITEMS = game_data.ITEMS
CROPS = game_data.CROPS
CROP_SEED_TO_ID = game_data.CROP_SEED_TO_ID
RECIPES = game_data.RECIPES
RECIPE_CATEGORIES = game_data.RECIPE_CATEGORIES
CRAFTING_STATIONS = game_data.CRAFTING_STATIONS
SKILLS = game_data.SKILLS
LIVESTOCK = game_data.LIVESTOCK
MAX_LIVESTOCK = game_data.MAX_LIVESTOCK
SELL_PRICES = game_data.SELL_PRICES
KIND_NAMES = game_data.KIND_NAMES
SHOP_KEYS = "123456789abcdefghijklmnoprstuvxyz"

# Ammo items are identified from weapon definitions instead of duplicating
# the bow/crossbow/throwing-weapon mapping in the UI.
AMMO_ITEM_IDS = frozenset(
    info.get("ammo") for info in ITEMS.values()
    if info.get("kind") == "weapon" and info.get("ammo")
)
INVENTORY_CATEGORY_LABELS = (
    ("all", "Все"),
    ("weapon", "Оружие"),
    ("armor", "Доспехи"),
    ("tool", "Инструменты"),
    ("food", "Еда"),
    ("material", "Материалы"),
    ("ammo", "Боеприпасы"),
    ("other", "Прочее"),
)

ACTIVITY_MENU_CATEGORIES = (
    ("inventory", "Рюкзак", "Экипировка, предметы и расходники"),
    ("crafting", "Ремесло", "Рецепты и установка производственных станций"),
    ("livestock", "Ферма", "Покупка, кормление и сбор продукции"),
    ("skills", "Навыки", "Изучение и улучшение умений персонажа"),
)

# A warm woodland palette: deep forest shadows, walnut panels and parchment text.
BG = (36, 43, 35)
PANEL = (61, 49, 38)
PANEL_ALT = (83, 66, 46)
BORDER = (163, 126, 72)
TEXT = (247, 234, 202)
MUTED = (190, 177, 145)
ACCENT = (241, 190, 91)
GOOD = (145, 190, 105)
WARN = (224, 165, 87)
BAD = (206, 105, 83)
BLUE = (123, 180, 190)


def _name(item_id: str) -> str:
    return ITEMS.get(item_id, {}).get("name", item_id)


def fit_control_label(font, value: str, max_width: int) -> str:
    """Fit a UI label to its control without allowing text to spill outside."""
    value = str(value)
    max_width = max(0, int(max_width))
    if max_width <= 0:
        return ""
    if font.size(value)[0] <= max_width:
        return value
    ellipsis = "…"
    while value and font.size(value + ellipsis)[0] > max_width:
        value = value[:-1]
    return value + ellipsis if value else ""


def inventory_tab_layout(tabs, left, top, width, font, gap=6, tab_height=32):
    """Pack inventory category tabs into non-overlapping rows."""
    width = max(1, int(width))
    gap = max(0, int(gap))
    layouts = []
    x = int(left)
    y = int(top)
    rows = 1
    for category, label, count in tabs:
        text = f"{label} {count}"
        desired_width = max(82, min(160, font.size(text)[0] + 20))
        if x > left and x + desired_width > left + width:
            rows += 1
            x = int(left)
            y += tab_height + gap
        tab_width = min(width, desired_width)
        layouts.append((category, text, pygame.Rect(x, y, tab_width, tab_height)))
        x += tab_width + gap
    return layouts, rows


def inventory_content_layout(top, height, tab_rows, row_height=50):
    """Reserve distinct, non-overlapping areas for tabs, list and item details."""
    top = int(top)
    height = max(0, int(height))
    tab_rows = max(1, int(tab_rows))
    tab_height = 32
    tab_gap = 6
    tabs_height = tab_rows * tab_height + (tab_rows - 1) * tab_gap
    list_top = top + tabs_height + 12
    desired_detail_height = min(112, max(72, height // 4))
    available_detail_height = max(
        0, height - (list_top - top) - 10 - row_height,
    )
    detail_height = min(desired_detail_height, available_detail_height)
    detail_top = top + height - detail_height
    list_height = max(0, detail_top - 10 - list_top)
    return {
        "tabs_height": tabs_height,
        "list_top": list_top,
        "list_height": list_height,
        "detail_top": detail_top,
        "detail_height": detail_height,
    }


def wrap_ui_text(font, value: str, max_width: int, max_lines: int) -> list[str]:
    """Wrap text by measured pixel width, including unusually long unbroken words."""
    max_width = max(0, int(max_width))
    max_lines = max(0, int(max_lines))
    if not value or max_width <= 0 or max_lines <= 0:
        return []

    words = str(value).split()
    if not words:
        return []

    # Preserve real word spaces while splitting a single long token into
    # measured chunks so identifiers cannot escape the content column.
    chunks = []
    for word_index, word in enumerate(words):
        parts = []
        part = ""
        for char in word:
            candidate = part + char
            if part and font.size(candidate)[0] > max_width:
                parts.append(part)
                part = char
            else:
                part = candidate
        if part:
            parts.append(part)
        for part_index, chunk in enumerate(parts):
            chunks.append((chunk, word_index > 0 and part_index == 0))

    lines = []
    current = ""
    truncated = False
    for chunk, needs_space in chunks:
        candidate = f"{current}{' ' if needs_space and current else ''}{chunk}"
        if current and font.size(candidate)[0] > max_width:
            lines.append(current)
            if len(lines) >= max_lines:
                truncated = True
                break
            current = chunk
        else:
            current = candidate

    if current and not truncated:
        if len(lines) < max_lines:
            lines.append(current)
        else:
            truncated = True

    if truncated and lines:
        last = lines[-1]
        while last and font.size(last + "…")[0] > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines[:max_lines]

def centered_control_label(font, value: str, rect, padding: int = 14):
    """Return a fitted label and its measured rectangle centered in a control."""
    label = fit_control_label(font, value, max(0, rect.width - int(padding)))
    text_rect = pygame.Rect(0, 0, *font.size(label))
    text_rect.center = rect.center
    return label, text_rect


def centered_row_text_positions(font, rect, has_detail: bool = False):
    """Return vertically centered label/detail Y coordinates inside a modal row."""
    text_height = font.get_height()
    if not has_detail:
        return rect.y + (rect.height - text_height) // 2, None

    line_height = font.get_linesize()
    block_height = line_height * 2
    block_top = rect.y + (rect.height - block_height) // 2
    first_y = block_top + (line_height - text_height) // 2
    return first_y, first_y + line_height


def inventory_row_layout(name_font, meta_font, name, amount, meta, rect):
    """Lay out item name, amount and category as a centered two-line block."""
    inner_width = max(0, rect.width - 24)
    quantity = fit_control_label(name_font, f"×{amount}", inner_width)
    quantity_width = name_font.size(quantity)[0]
    gap = 8 if quantity else 0
    fitted_name = fit_control_label(
        name_font, name, max(0, inner_width - quantity_width - gap),
    )
    name_width = name_font.size(fitted_name)[0]
    group_width = name_width + gap + quantity_width
    group_left = rect.centerx - group_width // 2
    meta_label = fit_control_label(meta_font, meta, inner_width)
    name_height = name_font.get_linesize()
    vertical_gap = 3
    block_height = name_height + vertical_gap + meta_font.get_linesize()
    block_top = rect.y + (rect.height - block_height) // 2
    return {
        "name": fitted_name, "quantity": quantity, "meta": meta_label,
        "name_pos": (group_left, block_top),
        "quantity_pos": (group_left + name_width + gap, block_top),
        "meta_pos": (
            rect.centerx - meta_font.size(meta_label)[0] // 2,
            block_top + name_height + vertical_gap,
        ),
    }


def dialogue_panel_height(event: dict, panel_width: int, font, max_height: int) -> int:
    """Size dialogue to its wrapped line count and keyboard choices."""
    text_width = max(0, int(panel_width) - 60)
    lines = wrap_ui_text(font, event.get("text", ""), text_width, 64)
    line_height = font.get_linesize() + 2
    choices = event.get("choices", [])
    count = len(choices) if isinstance(choices, list) else 0
    reserve = 46 if event.get("dialogue_id") == "elder" else 8
    content_height = 36 + max(1, len(lines)) * line_height + 8 + count * 34 + reserve + 8
    return max(1, min(max(1, int(max_height)), 540, 100 + content_height))


def quest_display_entries(me: dict) -> list[dict]:
    """Return all active quest tracks without hiding one behind the other."""
    entries = []
    quest = me.get("quest") or {}
    if quest:
        target = max(0, int(quest.get("target", 0)))
        progress = min(
            target, max(0, int(quest.get("progress", 0))),
        )
        entries.append({
            "title": "Активное задание",
            "text": str(quest.get("text") or quest.get("id") or "Задание"),
            "progress": progress,
            "target": target,
        })
    story = me.get("story_quest") or {}
    if story:
        entries.append({
            "title": "Сюжетное задание",
            "text": str(story.get("text") or story.get("stage") or "Продолжить сюжет"),
            "progress": None,
            "target": None,
        })
    return entries


def _stack_map(me: dict) -> dict[str, int]:
    result = {}
    for row in me.get("inventory", []) or []:
        if isinstance(row, (list, tuple)) and len(row) == 2:
            item_id, amount = row
            if isinstance(item_id, str) and type(amount) is int and amount > 0:
                result[item_id] = amount
    result["gold"] = max(0, int(me.get("gold", result.get("gold", 0))))
    return result


class PixelUI:
    """Keyboard-only modal UI for the Pygame client."""

    def __init__(self, game):
        self.game = game
        self.stack: list[dict] = []
        self.active_entity = None
        self.active_npc = None
        self.dialog_event = None
        self.farm_data = None
        self.village_data = None
        self.toast = ""
        self.toast_until = 0.0
        self.side_panel: str | None = None
        self.activity_category_index = 0

    @property
    def modal(self):
        return self.stack[-1] if self.stack else None

    def notify(self, message: str):
        if message:
            self.toast = str(message)
            self.toast_until = pygame.time.get_ticks() / 1000.0 + 4.0

    def push(self, kind: str, **values):
        self.stack.append({"kind": kind, "cursor": 0, "scroll": 0, **values})

    def open(self, kind: str, **values):
        self.stack.clear()
        self.push(kind, **values)

    def close(self):
        if self.stack:
            self.stack.pop()

    def send(self, command: str, **payload):
        self.game.send_action(command, **payload)

    def on_message(self, packet: dict):
        kind = packet.get("t")
        if kind == "livestock":
            self.farm_data = packet
            self.update_entity_index()
            if self.modal and self.modal["kind"] in ("livestock", "entity"):
                self.modal["message"] = self.toast
        elif kind == "village":
            self.village_data = packet
            if self.modal and self.modal["kind"] == "village":
                self.modal["data"] = packet
        elif kind == "dialog":
            if packet.get("kind") == "trader":
                self.active_npc = {
                    "id": packet.get("npc_id"),
                    "name": packet.get("name", "Торговец"),
                    "profession_name": packet.get("specialty"),
                    "shop_category": packet.get("shop_category", "general"),
                }
                self.push(
                    "trade", name=packet.get("name", "Торговец"),
                    specialty=packet.get("specialty"),
                    shop_category=packet.get("shop_category", "general"),
                )
            else:
                self.dialog_event = packet
                if self.modal and self.modal["kind"] == "dialogue":
                    self.modal["event"] = packet
                    self.modal["cursor"] = 0
                else:
                    self.push("dialogue", event=packet)
        elif kind == "dialog_end":
            if self.modal and self.modal["kind"] == "dialogue":
                self.close()
            if packet.get("reason") == "finished":
                self.game.add_log("Разговор завершён.")
        elif kind == "entity":
            if self.active_entity:
                if self.active_entity.get("kind") == "livestock":
                    self.send("livestock", action="list")
                self.push("entity", entity=self.active_entity, info=packet)
            else:
                self.push("entity", entity={}, info=packet)
        elif kind == "shop":
            self.push(
                "shop", title=packet.get("title", "Магазин"),
                offers=packet.get("items", []),
            )
        elif kind == "result":
            message = packet.get("text", "")
            if message and self.modal:
                self.modal["message"] = str(message)

    def toggle_side_panel(self, tab=None):
        """Show statistics or quests without blocking movement."""
        if tab not in (None, "stats", "quests"):
            raise ValueError("Неизвестная боковая панель")
        if tab is None:
            self.side_panel = None if self.side_panel else "stats"
        elif self.side_panel == tab:
            self.side_panel = None
        else:
            self.side_panel = tab
        return self.side_panel

    def open_pause(self):
        """Open a local pause/settings overlay; the shared server keeps running."""
        self.side_panel = None
        self.open("pause", cursor=0)

    def open_journal(self):
        """Open the scrollable event journal, keeping the newest entries at the bottom."""
        self.open("journal", scroll=0)

    def open_activity_menu(self):
        """Open the character hub that contains inventory, crafting, farm and skills."""
        self.open(
            "activity_menu",
            category_index=self.activity_category_index,
        )

    def _pause_action(self, action):
        if action == "resume":
            self.close()
        elif action == "controls":
            self.push("controls", scroll=0)
        elif action == "sound":
            enabled = self.game._toggle_sound()
            self.notify("Звуки включены." if enabled else "Звуки выключены.")
        elif action == "fullscreen":
            fullscreen = self.game.toggle_fullscreen()
            self.notify("Полноэкранный режим." if fullscreen else "Оконный режим.")
        elif action == "quit":
            self.game.closed = True

    def _open_screen(self, kind, *, nested=False, **values):
        if nested:
            self.push(kind, **values)
        else:
            self.open(kind, **values)

    def open_inventory(self, *, nested=False):
        self._open_screen(
            "inventory", nested=nested, inventory_category="all",
        )

    def open_crafting(self, *, nested=False):
        self._open_screen(
            "crafting", nested=nested,
            tab="recipes", placing=False, message="",
        )

    def open_skills(self, *, nested=False):
        self._open_screen("skills", nested=nested, message="")

    def open_livestock(self, *, nested=False):
        level = (self.game.state or {}).get("level", {})
        if level.get("dungeon"):
            self.notify("Животными можно управлять только на поверхности.")
            return
        self.farm_data = None
        self._open_screen("livestock", nested=nested, message="")
        self.send("livestock", action="list")

    def _open_activity_category(self):
        modal = self.modal
        if not modal or modal.get("kind") != "activity_menu":
            return
        index = max(
            0, min(len(ACTIVITY_MENU_CATEGORIES) - 1,
                   int(modal.get("category_index", 0))),
        )
        self.activity_category_index = index
        category = ACTIVITY_MENU_CATEGORIES[index][0]
        openers = {
            "inventory": self.open_inventory,
            "crafting": self.open_crafting,
            "livestock": self.open_livestock,
            "skills": self.open_skills,
        }
        openers[category](nested=True)

    @staticmethod
    def _is_city_cat(entity):
        return entity.get("ch") == "m" and entity.get("job") == "city_pet"

    def _open_cat_actions(self, entity):
        self.open(
            "pet", name=entity.get("name", "Кошка"),
            target_id=entity.get("id"), affection=entity.get("pet_affection", 0),
        )

    def open_interaction(self):
        self.active_entity = None
        self.active_npc = None
        state = self.game.state or {}
        me = state.get("me", {})
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        targets = [
            entity for entity in state.get("entities", [])
            if int(entity.get("hp", 0)) > 0
            and max(abs(int(entity.get("x", 0)) - px),
                    abs(int(entity.get("y", 0)) - py)) <= 1
        ]
        targets.sort(key=lambda e: (
            max(abs(int(e.get("x", 0)) - px), abs(int(e.get("y", 0)) - py)),
            int(e.get("y", 0)), int(e.get("x", 0)), str(e.get("name", "")),
        ))
        # The server checks stairs before nearby entities; a plain interact is
        # also valid when the list is empty and produces the correct feedback.
        if len(targets) <= 1:
            self.active_entity = targets[0] if targets else None
            self.active_npc = self.active_entity
            if targets and self._is_city_cat(targets[0]):
                self._open_cat_actions(targets[0])
            else:
                self.send("interact", index=0)
            return
        self.open("interaction", targets=targets)

    def _selected(self, items):
        if not items:
            return None
        cursor = self.modal.get("cursor", 0)
        cursor = max(0, min(cursor, len(items) - 1))
        self.modal["cursor"] = cursor
        return items[cursor]

    def _items(self):
        me = (self.game.state or {}).get("me", {})
        counts = _stack_map(me)
        return [(key, count) for key, count in counts.items()
                if key in ITEMS and count > 0 and key != "gold"]

    @staticmethod
    def _inventory_category_for_item(item_id):
        info = ITEMS.get(item_id, {})
        if item_id in AMMO_ITEM_IDS:
            return "ammo"
        return {
            "weapon": "weapon",
            "armor": "armor",
            "tool": "tool",
            "consumable": "food",
            "material": "material",
        }.get(info.get("kind"), "other")

    def _inventory_tabs(self):
        stacks = self._items()
        counts = {category: 0 for category, _label in INVENTORY_CATEGORY_LABELS}
        counts["all"] = len(stacks)
        for item_id, _amount in stacks:
            counts[self._inventory_category_for_item(item_id)] += 1
        tabs = [
            (category, label, counts[category])
            for category, label in INVENTORY_CATEGORY_LABELS
            if category not in ("other", "armor") or counts[category] > 0
        ]
        return tabs

    def _inventory_items(self, category=None):
        category = category or (self.modal or {}).get("inventory_category", "all")
        stacks = self._items()
        if category == "all":
            return stacks
        return [
            (item_id, amount) for item_id, amount in stacks
            if self._inventory_category_for_item(item_id) == category
        ]

    def _set_inventory_category(self, category):
        if not self.modal or self.modal.get("kind") != "inventory":
            return
        available = {item[0] for item in self._inventory_tabs()}
        if category not in available:
            return
        self.modal["inventory_category"] = category
        self.modal["cursor"] = 0
        self.modal["scroll"] = 0

    def _cycle_inventory_category(self, direction):
        tabs = self._inventory_tabs()
        if not tabs:
            return
        categories = [item[0] for item in tabs]
        current = (self.modal or {}).get("inventory_category", "all")
        try:
            index = categories.index(current)
        except ValueError:
            index = 0
        self._set_inventory_category(
            categories[(index + direction) % len(categories)]
        )

    def _item_action(self):
        selected = self._selected(self._inventory_items())
        if not selected:
            return
        item_id, _count = selected
        info = ITEMS[item_id]
        if info.get("kind") in ("weapon", "armor", "tool") or item_id in CROP_SEED_TO_ID:
            self.send("equip", item=item_id)
        elif info.get("heal"):
            self.send("use", item=item_id)
        else:
            self.notify("С этим предметом нельзя выполнить действие из инвентаря.")

    def _recipes(self):
        return list(RECIPES.items())

    def _stations(self):
        return list(CRAFTING_STATIONS.items())

    def _has_station(self, station_id):
        state = self.game.state or {}
        me = state.get("me", {})
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        level = state.get("level", {})
        reach = CRAFTING_STATIONS.get(station_id, {}).get("range", 1)
        return any(
            item.get("type") == station_id
            and max(abs(int(item.get("x", -999)) - px),
                    abs(int(item.get("y", -999)) - py)) <= reach
            for item in level.get("structures", [])
        )

    def _recipe_status(self, recipe):
        me = (self.game.state or {}).get("me", {})
        counts = _stack_map(me)
        station_id = recipe.get("station")
        if station_id and not self._has_station(station_id):
            return f"Нужна станция: {CRAFTING_STATIONS.get(station_id, {}).get('name', station_id)}", False
        missing = [_name(item) for item, amount in recipe.get("ingredients", {}).items()
                   if counts.get(item, 0) < amount]
        if missing:
            return "Не хватает: " + ", ".join(missing), False
        return "Можно изготовить", True

    def _craft_action(self):
        modal = self.modal
        if modal.get("tab") == "recipes":
            selected = self._selected(self._recipes())
            if selected:
                recipe_id, recipe = selected
                status, allowed = self._recipe_status(recipe)
                if allowed:
                    self.send("craft", recipe=recipe_id)
                else:
                    self.notify(status)
        else:
            selected = self._selected(self._stations())
            if selected:
                modal["placing"] = True
                modal["message"] = (
                    f"Укажи соседнюю клетку для установки: {selected[1]['name']}"
                )

    def _direction(self, event):
        char = getattr(event, "unicode", "") or ""
        direction = direction_for_char(char)
        if direction is not None:
            return direction
        return direction_for_char(
            pygame.key.name(event.key),
        )

    def _skill_action(self, index):
        skills = list(SKILLS.items())
        if 0 <= index < len(skills):
            skill_id, skill = skills[index]
            me = (self.game.state or {}).get("me", {})
            level = int(me.get("level", 1))
            rank = int((me.get("skills") or {}).get(skill_id, 0))
            if level < skill.get("unlock_level", 1):
                self.notify(f"Навык откроется на уровне {skill['unlock_level']}.")
            elif rank >= skill.get("max_rank", 1):
                self.notify("Навык уже изучен максимально.")
            elif int(me.get("skill_points", 0)) <= 0:
                self.notify("Нет очков навыков.")
            else:
                self.send("skill", id=skill_id)

    def _trade_action(self, action, **payload):
        if self.active_npc and self.active_npc.get("id"):
            payload.setdefault("npc_id", self.active_npc["id"])
        self.send("trade", action=action, **payload)

    def _buy_livestock(self, species):
        if self.farm_data is None:
            self.send("livestock", action="list")
        self.send("livestock", action="buy", kind=species)

    def _livestock_index(self):
        selected = self._selected((self.farm_data or {}).get("animals", []))
        if selected is None:
            return None
        me = (self.game.state or {}).get("me", {})
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        return selected

    def _secondary(self):
        if not self.modal:
            return
        kind = self.modal["kind"]
        if kind == "livestock":
            self.send("livestock", action="feed_all")
        elif kind == "sell":
            selected = self._selected(self._items())
            if selected:
                self._trade_action("sell", item=selected[0], amount=selected[1])
        elif kind == "trade":
            self._trade_action("sell_meat")

    def _activate(self):
        if not self.modal:
            return
        kind = self.modal["kind"]
        if kind == "activity_menu":
            self._open_activity_category()
        elif kind == "inventory":
            self._item_action()
        elif kind == "crafting":
            self._craft_action()
        elif kind == "skills":
            self._skill_action(self.modal.get("cursor", 0))
        elif kind == "interaction":
            targets = self.modal.get("targets", [])
            target = self._selected(targets)
            if target:
                self.active_entity = target
                self.active_npc = target
                self.close()
                if self._is_city_cat(target):
                    self._open_cat_actions(target)
                    return
                targets_now = self.game.state.get("entities", [])
                me = self.game.state.get("me", {})
                px, py = int(me.get("x", 0)), int(me.get("y", 0))
                ordered = sorted(
                    [e for e in targets_now if int(e.get("hp", 0)) > 0
                     and max(abs(int(e.get("x", 0)) - px),
                             abs(int(e.get("y", 0)) - py)) <= 1],
                    key=lambda e: (
                        max(abs(int(e.get("x", 0)) - px),
                            abs(int(e.get("y", 0)) - py)),
                        int(e.get("y", 0)), int(e.get("x", 0)), str(e.get("name", "")),
                    ),
                )
                index = next((i for i, e in enumerate(ordered)
                              if (e.get("x"), e.get("y"), e.get("name")) ==
                                 (target.get("x"), target.get("y"), target.get("name"))), 0)
                self.send("interact", index=index)
        elif kind == "pet":
            options = (
                ("pet", "Погладить"),
                ("feed", "Покормить"),
                ("play", "Поиграть"),
            )
            selected = self._selected(options)
            if selected:
                self.send(
                    "pet", action=selected[0],
                    target_id=self.modal.get("target_id"),
                )
                self.close()
        elif kind == "livestock":
            animals = (self.farm_data or {}).get("animals", [])
            selected = self._selected(animals)
            if selected is not None:
                index = self.modal.get("cursor", 0)
                self.send("livestock", action="collect", index=index)
        elif kind == "sell":
            selected = self._selected(self._items())
            if selected:
                self._trade_action("sell", item=selected[0], amount=1)
        elif kind == "shop":
            offers = self.modal.get("offers", [])
            offer = self._selected(offers)
            if offer:
                self._trade_action("shop_buy", item=offer.get("id"))
        elif kind == "dialogue":
            choices = (self.modal.get("event") or {}).get("choices", [])
            choice = self._selected(choices)
            if choice:
                self.send("dialogue", choice=choice.get("id"))
        elif kind == "entity":
            entity = self.modal.get("entity", {})
            if entity.get("kind") == "livestock":
                index = self.modal.get("livestock_index")
                if type(index) is int:
                    self.send("livestock", action="collect", index=index)
        elif kind == "trade":
            me = self.game.state.get("me", {})
            actions = [
                action for action, _label
                in self._trade_options(self.modal, me.get("weapon_bonus", 0))
            ]
            selected = self._selected(actions)
            if selected:
                self._trade_action(selected)
        elif kind == "village":
            self.close()

    def _handle_modal_key(self, event):
        modal = self.modal
        kind = modal["kind"]
        key, char = normalize_pygame_event(event)
        lower = char.lower()
        if kind == "journal":
            if key == pygame.K_ESCAPE:
                self.close()
            elif lower == "k":
                modal["scroll"] = min(80, modal.get("scroll", 0) + 1)
            elif lower == "j":
                modal["scroll"] = max(0, modal.get("scroll", 0) - 1)
            return True
        if kind == "controls":
            rows = pygame_control_rows()
            if key == pygame.K_ESCAPE:
                self.close()
            elif lower == "k":
                modal["scroll"] = min(
                    len(rows) - 1, modal.get("scroll", 0) + 1,
                )
            elif lower == "j":
                modal["scroll"] = max(0, modal.get("scroll", 0) - 1)
            return True
        if kind == "pause":
            actions = ("resume", "controls", "sound", "fullscreen", "quit")
            if key == pygame.K_ESCAPE:
                self.close()
            elif lower == "k":
                modal["cursor"] = (modal.get("cursor", 0) - 1) % len(actions)
            elif lower == "j":
                modal["cursor"] = (modal.get("cursor", 0) + 1) % len(actions)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._pause_action(actions[modal.get("cursor", 0) % len(actions)])
            return True
        if kind == "activity_menu":
            categories_count = len(ACTIVITY_MENU_CATEGORIES)
            if key == pygame.K_ESCAPE or lower == HOTKEYS["inventory"].lower():
                self.close()
            elif lower == "h":
                modal["category_index"] = (
                    modal.get("category_index", 0) - 1
                ) % categories_count
                self.activity_category_index = modal["category_index"]
            elif lower == "l":
                modal["category_index"] = (
                    modal.get("category_index", 0) + 1
                ) % categories_count
                self.activity_category_index = modal["category_index"]
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._activate()
            return True
        close_shortcuts = {
            kind: {HOTKEYS["inventory"].lower()}
            for kind in ("inventory", "crafting", "skills", "livestock")
        }
        if (key == pygame.K_ESCAPE
                or lower in close_shortcuts.get(kind, set())):
            if kind == "dialogue":
                self.send("dialogue", choice="__close__")
            self.close()
            return True
        if kind == "dialogue":
            dialogue = modal.get("event") or {}
            choices = dialogue.get("choices", [])
            if lower == "v" and dialogue.get("dialogue_id") == "elder":
                self.village_data = None
                self.send("village")
                self.push("village", data=None)
            elif char.isdigit() and "1" <= char <= "9":
                idx = int(char) - 1
                if idx < len(choices):
                    self.send("dialogue", choice=choices[idx].get("id"))
            elif lower == "k":
                modal["cursor"] = max(0, modal.get("cursor", 0) - 1)
            elif lower == "j":
                modal["cursor"] = min(max(0, len(choices) - 1), modal.get("cursor", 0) + 1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True

        if kind == "crafting":
            # H selects recipes and L selects stations. While placing a
            # station, H/L retain their normal west/east direction meaning.
            if not modal.get("placing") and lower in ("h", "l"):
                target_tab = "recipes" if lower == "h" else "stations"
                if modal.get("tab") != target_tab:
                    modal["tab"] = target_tab
                    modal["cursor"] = 0
                return True
            if key == pygame.K_TAB:
                modal["tab"] = "stations" if modal.get("tab") == "recipes" else "recipes"
                modal["cursor"] = 0
                modal["placing"] = False
                return True
            if modal.get("placing"):
                direction = self._direction(event)
                if direction:
                    station = self._selected(self._stations())
                    if station:
                        self.send("build", station=station[0],
                                  dx=direction[0], dy=direction[1])
                    modal["placing"] = False
                    return True
                return True
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
                return True

        if kind == "inventory":
            if lower == "h":
                self._cycle_inventory_category(-1)
                return True
            if lower == "l":
                self._cycle_inventory_category(1)
                return True

        # Every modal list uses J/K; H/L remain reserved for inventory tabs.
        if kind == "village":
            if lower == "k":
                modal["scroll"] = max(0, modal.get("scroll", 0) - 1)
            elif lower == "j":
                modal["scroll"] = modal.get("scroll", 0) + 1
            return True

        if lower == "k":
            modal["cursor"] = max(0, modal.get("cursor", 0) - 1)
            return True
        if lower == "j":
            modal["cursor"] = modal.get("cursor", 0) + 1
            return True
        elif kind == "inventory":
            if key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_u):
                self._activate()
                return True
        elif kind == "skills":
            if char.isdigit() and "1" <= char <= "9":
                self._skill_action(int(char) - 1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "livestock":
            if char in ("1", "2", "3"):
                species = {"1": "chicken", "2": "cow", "3": "sheep"}[char]
                self.send("livestock", action="buy", kind=species)
            elif char == "f":
                self.send("livestock", action="feed", index=modal.get("cursor", 0))
            elif char == "F":
                self.send("livestock", action="feed_all")
            elif lower == "c":
                self.send("livestock", action="collect_all")
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "trade":
            me = self.game.state.get("me", {})
            options = self._trade_options(modal, me.get("weapon_bonus", 0))
            if lower in {"1", "2", "3", "4", "5"} and int(lower) <= len(options):
                self._trade_action(options[int(lower) - 1][0])
            elif lower == "x":
                self.push("sell")
            elif lower == "b":
                self._trade_action("shop")
            elif lower == "v" and self.active_npc and (
                    self.active_npc.get("elder") or self.active_npc.get("job") == "elder"):
                self.village_data = None
                self.send("village")
                self.push("village", data=None)
            elif lower == "5" and self.active_npc and self.active_npc.get("elder"):
                self._trade_action("quest")
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "sell":
            if lower == "x":
                self._secondary()
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "shop":
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "entity":
            entity = modal.get("entity", {})
            if lower == "f" and entity.get("kind") == "livestock":
                index = modal.get("livestock_index")
                if type(index) is int:
                    self.send("livestock", action="feed", index=index)
            elif lower == "m" and entity.get("kind") == "livestock":
                self.open_livestock()
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        elif kind == "village":
            return True
        elif kind in ("interaction", "pet"):
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                self._activate()
            return True
        return True

    def handle_key(self, event) -> bool:
        """Return True if the modal UI consumed the key event."""
        if not self.modal or event.type != pygame.KEYDOWN:
            return False
        return self._handle_modal_key(event)

    def _panel(self, surface, title, height=None):
        width = max(1, min(820, surface.get_width() - 36))
        max_height = max(1, surface.get_height() - 36)
        requested = 690 if height is None else max(1, int(height))
        height = max(1, min(690, max_height, requested))
        rect = pygame.Rect(
            (surface.get_width() - width) // 2,
            (surface.get_height() - height) // 2,
            width, height,
        )
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 135))
        surface.blit(shade, (0, 0))
        pygame.draw.rect(surface, (17, 23, 20), rect.move(5, 6), border_radius=14)
        pygame.draw.rect(surface, PANEL, rect, border_radius=12)
        pygame.draw.rect(surface, BORDER, rect, 3, border_radius=12)
        inner = rect.inflate(-10, -10)
        if inner.width > 0 and inner.height > 0:
            pygame.draw.rect(surface, (112, 81, 52), inner, 1, border_radius=8)
        pygame.draw.line(
            surface, (190, 149, 83),
            (rect.x + 18, rect.y + 51), (rect.right - 18, rect.y + 51), 2,
        )
        self._draw_line(
            surface, title, rect.x + 24, rect.y + 18,
            color=ACCENT, font=self.game.font,
            max_width=max(0, rect.width - 160),
        )
        self._draw_line(
            surface, "Esc: назад", rect.right - 112, rect.y + 18,
            color=MUTED, max_width=92,
        )
        return rect

    def _text(
        self, surface, value, x, y, color=TEXT, font=None,
        max_width=None, max_lines=None,
    ):
        font = font or self.game.small_font
        text = str(value)
        if max_width is None:
            lines = text.split("\n")
        else:
            max_width = max(0, int(max_width))
            if max_width <= 0:
                return []
            lines = []
            for paragraph in text.split("\n"):
                if not paragraph:
                    lines.append("")
                    continue
                remaining = (
                    max(0, int(max_lines) - len(lines))
                    if max_lines is not None else max(1, len(paragraph) + 1)
                )
                if remaining <= 0:
                    break
                lines.extend(wrap_ui_text(font, paragraph, max_width, remaining))
            if max_lines is not None:
                lines = lines[:max(0, int(max_lines))]
        line_height = font.get_linesize() + 2
        for index, line in enumerate(lines):
            rendered = font.render(line, True, color)
            surface.blit(rendered, (x, y + index * line_height))
        return lines

    def _draw_line(
        self, surface, value, x, y, color=TEXT, font=None, max_width=None,
    ):
        """Draw exactly one measured line, truncating rather than colliding."""
        font = font or self.game.small_font
        if max_width is None:
            max_width = surface.get_width() - int(x) - 8
        max_width = max(0, int(max_width))
        label = fit_control_label(font, value, max_width)
        rendered = font.render(label, True, color)
        return surface.blit(rendered, (int(x), int(y)))

    def _draw_control(self, surface, label, rect, color=PANEL_ALT):
        """Draw a control with its label centered in both axes."""
        pygame.draw.rect(surface, (45, 39, 31), rect.move(0, 2), border_radius=7)
        pygame.draw.rect(surface, color, rect, border_radius=7)
        pygame.draw.line(
            surface, (151, 117, 71),
            (rect.x + 5, rect.y + 2), (rect.right - 5, rect.y + 2), 1,
        )
        pygame.draw.rect(surface, BORDER, rect, 1, border_radius=7)
        label, text_rect = centered_control_label(self.game.small_font, label, rect)
        rendered = self.game.small_font.render(label, True, TEXT)
        surface.blit(rendered, text_rect)

    def _draw_activity_menu(self, surface, modal, left, top, width, height):
        """Draw four selectable sections in a compact horizontal category strip."""
        categories = ACTIVITY_MENU_CATEGORIES
        gap = 8
        card_width = max(1, (width - gap * (len(categories) - 1)) // len(categories))
        card_height = min(82, max(56, height // 2))
        card_top = top + max(0, (height - card_height - 56) // 2)
        selected = int(modal.get("category_index", 0)) % len(categories)

        for index, (_kind, label, _description) in enumerate(categories):
            rect = pygame.Rect(
                left + index * (card_width + gap), card_top,
                card_width, card_height,
            )
            is_selected = index == selected
            pygame.draw.rect(
                surface, (35, 30, 24), rect.move(0, 3), border_radius=8,
            )
            pygame.draw.rect(
                surface,
                (119, 83, 43) if is_selected else PANEL_ALT,
                rect, border_radius=8,
            )
            pygame.draw.rect(
                surface, ACCENT if is_selected else BORDER,
                rect, 2 if is_selected else 1, border_radius=8,
            )
            label_text = fit_control_label(
                self.game.tiny_font, label, max(0, rect.width - 10),
            )
            rendered = self.game.tiny_font.render(label_text, True, TEXT)
            surface.blit(rendered, rendered.get_rect(center=rect.center))

        description = categories[selected][2]
        lines = wrap_ui_text(
            self.game.small_font, description, width, 3,
        )
        line_height = self.game.small_font.get_linesize() + 2
        description_top = card_top + card_height + 18
        for index, line in enumerate(lines):
            rendered = self.game.small_font.render(line, True, MUTED)
            surface.blit(
                rendered,
                rendered.get_rect(
                    center=(left + width // 2, description_top + index * line_height),
                ),
            )

    def draw(self, surface):
        if not self.modal:
            if self.side_panel:
                self._draw_side_panel(surface)
            if self.toast and pygame.time.get_ticks() / 1000.0 < self.toast_until:
                width = max(0, surface.get_width() - 48)
                label = fit_control_label(self.game.small_font, self.toast, width)
                rendered = self.game.small_font.render(label, True, TEXT)
                rect = rendered.get_rect(midbottom=(surface.get_width() // 2,
                                                    surface.get_height() - 12))
                bg = rect.inflate(24, 14)
                pygame.draw.rect(surface, PANEL, bg, border_radius=8)
                pygame.draw.rect(surface, BORDER, bg, 1, border_radius=8)
                surface.blit(rendered, rect)
            return

        modal = self.modal
        kind = modal["kind"]
        titles = {
            "journal": "Журнал событий",
            "activity_menu": "Меню персонажа",
            "pause": "Пауза и настройки",
            "controls": "Управление",
            "inventory": "Рюкзак", "crafting": "Ремесло",
            "skills": "Книга навыков", "livestock": "Ферма",
            "interaction": "Взаимодействие", "pet": "Кошка",
            "dialogue": "Разговор",
            "trade": "Торговля", "sell": "Продажа предметов",
            "shop": "Магазин", "entity": "Информация",
            "village": "Состояние деревни",
        }
        panel_height = 300 if kind == "activity_menu" else None
        if kind == "dialogue":
            panel_width = max(1, min(820, surface.get_width() - 36))
            panel_height = dialogue_panel_height(
                modal.get("event") or {}, panel_width,
                self.game.small_font, max(1, surface.get_height() - 36),
            )
        rect = self._panel(surface, titles.get(kind, "Everwild"), height=panel_height)
        left, top = rect.x + 24, rect.y + 62
        width = max(0, rect.width - 48)
        height = max(0, rect.height - 100)
        row_h = 44
        me = (self.game.state or {}).get("me", {})
        counts = _stack_map(me)

        if kind == "journal":
            self._draw_journal(surface, modal, left, top, width, height)
        elif kind == "activity_menu":
            self._draw_activity_menu(surface, modal, left, top, width, height)
        elif kind == "pause":
            self._draw_pause(surface, modal, left, top, width, height)
        elif kind == "controls":
            self._draw_controls(surface, modal, left, top, width, height)
        elif kind == "inventory":
            self._draw_inventory(surface, modal, left, top, width, height, row_h, me, counts)
        elif kind == "crafting":
            self._draw_crafting(surface, modal, left, top, width, height, row_h, counts)
        elif kind == "skills":
            self._draw_skills(surface, modal, left, top, width, height, row_h, me)
        elif kind == "livestock":
            self._draw_livestock(surface, modal, left, top, width, height, row_h)
        elif kind == "interaction":
            self._draw_interaction(surface, modal, left, top, width, height, row_h)
        elif kind == "pet":
            self._draw_pet(surface, modal, left, top, width, height, row_h)
        elif kind == "dialogue":
            self._draw_dialogue(surface, modal, left, top, width, height, row_h)
        elif kind == "trade":
            self._draw_trade(surface, modal, left, top, width, height, row_h, me)
        elif kind == "sell":
            self._draw_sell(surface, modal, left, top, width, height, row_h, counts)
        elif kind == "shop":
            self._draw_shop(surface, modal, left, top, width, height, row_h, counts)
        elif kind == "entity":
            self._draw_entity(surface, modal, left, top, width, height)
        elif kind == "village":
            self._draw_village(surface, modal, left, top, width, height)

        footer = (
            "J/K: прокрутка · Esc: назад"
            if kind in ("journal", "village", "controls") else
            "H/L: категория · Enter: открыть · Esc/I: назад"
            if kind == "activity_menu" else
            "J/K: выбор · Enter: действие · Esc: назад"
            if kind == "pause" else
            "Enter: действие    H/L: категория    J/K: выбор    Esc/I: к разделам"
            if kind == "inventory" else
            "Enter: продать одну    X: продать стопку    J/K: выбор    Esc: назад"
            if kind == "sell" else
            "J/K: выбор · Enter: действие · Esc/I: к разделам"
            if kind in ("crafting", "skills", "livestock") else
            "Enter: действие    J/K: выбор    Esc: назад"
        )
        if kind == "shop":
            footer = "Enter: купить предмет · J/K: выбор · Esc: назад"
        footer_text = modal.get("message") or self.toast or footer
        self._draw_line(
            surface, footer_text, left, rect.bottom - 32,
            color=WARN if modal.get("message") else MUTED,
            max_width=width,
        )

    def _draw_journal(self, surface, modal, left, top, width, height):
        """Show retained events in a clipped, width-aware scrolling viewport."""
        logs = list(self.game.logs[-80:])
        line_height = self.game.tiny_font.get_linesize() + 4
        if width <= 0 or height <= 0:
            return
        visible_rows = max(1, height // line_height)
        max_scroll = max(0, len(logs) - visible_rows)
        scroll = max(0, min(max_scroll, int(modal.get("scroll", 0))))
        modal["scroll"] = scroll
        end = len(logs) - scroll
        start = max(0, end - visible_rows)
        content = pygame.Rect(left, top, width, min(height, visible_rows * line_height))
        previous_clip = surface.get_clip()
        surface.set_clip(previous_clip.clip(content))
        for row, line in enumerate(logs[start:end]):
            color = self.game._log_color(line)
            font = (
                getattr(self.game, "bold_tiny_font", None)
                if self.game._log_bold(line) else None
            ) or self.game.tiny_font
            self._draw_line(
                surface, str(line), left + 4, top + row * line_height,
                color=color, font=font, max_width=max(0, width - 8),
            )
        surface.set_clip(previous_clip)
        if logs:
            hint = f"{end}/{len(logs)}"
            hint_surface = self.game.tiny_font.render(hint, True, MUTED)
            surface.blit(hint_surface, (
                max(left, left + width - hint_surface.get_width()),
                min(top + height - line_height, surface.get_height() - line_height),
            ))

    def _draw_controls(self, surface, modal, left, top, width, height):
        """Draw a clipped, scrollable keyboard reference inside the pause menu."""
        rows = pygame_control_rows()
        if width <= 0 or height <= 0:
            return

        key_font = self.game.small_font
        description_font = self.game.small_font
        line_height = max(
            key_font.get_linesize(), description_font.get_linesize(),
        ) + 5
        visible_rows = max(1, height // line_height)
        hint_height = self.game.tiny_font.get_linesize() + 5
        show_hint = (
            len(rows) > visible_rows
            and height >= line_height + hint_height
        )
        if show_hint:
            visible_rows = max(1, (height - hint_height) // line_height)
        max_scroll = max(0, len(rows) - visible_rows)
        scroll = max(0, min(max_scroll, int(modal.get("scroll", 0))))
        modal["scroll"] = scroll

        key_width = min(132, max(76, width // 4))
        description_x = left + key_width + 12
        description_width = max(0, width - key_width - 12)
        content_height = min(height, visible_rows * line_height)
        content = pygame.Rect(left, top, width, content_height)
        previous_clip = surface.get_clip()
        surface.set_clip(previous_clip.clip(content))
        for row, (keys, description) in enumerate(
            rows[scroll:scroll + visible_rows]
        ):
            y = top + row * line_height
            self._draw_line(
                surface, keys, left + 2, y, color=ACCENT,
                font=key_font, max_width=max(0, key_width - 8),
            )
            self._draw_line(
                surface, description, description_x, y, color=TEXT,
                font=description_font, max_width=description_width,
            )
        surface.set_clip(previous_clip)

        if show_hint:
            hint = f"{scroll + 1}–{min(len(rows), scroll + visible_rows)} / {len(rows)}"
            hint_surface = self.game.tiny_font.render(hint, True, MUTED)
            hint_top = top + height - hint_height
            surface.blit(
                hint_surface,
                hint_surface.get_rect(
                    midright=(left + width - 2, hint_top + hint_height // 2),
                ),
            )

    def _pause_items(self):
        return (
            ("Продолжить", "resume"),
            ("Управление", "controls"),
            (f"Звуки: {'Вкл.' if self.game.sound_enabled else 'Выкл.'}", "sound"),
            (f"Экран: {'Полный' if self.game.fullscreen else 'Оконный'}", "fullscreen"),
            ("Выйти из игры", "quit"),
        )

    def _draw_pause(self, surface, modal, left, top, width, height):
        items = self._pause_items()
        note_height = 36
        min_row_height = 34
        if height < len(items) * min_row_height + note_height:
            self._draw_line(
                surface, "Увеличь окно, чтобы показать все настройки.",
                left, top + 8, color=WARN, max_width=width,
            )
            return

        row_height = min(54, (height - note_height) // len(items))
        button_height = max(24, row_height - 7)
        cursor = modal.get("cursor", 0) % len(items)
        modal["cursor"] = cursor
        for index, (label, action) in enumerate(items):
            rect = pygame.Rect(
                left, top + index * row_height, width, button_height,
            )
            self._draw_control(
                surface, label, rect,
                color=(119, 83, 43) if index == cursor else PANEL_ALT,
            )
        self._draw_line(
            surface,
            "Управление и время мира продолжаются на сервере, пока открыто это меню.",
            left, top + height - 22, color=WARN, max_width=width,
        )

    def _draw_side_panel(self, surface):
        state = self.game.state or {}
        me = state.get("me", {})
        tab = self.side_panel or "stats"
        width = min(330, max(1, surface.get_width() - 24),
                    max(250, surface.get_width() // 3))
        small_font = self.game.small_font
        line_height = small_font.get_linesize() + 2
        content_width = max(0, width - 32)

        if tab == "stats":
            inventory_count = sum(
                max(0, int(row[1])) for row in me.get("inventory", [])
                if isinstance(row, (list, tuple)) and len(row) == 2
            )
            rows = [
                (f"Персонаж: {me.get('name', self.game.name)}", TEXT),
                (f"Уровень: {me.get('level', 1)}", TEXT),
                (f"Здоровье: {me.get('hp', 0)}/{me.get('maxhp', 1)}", TEXT),
                (f"Опыт: {me.get('xp', 0)}/{me.get('xp_next', 0)}", TEXT),
                (f"Убийства: {me.get('kills', 0)}", TEXT),
                (f"Золото: {me.get('gold', 0)}", TEXT),
                (f"Предметов в рюкзаке: {inventory_count}", TEXT),
            ]
        else:
            entries = quest_display_entries(me)
            rows = []
            for entry in entries:
                rows.append((entry["title"], ACCENT))
                lines = wrap_ui_text(small_font, entry["text"], content_width, 64)
                rows.extend((line, TEXT) for line in lines)
                if entry["progress"] is not None:
                    rows.append((
                        f"Прогресс: {entry['progress']}/{entry['target']}",
                        GOOD,
                    ))
                rows.append(("", MUTED))
            if not entries:
                rows.append(("Активных заданий нет.", MUTED))
            completed = (
                len(me.get("quests_done", []))
                + len(me.get("story_quests_done", []))
            )
            rows.extend((("", MUTED), (f"Выполнено заданий: {completed}", TEXT)))

        requested_height = 96 + max(1, len(rows)) * line_height
        height = min(
            380, max(1, surface.get_height() - 80),
            max(150, requested_height),
        )
        x = max(12, surface.get_width() - width - 16)
        y = min(64, max(4, surface.get_height() - height - 4))
        rect = pygame.Rect(x, y, width, height)
        pygame.draw.rect(surface, (17, 24, 21), rect, border_radius=10)
        pygame.draw.rect(surface, BORDER, rect, 2, border_radius=10)
        self._draw_line(
            surface, "Статистика" if tab == "stats" else "Задания",
            rect.x + 16, rect.y + 12, color=ACCENT,
            font=self.game.font, max_width=max(0, rect.width - 118),
        )
        self._draw_line(
            surface, "Tab/Esc", rect.right - 76, rect.y + 18,
            color=MUTED, max_width=64,
        )
        tab_y = rect.y + 44
        tab_w = max(1, (rect.width - 42) // 2)
        self._draw_control(
            surface, "1 · Статистика",
            pygame.Rect(rect.x + 14, tab_y, tab_w, 30),
            color=(119, 83, 43) if tab == "stats" else PANEL_ALT,
        )
        self._draw_control(
            surface, "2 · Задания",
            pygame.Rect(rect.x + 20 + tab_w, tab_y, tab_w, 30),
            color=(119, 83, 43) if tab == "quests" else PANEL_ALT,
        )

        content_top = tab_y + 42
        content_bottom = rect.bottom - 10
        content = pygame.Rect(
            rect.x + 12, content_top, max(0, rect.width - 24),
            max(0, content_bottom - content_top),
        )
        previous_clip = surface.get_clip()
        surface.set_clip(previous_clip.clip(content))
        y = content_top
        for line, color in rows:
            if y + small_font.get_linesize() > content_bottom:
                break
            if line:
                self._draw_line(
                    surface, line, rect.x + 16, y,
                    color=color, max_width=content_width,
                )
            y += line_height
        surface.set_clip(previous_clip)
        return rect

    def _draw_rows(self, surface, rows, left, top, width, height, row_h, modal):
        """Render a clipped list with reserved columns and measured one-line text."""
        width = max(0, int(width))
        height = max(0, int(height))
        small_font = self.game.small_font
        line_height = small_font.get_linesize()
        has_details = any(detail for _label, detail, _status in rows)
        minimum_row_height = line_height * 2 + 8 if has_details else line_height + 8
        row_height = max(int(row_h), minimum_row_height)
        max_rows = height // row_height
        cursor = max(0, min(modal.get("cursor", 0), max(0, len(rows) - 1)))
        modal["cursor"] = cursor
        if width <= 0 or max_rows <= 0 or not rows:
            modal["scroll"] = 0
            return

        first = max(0, min(cursor - max_rows // 2, len(rows) - max_rows))
        modal["scroll"] = first
        viewport = pygame.Rect(left, top, width, min(height, max_rows * row_height))
        previous_clip = surface.get_clip()
        surface.set_clip(previous_clip.clip(viewport))
        for offset, row in enumerate(rows[first:first + max_rows]):
            index = first + offset
            y = top + offset * row_height
            chosen = index == cursor
            row_rect = pygame.Rect(left, y, width, row_height - 4)
            pygame.draw.rect(surface, PANEL_ALT if chosen else BG, row_rect, border_radius=6)
            if chosen:
                pygame.draw.rect(surface, ACCENT, row_rect, 1, border_radius=6)
            label, detail, status = row
            status_width = min(220, width // 2) if status else 0
            label_width = max(0, width - 24 - status_width - (8 if status else 0))
            label_y, detail_y = centered_row_text_positions(
                small_font, row_rect, has_detail=bool(detail),
            )
            self._draw_line(
                surface, label, left + 12, label_y,
                color=ACCENT if chosen else TEXT, max_width=label_width,
            )
            if status:
                status_text = fit_control_label(small_font, status, max(0, status_width))
                status_surface = small_font.render(
                    status_text, True,
                    GOOD if status in ("Можно изготовить", "Готово") else WARN,
                )
                surface.blit(
                    status_surface,
                    (left + width - 12 - status_surface.get_width(), label_y),
                )
            if detail:
                self._draw_line(
                    surface, detail, left + 12, detail_y,
                    color=MUTED, max_width=max(0, width - 24),
                )
        surface.set_clip(previous_clip)

    def _draw_inventory(self, surface, modal, left, top, width, height, row_h, me, counts):
        tabs = self._inventory_tabs()
        available_categories = {category for category, _label, _count in tabs}
        if modal.get("inventory_category", "all") not in available_categories:
            modal["inventory_category"] = "all"
            modal["cursor"] = 0
            modal["scroll"] = 0

        tab_layout, tab_rows = inventory_tab_layout(
            tabs, left, top - 2, width, self.game.small_font,
        )
        active_category = modal.get("inventory_category", "all")
        for category, label, rect in tab_layout:
            self._draw_control(
                surface, label, rect,
                color=(119, 83, 43) if category == active_category else PANEL_ALT,
            )

        layout = inventory_content_layout(top, height, tab_rows)
        list_top = layout["list_top"]
        list_height = layout["list_height"]
        detail_top = layout["detail_top"]
        detail_height = layout["detail_height"]
        stacks = self._inventory_items()

        if stacks and list_height > 0:
            row_height = 50
            max_rows = max(1, list_height // row_height)
            cursor = max(0, min(int(modal.get("cursor", 0)), len(stacks) - 1))
            modal["cursor"] = cursor
            first = max(0, min(cursor - max_rows // 2, len(stacks) - max_rows))
            modal["scroll"] = first
            for visible_index, (item_id, amount) in enumerate(stacks[first:first + max_rows]):
                index = first + visible_index
                y = list_top + visible_index * row_height
                selected = index == cursor
                rect = pygame.Rect(left, y, width, row_height - 5)
                pygame.draw.rect(surface, PANEL_ALT if selected else BG, rect, border_radius=6)
                if selected:
                    pygame.draw.rect(surface, ACCENT, rect, 1, border_radius=6)

                info = ITEMS[item_id]
                category = self._inventory_category_for_item(item_id)
                category_label = dict(INVENTORY_CATEGORY_LABELS).get(category, "Прочее")
                equipped = (
                    (info.get("kind") == "weapon" and item_id == me.get("weapon"))
                    or (info.get("kind") == "armor" and item_id == me.get("armor"))
                    or (info.get("kind") == "tool" and item_id == me.get("tool"))
                )
                meta = category_label + (" · экипировано" if equipped else "")
                row = inventory_row_layout(
                    self.game.small_font, self.game.tiny_font,
                    info["name"], amount, meta, rect,
                )
                surface.blit(
                    self.game.small_font.render(row["name"], True, ACCENT if selected else TEXT),
                    row["name_pos"],
                )
                surface.blit(
                    self.game.small_font.render(row["quantity"], True, ACCENT),
                    row["quantity_pos"],
                )
                surface.blit(
                    self.game.tiny_font.render(row["meta"], True, GOOD if equipped else MUTED),
                    row["meta_pos"],
                )
        elif not stacks:
            message = "Рюкзак пуст." if not self._items() else "В этой категории пока нет предметов."
            self._text(surface, message, left + 4, list_top + 8,
                       color=MUTED, max_width=width - 8)
        else:
            self._text(surface, "Увеличь окно, чтобы увидеть список предметов.",
                       left + 4, list_top + 8, color=MUTED,
                       max_width=width - 8)

        if detail_height > 0:
            detail_rect = pygame.Rect(left, detail_top, width, detail_height)
            pygame.draw.rect(surface, BG, detail_rect, border_radius=7)
            pygame.draw.rect(surface, BORDER, detail_rect, 1, border_radius=7)
            if stacks:
                cursor = max(0, min(int(modal.get("cursor", 0)), len(stacks) - 1))
                item_id = stacks[cursor][0]
                info = ITEMS[item_id]
                line_height = self.game.small_font.get_linesize() + 2
                extra = None
                if info.get("kind") == "weapon":
                    atk = info.get("atk", (0, 0))
                    extra = f"Урон {atk[0]}–{atk[1]} · дальность {info.get('range', 1)}"
                    if info.get("ammo"):
                        extra += f" · боеприпасы: {counts.get(info['ammo'], 0)}"
                elif info.get("kind") == "armor":
                    extra = f"Защита +{info.get('defense', 0)}"
                elif item_id == "watering_can":
                    extra = f"Воды: {me.get('water', 0)}/5"
                extra_height = self.game.small_font.get_linesize() if extra else 0
                description_budget = max(1, (detail_height - 16 - extra_height - 6) // line_height)
                desc_lines = wrap_ui_text(
                    self.game.small_font, info.get("desc", ""),
                    max(0, width - 24), description_budget,
                )
                for line_index, line in enumerate(desc_lines):
                    rendered = self.game.small_font.render(line, True, MUTED)
                    surface.blit(rendered, (left + 12, detail_top + 8 + line_index * line_height))
                if extra:
                    extra_surface = self.game.small_font.render(
                        fit_control_label(self.game.small_font, extra, max(0, width - 24)),
                        True, ACCENT,
                    )
                    surface.blit(extra_surface, (
                        left + 12,
                        detail_top + detail_height - extra_surface.get_height() - 8,
                    ))
            else:
                self._text(surface, "Выбери предмет, чтобы посмотреть описание.",
                           left + 12, detail_top + 10, color=MUTED,
                           max_width=width - 24)

    def _draw_crafting(self, surface, modal, left, top, width, height, row_h, counts):
        tab = modal.get("tab", "recipes")
        tab_y = top - 2
        gap = 12
        tab_width = max(1, (width - gap) // 2)
        self._draw_control(
            surface, "Рецепты [H]",
            pygame.Rect(left, tab_y, tab_width, 30),
            color=(119, 83, 43) if tab == "recipes" else PANEL_ALT,
        )
        self._draw_control(
            surface, "Станции [L]",
            pygame.Rect(left + tab_width + gap, tab_y, tab_width, 30),
            color=(119, 83, 43) if tab == "stations" else PANEL_ALT,
        )
        if height < 150:
            self._draw_line(
                surface, "Увеличь окно, чтобы увидеть список.",
                left, top + 42, color=MUTED, max_width=width,
            )
            return
        if tab == "recipes":
            rows = []
            for _rid, recipe in self._recipes():
                status, _allowed = self._recipe_status(recipe)
                ingredients = ", ".join(f"{_name(k)} ×{v}" for k, v in recipe.get("ingredients", {}).items())
                station = CRAFTING_STATIONS.get(recipe.get("station"), {}).get("name", "Не требуется")
                category = RECIPE_CATEGORIES.get(recipe.get("category"), "Разное")
                label = f"{recipe['name']} → {_name(recipe['result'])} ×{recipe.get('amount', 1)}"
                rows.append((label, f"{ingredients} · Станция: {station} · Категория: {category}", status))
        else:
            rows = []
            structures = (self.game.state or {}).get("level", {}).get("structures", [])
            for station_id, station in self._stations():
                installed = sum(1 for item in structures if item.get("type") == station_id)
                cost = ", ".join(f"{_name(k)} ×{v}" for k, v in station.get("cost", {}).items())
                rows.append((station["name"], f"Материалы: {cost} · Радиус: {station.get('range', 1)}",
                             f"Установлено: {installed}"))
        self._draw_rows(
            surface, rows, left, top + 38, width,
            max(0, height - 100), row_h, modal,
        )
        if modal.get("placing"):
            self._draw_line(
                surface, "Установка: HJKL · Esc отмена.",
                left, top + height - 45, color=ACCENT, max_width=width,
            )

    def _draw_skills(self, surface, modal, left, top, width, height, row_h, me):
        rows = []
        for skill_id, skill in SKILLS.items():
            rank = int((me.get("skills") or {}).get(skill_id, 0))
            unlock = skill.get("unlock_level", 1)
            status = (f"Откроется на уровне {unlock}" if int(me.get("level", 1)) < unlock
                      else "Максимальный ранг" if rank >= skill.get("max_rank", 1)
                      else "Доступно" if int(me.get("skill_points", 0)) > 0
                      else "Нет очков навыков")
            rows.append((f"{skill['name']}  [{rank}/{skill.get('max_rank', 1)}]",
                         skill.get("desc", ""), status))
        xp_next = int(me.get("xp_next", 20))
        self._draw_line(
            surface,
            f"Уровень {me.get('level', 1)} · Опыт {me.get('xp', 0)}/{xp_next} · Очки навыков {me.get('skill_points', 0)}",
            left, top, color=ACCENT, max_width=width,
        )
        if height < 150:
            self._draw_line(
                surface, "Увеличь окно, чтобы увидеть список навыков.",
                left, top + 36, color=MUTED, max_width=width,
            )
            return
        self._draw_rows(
            surface, rows, left, top + 38, width,
            max(0, height - 100), row_h, modal,
        )

    def _draw_livestock(self, surface, modal, left, top, width, height, row_h):
        farm = self.farm_data or {}
        animals = farm.get("animals", [])
        self._draw_line(
            surface,
            f"Золото: {farm.get('gold', 0)} · Сено: {farm.get('hay', 0)} · "
            f"Животные: {len(animals)}/{farm.get('max', MAX_LIVESTOCK)}",
            left, top, color=ACCENT, max_width=width,
        )
        if height < 160:
            self._draw_line(
                surface, "Увеличь окно, чтобы увидеть ферму.",
                left, top + 36, color=MUTED, max_width=width,
            )
            return
        rows = []
        for animal in animals:
            status = animal.get("status") or ("Готово к сбору" if animal.get("ready") else
                                               "Накормлено" if animal.get("fed") else "Голодно")
            rows.append((f"{animal.get('name', animal.get('kind', 'Животное'))}  ({animal.get('x')},{animal.get('y')})",
                         f"Прогресс: {animal.get('product_progress', 0)}", status))
        self._draw_rows(
            surface, rows, left, top + 38, width,
            max(0, height - 130), row_h, modal,
        )
        prices = farm.get("prices", {})
        buy = "Покупка: " + " · ".join(
            f"{key} — {prices.get(key, {}).get('name', LIVESTOCK[key]['name'])} "
            f"({prices.get(key, {}).get('price', LIVESTOCK[key]['price'])} зол.)"
            for key in ("chicken", "cow", "sheep"))
        self._draw_line(
            surface, buy, left, top + height - 78,
            color=MUTED, font=self.game.tiny_font, max_width=width,
        )
        self._draw_line(
            surface,
            "1/2/3 купить · F кормить всех · C собрать всё · f кормить выбранное · Enter собрать",
            left, top + height - 50, color=ACCENT,
            font=self.game.tiny_font, max_width=width,
        )

    def _draw_interaction(self, surface, modal, left, top, width, height, row_h):
        rows = []
        for entity in modal.get("targets", []):
            relation = entity.get("att", "neutral")
            relation_text = {"hostile": "Враждебное", "friendly": "Дружественное",
                             "neutral": "Нейтральное", "owned": "Твоё"}.get(relation, relation)
            rows.append((entity.get("name", "Существо"),
                         f"{entity.get('kind', 'существо')} · {relation_text} · HP {entity.get('hp', 0)}/{entity.get('maxhp', 1)}",
                         ""))
        self._draw_rows(
            surface, rows, left, top, width, max(0, height - 8), row_h, modal,
        )

    def _draw_pet(self, surface, modal, left, top, width, height, row_h):
        name = modal.get("name", "Кошка")
        affection = max(0, int(modal.get("affection", 0)))
        self._draw_line(
            surface, f"{name} смотрит на тебя и ждёт внимания.",
            left, top, color=ACCENT, font=self.game.font, max_width=width,
        )
        self._draw_line(
            surface,
            f"Доверие: {affection}/100 · Корм: рыба, мясо, молоко, яйцо или хлеб.",
            left, top + 38, color=MUTED, max_width=width,
        )
        if height < 150:
            self._draw_line(
                surface, "Увеличь окно, чтобы увидеть действия.",
                left, top + 68, color=MUTED, max_width=width,
            )
            return
        rows = [
            ("Погладить", "Кошка замурлычет", ""),
            ("Покормить", "Потрать одну порцию еды из рюкзака", ""),
            ("Поиграть", "Кошка немного побудет рядом", ""),
        ]
        self._draw_rows(
            surface, rows, left, top + 78, width,
            max(0, height - 82), row_h, modal,
        )

    def _draw_dialogue(self, surface, modal, left, top, width, height, row_h):
        event = modal.get("event") or {}
        self._draw_line(
            surface, event.get("name", "Житель"), left, top,
            color=ACCENT, font=self.game.font, max_width=width,
        )
        choices = event.get("choices", [])
        choices = choices if isinstance(choices, list) else []
        line_height = self.game.small_font.get_linesize() + 2
        elder = event.get("dialogue_id") == "elder"
        bottom_reserve = 46 if elder else 8
        choice_row_height = 34
        text_budget = (
            height - 36 - 8 - len(choices) * choice_row_height
            - bottom_reserve - 8
        )
        max_text_lines = max(1, min(64, text_budget // max(1, line_height)))
        text_lines = wrap_ui_text(
            self.game.small_font, event.get("text", ""),
            max(0, width - 12), max_text_lines,
        )
        text_top = top + 36
        for index, line in enumerate(text_lines):
            self._draw_line(
                surface, line, left, text_top + index * line_height,
                color=TEXT, max_width=max(0, width - 12),
            )
        choice_top = text_top + max(1, len(text_lines)) * line_height + 8
        choice_height = max(0, height - (choice_top - top) - bottom_reserve - 8)
        rows = [(f"{i + 1}. {choice.get('text', '')}", "", "")
                for i, choice in enumerate(choices)]
        self._draw_rows(
            surface, rows, left, choice_top, width,
            choice_height, choice_row_height, modal,
        )
        if elder:
            button_width = min(230, max(1, width))
            self._draw_control(
                surface, "V: состояние деревни",
                pygame.Rect(left, top + height - 38, button_width, 30),
            )

    @staticmethod
    def _trade_options(modal, weapon_bonus=0):
        """Return only actions supported by this merchant and current upgrades."""
        category = modal.get("shop_category", "general")
        options = {
            "weapons": (
                ("shop", "Открыть оружейную лавку"),
                ("upgrade_weapon", "Улучшить оружие"),
                ("sell_meat", "Продать всё мясо"),
            ),
            "armor": (
                ("shop", "Открыть доспешную лавку"),
                ("sell_meat", "Продать всё мясо"),
            ),
            "food": (
                ("shop", "Открыть лавку провизии"),
                ("buy_potion", "Купить зелье лечения"),
                ("sell_meat", "Продать всё мясо"),
            ),
            "materials": (
                ("shop", "Открыть лавку материалов"),
                ("sell_meat", "Продать всё мясо"),
            ),
            "tools": (
                ("shop", "Открыть лавку инструментов"),
                ("sell_meat", "Продать всё мясо"),
            ),
        }
        selected = options.get(category, (
            ("buy_potion", "Купить зелье лечения (+12 HP)"),
            ("upgrade_weapon", "Улучшить оружие · +1 к урону"),
            ("sell_meat", "Продать всё мясо"),
            ("shop", "Открыть магазин"),
        ))
        if weapon_bonus >= game_data.MAX_WEAPON_UPGRADE:
            selected = tuple(
                (action, label) for action, label in selected
                if action != "upgrade_weapon"
            )
        return selected

    def _draw_trade(self, surface, modal, left, top, width, height, row_h, me):
        title = modal.get("specialty") or "Торговец"
        self._draw_line(
            surface, f"{title}: {modal.get('name', 'Житель')}",
            left, top, color=ACCENT, font=self.game.font, max_width=width,
        )
        self._draw_line(
            surface,
            f"Золото: {me.get('gold', 0)} · Оружие +{me.get('weapon_bonus', 0)} · Доспех +{me.get('armor_defense', 0)}",
            left, top + 38, color=MUTED, max_width=width,
        )
        options = self._trade_options(modal, me.get("weapon_bonus", 0))
        rows = [
            (f"{index}. {label}", "", "")
            for index, (_action, label) in enumerate(options, 1)
        ]
        self._draw_rows(
            surface, rows, left, top + 82, width,
            max(0, height - 150), row_h, modal,
        )
        self._draw_line(
            surface,
            "J/K: выбор · Enter: выполнить · 1–5: быстрый выбор · X: продажа · B: магазин",
            left, top + height - 48, color=MUTED,
            font=self.game.tiny_font, max_width=width,
        )
        if self.active_npc and (
            self.active_npc.get("elder") or self.active_npc.get("job") == "elder"
        ):
            self._draw_line(
                surface, "V: обзор деревни · 5: задание",
                left, top + height - 25, color=MUTED,
                font=self.game.tiny_font, max_width=width,
            )

    def _draw_sell(self, surface, modal, left, top, width, height, row_h, counts):
        stacks = [(item, amount) for item, amount in counts.items()
                  if item in ITEMS and item != "gold" and amount > 0]
        rows = []
        for item, amount in stacks:
            unit = SELL_PRICES.get(item, max(1, ITEMS[item].get("price", 2) // 2))
            rows.append((f"{_name(item)} ×{amount}",
                         f"{unit} зол./шт. · всего {unit * amount} зол.", ""))
        # The footer already carries Enter/X actions; duplicate buttons only
        # consumed list space and clipped on narrow windows.
        self._draw_rows(
            surface, rows, left, top, width, max(0, height - 4),
            row_h, modal,
        )

    def _draw_shop(self, surface, modal, left, top, width, height, row_h, counts):
        self._draw_line(
            surface, modal.get("title", "Магазин"), left, top,
            color=ACCENT, font=self.game.font, max_width=width,
        )
        offers = modal.get("offers")
        if offers is None:
            village = (self.active_npc or {}).get("village", 0)
            tier = min(max(0, int(village or 0)), 2)
            offers = [
                {"id": item, "name": info["name"], "price": info["price"]}
                for item, info in ITEMS.items()
                if info.get("shop_tier", 99) <= tier and "price" in info
            ]
            modal["offers"] = offers
        rows = [(f"{item.get('name', item.get('id'))}  · {item.get('price')} зол.",
                 f"Уже есть: {counts.get(item.get('id'), 0)}", "")
                for item in offers]
        # Enter is described in the common modal footer, so no separate
        # purchase button is needed inside the list viewport.
        self._draw_rows(
            surface, rows, left, top + 32, width,
            max(0, height - 36), row_h, modal,
        )

    def _draw_entity(self, surface, modal, left, top, width, height):
        entity, info = modal.get("entity", {}), modal.get("info", {})
        relation = info.get("att", entity.get("att", "neutral"))
        relation_name = {
            "hostile": "Враждебное", "friendly": "Дружественное",
            "neutral": "Нейтральное", "owned": "Твоё",
        }.get(relation, relation)
        lines = [
            f"{info.get('name', entity.get('name', 'Существо'))}",
            f"Здоровье: {info.get('hp', entity.get('hp', 0))}/{info.get('maxhp', entity.get('maxhp', 1))}",
            f"Отношение: {relation_name}",
        ]
        profession_name = (
            info.get("profession_name") or entity.get("profession_name")
            or info.get("job") or entity.get("job")
        )
        if profession_name:
            lines.append(f"Профессия: {profession_name}")
        if info.get("task") or entity.get("current_task"):
            lines.append(f"Сейчас: {info.get('task') or entity.get('current_task')}")
        if info.get("cargo") or entity.get("cargo"):
            cargo = info.get("cargo") or entity.get("cargo") or {}
            lines.append("Груз: " + ", ".join(f"{key} ×{value}" for key, value in cargo.items()))
        if entity.get("kind") == "livestock":
            lines.append("F: покормить · Enter: собрать продукцию · M: вся ферма")
        elif entity.get("kind") == "animal":
            lines.append("Это животное не принадлежит твоей ферме.")

        line_height = self.game.small_font.get_linesize() + 6
        visible_rows = max(1, height // max(1, line_height))
        if width <= 0 or height <= 0:
            return
        shown = lines[:visible_rows]
        if len(lines) > visible_rows and shown:
            shown[-1] = fit_control_label(
                self.game.small_font, shown[-1], max(0, width - 20),
            )
        previous_clip = surface.get_clip()
        viewport = pygame.Rect(left, top, width, height)
        surface.set_clip(previous_clip.clip(viewport))
        for index, line in enumerate(shown):
            self._draw_line(
                surface, line, left, top + index * line_height,
                color=ACCENT if index == 0 else TEXT,
                max_width=max(0, width - (20 if index == len(shown) - 1 and len(lines) > visible_rows else 0)),
            )
            if index == len(shown) - 1 and len(lines) > visible_rows:
                self._draw_line(
                    surface, "…", left + width - 14,
                    top + index * line_height, color=MUTED, max_width=12,
                )
        surface.set_clip(previous_clip)

    def _draw_village(self, surface, modal, left, top, width, height):
        data = modal.get("data") or self.village_data
        if not data:
            self._draw_line(
                surface, "Запрашиваю состояние поселения…",
                left, top, color=MUTED, max_width=width,
            )
            return
        lines = [
            f"{data.get('name', 'Деревня')} · население {data.get('population', 0)}",
            f"Казна: {data.get('treasury', 0)} золота · Специализация: {data.get('specialty', '—')}",
            f"Дома: {data.get('houses', 0)} · Поля: {data.get('fields', 0)}",
            "Загоны: " + (", ".join(data.get("pens", [])) or "нет"),
            "Скот: " + (", ".join(f"{k}: {v}" for k, v in (data.get("animals") or {}).items()) or "нет"),
            "Профессии:",
        ]
        lines.extend(f"  {role}: {count}" for role, count in sorted((data.get("professions") or {}).items()))
        lines.append("Общий склад:")
        lines.extend(f"  {_name(item)}: {amount}" for item, amount in sorted((data.get("stock") or {}).items()))
        lines.append("Груз торговца: " + (", ".join(f"{_name(k)} ×{v}" for k, v in sorted((data.get("cargo") or {}).items())) or "пусто"))
        if data.get("trader"):
            lines.append(data["trader"])

        line_height = self.game.small_font.get_linesize() + 4
        visible_rows = max(1, max(1, height - line_height) // max(1, line_height))
        max_scroll = max(0, len(lines) - visible_rows)
        first = max(0, min(int(modal.get("scroll", 0)), max_scroll))
        modal["scroll"] = first
        viewport = pygame.Rect(left, top, width, max(0, visible_rows * line_height))
        previous_clip = surface.get_clip()
        surface.set_clip(previous_clip.clip(viewport))
        for index, line in enumerate(lines[first:first + visible_rows]):
            self._draw_line(
                surface, line, left, top + index * line_height,
                color=TEXT, max_width=max(0, width - 16),
            )
        surface.set_clip(previous_clip)
        if len(lines) > visible_rows and height >= line_height:
            self._draw_line(
                surface,
                f"{first + 1}–{min(len(lines), first + visible_rows)} / {len(lines)}",
                max(left, left + width - 130), top + height - line_height,
                color=MUTED, max_width=min(130, width),
                font=self.game.tiny_font,
            )

    def update_entity_index(self):
        modal = self.modal
        if not modal or modal["kind"] != "entity" or not self.farm_data:
            return
        entity = modal.get("entity") or {}
        modal["livestock_index"] = next(
            (i for i, animal in enumerate(self.farm_data.get("animals", []))
             if (animal.get("x"), animal.get("y"), animal.get("name")) ==
                (entity.get("x"), entity.get("y"), entity.get("name"))),
            None,
        )
