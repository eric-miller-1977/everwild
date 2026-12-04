"""Инвентарь игрока: стопки предметов по id из data.ITEMS."""
from data import ITEMS, KIND_ORDER


def _sort_key(item_id):
    kind = ITEMS[item_id]['kind']
    rank = KIND_ORDER.index(kind) if kind in KIND_ORDER else len(KIND_ORDER)
    return rank, list(ITEMS).index(item_id)


def _check(item_id):
    if item_id not in ITEMS:
        raise KeyError(f'Неизвестный предмет: {item_id!r}')


class Inventory:
    def __init__(self, items=None):
        self._items = {}
        for item_id, n in (items or {}).items():
            self.add(item_id, n)

    def count(self, item_id):
        return self._items.get(item_id, 0)

    def has(self, item_id, n=1):
        return self.count(item_id) >= n

    def add(self, item_id, n=1):
        _check(item_id)
        if n > 0:
            self._items[item_id] = self.count(item_id) + n

    def remove(self, item_id, n=1):
        """Убирает n штук. Возвращает False (и ничего не меняет), если их меньше."""
        if not self.has(item_id, n):
            return False
        self.set(item_id, self.count(item_id) - n)
        return True

    def set(self, item_id, n):
        _check(item_id)
        if n > 0:
            self._items[item_id] = n
        else:
            self._items.pop(item_id, None)

    def stacks(self):
        """Список (id, количество) без валюты, в порядке групп и справочника ITEMS."""
        ids = [i for i in self._items if ITEMS[i]['kind'] != 'currency']
        return [(i, self._items[i]) for i in sorted(ids, key=_sort_key)]
