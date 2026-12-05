"""Action hooks for the original screens. NetworkScreens replaces these at runtime."""
from data import ITEMS, QUEST_ORDER, QUESTS

def _server_only(*args, **kwargs):
    raise RuntimeError('Игровое действие должно выполняться сервером; сетевой hook не установлен.')
# Functions patched by network_screens before a screen can be opened.
buy_livestock = collect_all_livestock = collect_livestock = _server_only
feed_all_livestock = feed_livestock = livestock_status = owned_livestock = _server_only
ascend = check_threats = descend = leave_combat = open_chest = use_item = _server_only
spend_skill_point = buy_potion = upgrade_weapon = upgrade_armor = _server_only
sell_meat = sell_item = quest_action = _server_only
craft_recipe = craft_food = build_station = _server_only
def weapon_upgrade_cost(player): return 40 + 30 * player.weapon
def armor_upgrade_cost(player): return 35 + 25 * player.armor
def next_quest(player):
    return next((q for q in QUEST_ORDER if q not in player.quests_done), None)
def reward_text(quest):
    return ''.join(f', {ITEMS[i]["name"]} x{n}' for i,n in quest.get('reward_items',{}).items())
