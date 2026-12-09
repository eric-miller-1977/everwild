"""Правила торговли, продажи предметов и заданий Старейшины."""
from data import (ITEMS, MAX_WEAPON_UPGRADE, MEAT_SELL_PRICE, POTION_PRICE,
                  QUEST_ORDER, QUESTS, SELL_PRICES)
from crafting import craft_recipe
from leveling import gain_xp

NO_GOLD = 'Не хватает золота.'


def weapon_upgrade_cost(player):
    return 40 + 30 * player.weapon



def _pay(player, cost):
    if player.gold < cost:
        return False
    player.gold -= cost
    return True


def buy_potion(state):
    player = state['player']
    if not _pay(player, POTION_PRICE):
        return NO_GOLD
    player.potions += 1
    return 'Куплено зелье лечения.'


def upgrade_weapon(state):
    player = state['player']
    if player.weapon >= MAX_WEAPON_UPGRADE:
        return f'Оружие уже достигло предела улучшения (+{MAX_WEAPON_UPGRADE}).'
    if not _pay(player, weapon_upgrade_cost(player)):
        return NO_GOLD
    player.weapon += 1
    return 'Оружие улучшено: +1 к урону.'




def craft_food(state, recipe_id):
    """Совместимость со старым API: готовка теперь использует общий крафт."""
    return craft_recipe(state, recipe_id)


def sell_item(state, item_id, amount=1):
    """Продаёт указанное количество любого предмета, кроме валюты."""
    player = state['player']
    if item_id not in ITEMS:
        return 'Неизвестный предмет.'
    if ITEMS[item_id]['kind'] == 'currency':
        return 'Валюту продавать нельзя.'
    if not isinstance(amount, int) or amount < 1:
        return 'Некорректное количество.'
    if not player.inventory.has(item_id, amount):
        return f'Недостаточно предметов: {ITEMS[item_id]["name"].lower()}.'

    unit_price = SELL_PRICES.get(item_id)
    if unit_price is None:
        # Для новых предметов без отдельной цены продажи берём половину цены покупки.
        unit_price = max(1, ITEMS[item_id].get('price', 2) // 2)
    if unit_price <= 0:
        return f'{ITEMS[item_id]["name"]} не представляет торговой ценности.'

    player.inventory.remove(item_id, amount)
    if item_id == player.equipped_weapon and not player.inventory.has(item_id):
        player.equipped_weapon = None
    if item_id == player.equipped_tool and not player.inventory.has(item_id):
        player.equipped_tool = None
    if item_id == player.equipped_armor and not player.inventory.has(item_id):
        player.equipped_armor = None
    if item_id == 'watering_can' and not player.inventory.has(item_id):
        player.watering_can_uses = 0

    total = unit_price * amount
    player.gold += total
    name = ITEMS[item_id]['name']
    return f'Продано: {name} x{amount} (+{total} золота).'


def sell_meat(state):
    player = state['player']
    amount = player.meat
    if amount <= 0:
        return 'Мяса нет.'
    return sell_item(state, 'meat', amount)


def next_quest(player):
    """Id следующего невыполненного задания или None."""
    return next((q for q in QUEST_ORDER if q not in player.quests_done), None)


def sync_quest_progress(player):
    """Для заданий-доставок прогресс равен числу нужных предметов в рюкзаке."""
    if not player.quest:
        return
    q = QUESTS[player.quest]
    if q.get('kind') == 'deliver':
        player.quest_progress = min(q['target'],
                                    player.inventory.count(q['item']))


def reward_text(quest):
    items = quest.get('reward_items', {})
    return ''.join(f', {ITEMS[i]["name"]} x{n}' for i, n in items.items())


def quest_action(state):
    """Кнопка [5] у Старейшины: взять, сдать или отменить задание."""
    player = state['player']
    if player.quest is None:
        quest_id = next_quest(player)
        if quest_id is None:
            return 'Все задания выполнены.'
        player.quest = quest_id
        player.quest_progress = 0
        sync_quest_progress(player)
        return f'Новое задание: {QUESTS[quest_id]["text"]}'

    sync_quest_progress(player)
    q = QUESTS[player.quest]
    done = player.quest_progress >= q['target']
    msg = 'Задание отменено.'
    if done:
        if q.get('kind') == 'deliver':
            player.inventory.remove(q['item'], q['target'])
        player.gold += q['reward']
        for item_id, n in q.get('reward_items', {}).items():
            player.inventory.add(item_id, n)
        player.quests_done.add(player.quest)
        quest_xp = q.get('xp', 0)
        levels = gain_xp(state, quest_xp)
        msg = (f'Задание выполнено! +{q["reward"]} золота'
               f'{reward_text(q)}, +{quest_xp} опыта.')
        if levels:
            msg += f' Новый уровень: {player.level}!'
    player.quest = None
    player.quest_progress = 0
    return msg
