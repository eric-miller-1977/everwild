"""Экономическое ядро поселений: склад, производство, казна и учёт операций."""
from collections import deque

from data import ITEMS


class VillageEconomy:
    """Экономическое состояние одной деревни.

    Все предметы существуют в единственном общем складском учёте. Производители
    пополняют склад, скотники расходуют корм, а торговцы могут резервировать
    излишки в своём грузе.
    """

    def __init__(self, village_id, center, bounds, population=0,
                 house_count=0, starting_treasury=100):
        self.village_id = int(village_id)
        self.name = f"Деревня {self.village_id + 1}"
        self.center = tuple(center)
        self.bounds = tuple(bounds)
        self.population = int(population)

        self.treasury = max(0, int(starting_treasury))
        self.stockpile = {}
        # Разные специализации создают неодинаковый спрос между поселениями.
        # Это не гарантирует торговлю: сделки возможны только при наличии
        # настоящего излишка у продавца и денег в казне покупателя.
        profiles = (
            ('зерновая', {'wheat': 36, 'potato': 8, 'carrot': 8,
                          'meat': 8, 'milk': 7, 'egg': 8, 'wool': 5,
                          'hay': 16, 'wood': 12, 'stone': 8, 'iron_ore': 5}),
            ('скотоводческая', {'wheat': 14, 'potato': 10, 'carrot': 8,
                                'meat': 18, 'milk': 22, 'egg': 22, 'wool': 14,
                                'hay': 28, 'wood': 16, 'stone': 8, 'iron_ore': 5}),
            ('огородная', {'wheat': 8, 'potato': 34, 'carrot': 24,
                           'meat': 9, 'milk': 8, 'egg': 10, 'wool': 6,
                           'hay': 16, 'wood': 12, 'stone': 8, 'iron_ore': 5}),
            ('рыночная', {'wheat': 20, 'potato': 18, 'carrot': 18,
                          'meat': 14, 'milk': 14, 'egg': 16, 'wool': 12,
                          'hay': 18, 'wood': 14, 'stone': 10, 'iron_ore': 8}),
            ('смешанная', {'wheat': 24, 'potato': 18, 'carrot': 14,
                           'meat': 12, 'milk': 12, 'egg': 14, 'wool': 8,
                           'hay': 18, 'wood': 15, 'stone': 10, 'iron_ore': 6}),
        )
        self.specialty, self.demand_targets = profiles[self.village_id % len(profiles)]
        self.demand_targets = dict(self.demand_targets)
        self.profession_counts = {}
        self.buildings = {
            'houses': int(house_count),
            'market': 1,
            'watchtower': 0,
            'wall_segments': 0,
            'workshops': 0,
            'pens': 0,
            'fields': 0,
        }
        self.budget = {
            'food': 30,
            'security': 30,
            'construction': 20,
            'reserve': 20,
        }
        self.trade_routes = []
        self.trader_cargo = {}
        self.production_totals = {}
        self.consumption_totals = {}
        self.transfer_totals = {}
        self.expenses = {}
        # Keep a useful recent audit trail without allowing unbounded growth.
        self.ledger = deque(maxlen=500)

        # Отдельный загон для каждого вида скота.
        # self.pen оставлен как совместимый ярлык первого построенного загона.
        self.pens = {}
        self.pen = None
        self.farm_plots = []
        self.last_sow_clock = -999
        self.last_cargo_clock = -999
        self.last_breeding_day = {'cow': 1, 'chicken': 1, 'sheep': 1}
        self.last_consumption_day = 1
        self.food_shortage_days = 0
        self.last_meat_day = 0
        self.herd_targets = {'cow': 2, 'chicken': 2, 'sheep': 2}

        self.ledger.append({
            'kind': 'founding_reserve', 'amount': self.treasury,
            'description': 'Начальный резерв деревни',
        })

    def count(self, item_id):
        return self.stockpile.get(item_id, 0)

    @staticmethod
    def _check_item(item_id):
        if item_id not in ITEMS:
            raise KeyError(f'Неизвестный предмет: {item_id!r}')

    def deposit(self, item_id, amount, reason='Поступление на склад'):
        """Положить предметы на общий склад."""
        self._check_item(item_id)
        amount = int(amount)
        if not item_id or amount <= 0:
            return False
        self.stockpile[item_id] = self.count(item_id) + amount
        self.ledger.append({
            'kind': 'stockpile_in', 'item': item_id, 'amount': amount,
            'description': reason,
        })
        return True

    def withdraw(self, item_id, amount, reason='Выдача со склада', *,
                 count_as_consumption=True):
        """Забрать предметы со склада; при нехватке ничего не меняется.

        count_as_consumption=False предназначен для перемещений запасов,
        например погрузки товара в караван, а не для реального расхода.
        """
        self._check_item(item_id)
        amount = int(amount)
        if amount <= 0 or self.count(item_id) < amount:
            return False
        remaining = self.count(item_id) - amount
        if remaining:
            self.stockpile[item_id] = remaining
        else:
            self.stockpile.pop(item_id, None)
        self.ledger.append({
            'kind': 'stockpile_out', 'item': item_id, 'amount': amount,
            'description': reason,
        })
        if count_as_consumption:
            self.consumption_totals[item_id] = self.consumption_totals.get(item_id, 0) + amount
        return True

    def credit(self, amount, reason='Доход'):
        amount = int(amount)
        if amount <= 0:
            return False
        self.treasury += amount
        self.ledger.append({
            'kind': 'treasury_in', 'amount': amount,
            'description': reason,
        })
        return True

    def debit(self, amount, reason='Расход'):
        amount = int(amount)
        if amount <= 0 or self.treasury < amount:
            return False
        self.treasury -= amount
        self.ledger.append({
            'kind': 'treasury_out', 'amount': amount,
            'description': reason,
        })
        return True

    def record_production(self, item_id, amount, reason='Производство'):
        self._check_item(item_id)
        amount = int(amount)
        if amount <= 0:
            return False
        self.production_totals[item_id] = self.production_totals.get(item_id, 0) + amount
        return self.deposit(item_id, amount, reason)

    def record_expense(self, category, amount, reason='Расход деревни'):
        amount = int(amount)
        if amount <= 0:
            return False
        if not self.debit(amount, reason):
            return False
        self.expenses[category] = self.expenses.get(category, 0) + amount
        return True

    def reserve_surplus(self, item_id, keep, amount):
        """Переносит излишек со склада в груз торговца."""
        self._check_item(item_id)
        amount = int(amount)
        available = max(0, self.count(item_id) - int(keep))
        amount = min(amount, available)
        if amount <= 0 or not self.withdraw(
                item_id, amount, 'Погрузка торгового каравана',
                count_as_consumption=False):
            return 0
        self.trader_cargo[item_id] = self.trader_cargo.get(item_id, 0) + amount
        self.transfer_totals[item_id] = self.transfer_totals.get(item_id, 0) + amount
        self.ledger.append({
            'kind': 'cargo_load', 'item': item_id, 'amount': amount,
            'description': 'Торговец забрал излишек со склада',
        })
        return amount

    def summary(self):
        return {
            'name': self.name,
            'specialty': self.specialty,
            'population': self.population,
            'food_shortage_days': self.food_shortage_days,
            'treasury': self.treasury,
            'stockpile': dict(self.stockpile),
            'professions': dict(self.profession_counts),
            'buildings': dict(self.buildings),
            'farm_plots': list(self.farm_plots),
            'pen': dict(self.pen) if self.pen else None,
            'pens': {species: dict(pen) for species, pen in self.pens.items()},
            'trader_cargo': dict(self.trader_cargo),
            'production': dict(self.production_totals),
            'trade_routes': list(self.trade_routes),
            'consumption': dict(self.consumption_totals),
            'transfers_out': dict(self.transfer_totals),
        }
