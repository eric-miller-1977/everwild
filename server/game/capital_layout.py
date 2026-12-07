"""Fixed, deterministic geometry for Esterholm's 60x60 core."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import hypot

from config import DOOR, FLOOR, GRASS, HOUSE, LOW_OBJECT, ROAD, SIGHT, WATER
from mechanics import has_los


@dataclass(frozen=True, order=True, slots=True)
class Cell:
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    def cells(self):
        return frozenset(
            Cell(x, y)
            for y in range(self.top, self.bottom + 1)
            for x in range(self.left, self.right + 1)
        )

    @property
    def width(self):
        return self.right - self.left + 1

    @property
    def height(self):
        return self.bottom - self.top + 1


@dataclass(frozen=True, slots=True)
class BuildingSpec:
    object_id: str
    sprite_key: str
    bounds: Rect
    entrance_cell: Cell
    base_anchor: Cell
    interact_npc_id: str | None = None
    interact_npc_cell: Cell | None = None
    interaction_access_cell: Cell | None = None
    occlusion: bool = False

    @property
    def footprint_cells(self):
        return self.bounds.cells()

    @property
    def blocked_cells(self):
        edge = {
            c for c in self.footprint_cells
            if c.x in (self.bounds.left, self.bounds.right)
            or c.y in (self.bounds.top, self.bounds.bottom)
        }
        return frozenset(edge - {self.entrance_cell})

    @property
    def walkable_cells(self):
        return self.footprint_cells - self.blocked_cells


@dataclass(frozen=True, slots=True)
class MarketStallSpec:
    object_id: str
    category: str
    sprite_key: str
    sign_key: str
    bounds: Rect
    vendor_profession: str
    vendor_cell: Cell
    front_access_cell: Cell

    @property
    def footprint_cells(self):
        return self.bounds.cells()

    @property
    def blocked_cells(self):
        # The counter is solid; the awning is decorative and non-blocking.
        return frozenset({Cell(self.bounds.left + 1, self.bounds.bottom)})


CORE_ORIGIN = Cell(148, 90)
CORE_SIZE = 60
CORE_BUILDING_CLEARANCE = 3
AVENUE_CENTER = CORE_SIZE // 2
AVENUE_HALF_WIDTH = 1
AVENUE_ROWS = tuple(range(
    AVENUE_CENTER - AVENUE_HALF_WIDTH,
    AVENUE_CENTER + AVENUE_HALF_WIDTH + 1,
))
AVENUE_COLUMNS = AVENUE_ROWS
PLAZA_BOUNDS = Rect(25, 25, 35, 35)
# Spawn on the northeast edge of the square, with the market and fountain in sight.
CAPITAL_START = Cell(35, 25)
PLAZA_NPC_CELLS = tuple(Cell(x, y) for x, y in (
    (34, 26), (34, 30), (34, 34), (30, 34),
    (26, 34), (26, 30), (26, 26), (30, 26),
    (35, 28), (35, 32), (32, 25), (28, 25),
))
FOUNTAIN_BOUNDS = Rect(28, 28, 32, 32)
FOUNTAIN_WATER_BOUNDS = Rect(29, 29, 31, 31)
TOWN_HALL_BASE = Cell(20, 22)
PLAZA_REVEAL_BOUNDS = Rect(18, 27, 22, 29)
PLAZA_REVEAL_ZONE = PLAZA_REVEAL_BOUNDS.cells()

BUILDINGS = (
    BuildingSpec("town_hall", "building_town_hall", Rect(14, 5, 26, 22),
                 Cell(20, 22), TOWN_HALL_BASE, "capital_clerk",
                 Cell(20, 20), Cell(21, 20), True),
    BuildingSpec("barracks", "building_barracks", Rect(42, 5, 54, 17),
                 Cell(54, 11), Cell(48, 17), "capital_captain",
                 Cell(51, 14), Cell(50, 14)),
    BuildingSpec("tavern", "building_tavern", Rect(5, 42, 17, 54),
                 Cell(11, 42), Cell(11, 54), "capital_tavernkeeper",
                 Cell(11, 46), Cell(12, 46)),
    BuildingSpec("forge", "building_forge", Rect(42, 42, 54, 54),
                 Cell(54, 48), Cell(48, 54)),
)

_CATEGORIES = (
    ("weapons", "sign_weapons", "city_weapon_merchant"),
    ("armor", "sign_armor", "city_armor_merchant"),
    ("food", "sign_food", "city_food_merchant"),
    ("materials", "sign_materials", "city_material_merchant"),
    ("tools", "sign_tools", "city_tool_merchant"),
    ("general", "sign_general", "city_general_merchant"),
)
MARKET_STALLS = tuple(
    MarketStallSpec(
        f"stall_{category}", category, f"stall_{category}", sign,
        Rect(x, y, x + 2, y + 1), vendor_profession,
        # Vendor is behind the counter; service is through its open side.
        Cell(x + 1, y), Cell(x + 2, y + 1),
    )
    for (category, sign, vendor_profession), (x, y) in zip(
        _CATEGORIES,
        ((40, 20), (46, 20), (52, 20), (40, 33), (46, 33), (52, 33)),
    )
)


def _road_cells():
    cells = set()
    # Three-tile east-west avenue and north/south continuation.
    cells.update(Cell(x, y) for x in range(CORE_SIZE) for y in AVENUE_ROWS)
    cells.update(
        Cell(x, y) for x in AVENUE_COLUMNS
        for y in (*range(0, PLAZA_BOUNDS.top),
                  *range(PLAZA_BOUNDS.bottom + 1, CORE_SIZE))
    )
    # The entire 11x11 plaza is paved; the 5x5 fountain remains blocked.
    cells.update(PLAZA_BOUNDS.cells())
    # Building approaches and the eastern service road.
    cells.update(Cell(x, y) for x in (20, 21, 22) for y in range(23, 32))
    cells.update(Cell(x, y) for x in (10, 11, 12) for y in range(32, 42))
    cells.update(Cell(x, y) for x in range(56, 59) for y in range(10, 50))
    cells.update(Cell(x, y) for x in range(55, 59) for y in range(10, 13))
    cells.update(Cell(x, y) for x in range(55, 59) for y in range(47, 50))
    # Paved northern/southern market alleys connect directly to the plaza edge.
    cells.update(Cell(x, y) for x in range(35, 59) for y in (23, 37))
    cells.update(Cell(35, y) for y in range(23, 26))
    cells.update(Cell(35, y) for y in range(35, 38))
    for stall in MARKET_STALLS:
        access = stall.front_access_cell
        aisle = 23 if access.y < 30 else 37
        cells.add(access)
        cells.update(
            Cell(access.x, y)
            for y in range(min(access.y, aisle), max(access.y, aisle) + 1)
        )
    return cells - FOUNTAIN_BOUNDS.cells()


CORE_ROAD_CELLS = frozenset(_road_cells())
FOUNTAIN_BLOCKED_CELLS = FOUNTAIN_BOUNDS.cells()
FOUNTAIN_WATER_CELLS = FOUNTAIN_WATER_BOUNDS.cells()


def _chebyshev(a, b):
    return max(abs(a.x - b.x), abs(a.y - b.y))


def _inside_core(cell):
    return 0 <= cell.x < CORE_SIZE and 0 <= cell.y < CORE_SIZE


def _plaza_path_length(side):
    center_y = (PLAZA_BOUNDS.top + PLAZA_BOUNDS.bottom) // 2
    start = Cell(PLAZA_BOUNDS.left, center_y)
    goal = Cell(PLAZA_BOUNDS.right, center_y)
    allowed = PLAZA_BOUNDS.cells() - FOUNTAIN_BLOCKED_CELLS
    if side == "north":
        allowed = {cell for cell in allowed if cell.y <= center_y}
    elif side == "south":
        allowed = {cell for cell in allowed if cell.y >= center_y}
    queue, seen = deque([(start, 0)]), {start}
    while queue:
        current, distance = queue.popleft()
        if current == goal:
            return distance
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = Cell(current.x + dx, current.y + dy)
            if nxt in allowed and nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, distance + 1))
    return None


def plaza_bypass_path_lengths():
    """Return cardinal path lengths for the north and south fountain bypasses."""
    return (_plaza_path_length("north"), _plaza_path_length("south"))


def plaza_bypass_path_length():
    lengths = plaza_bypass_path_lengths()
    return min(lengths) if None not in lengths else None


def plaza_reveal_has_los():
    """Run the game's LOS algorithm against the blockout's actual tile types."""
    grid = [[GRASS for _ in range(CORE_SIZE)] for _ in range(CORE_SIZE)]
    for building in BUILDINGS:
        for cell in building.footprint_cells:
            grid[cell.y][cell.x] = (
                HOUSE if cell in building.blocked_cells else FLOOR
            )
        grid[building.entrance_cell.y][building.entrance_cell.x] = DOOR
    for stall in MARKET_STALLS:
        for cell in stall.blocked_cells:
            grid[cell.y][cell.x] = LOW_OBJECT
    for cell in FOUNTAIN_BLOCKED_CELLS:
        grid[cell.y][cell.x] = (
            WATER if cell in FOUNTAIN_WATER_CELLS else LOW_OBJECT
        )
    return all(
        hypot(cell.x - TOWN_HALL_BASE.x, cell.y - TOWN_HALL_BASE.y) <= SIGHT
        and has_los(grid, cell.x, cell.y, TOWN_HALL_BASE.x, TOWN_HALL_BASE.y)
        for cell in PLAZA_REVEAL_ZONE
    )


def _reachable_road_cells(start=Cell(0, 30)):
    if start not in CORE_ROAD_CELLS:
        return frozenset()
    seen = {start}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = Cell(current.x + dx, current.y + dy)
            if nxt in CORE_ROAD_CELLS and nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return frozenset(seen)


def validate_capital_layout():
    errors = []
    if CAPITAL_START not in PLAZA_BOUNDS.cells() or CAPITAL_START in FOUNTAIN_BLOCKED_CELLS:
        errors.append("capital player start must be on the open plaza")
    if any(cell not in PLAZA_BOUNDS.cells() or cell in FOUNTAIN_BLOCKED_CELLS
           for cell in PLAZA_NPC_CELLS):
        errors.append("plaza population cells must be open and inside the plaza")
    objects = [(o.object_id, o.footprint_cells) for o in (*BUILDINGS, *MARKET_STALLS)]
    objects.append(("fountain", FOUNTAIN_BLOCKED_CELLS))
    for object_id, cells in objects:
        if not cells or any(not _inside_core(c) for c in cells):
            errors.append(f"{object_id}: empty or out-of-core footprint")
    for i, (first_id, first) in enumerate(objects):
        for second_id, second in objects[i + 1:]:
            if first & second:
                errors.append(f"{first_id} overlaps {second_id}")

    blocked = set(FOUNTAIN_BLOCKED_CELLS)
    for building in BUILDINGS:
        blocked.update(building.blocked_cells)
        if building.bounds.width < 4 or building.bounds.height < 4:
            errors.append(f"{building.object_id}: interior smaller than 2x2")
        if building.entrance_cell not in building.walkable_cells:
            errors.append(f"{building.object_id}: entrance is blocked")
        if (building.base_anchor not in building.footprint_cells
                or building.base_anchor.y != building.bounds.bottom):
            errors.append(f"{building.object_id}: base_anchor must be on the bottom edge")
        if not any(
            Cell(building.entrance_cell.x + dx, building.entrance_cell.y + dy)
            in CORE_ROAD_CELLS
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ):
            errors.append(f"{building.object_id}: entrance is not adjacent to a road")
        if len(building.walkable_cells) < 4:
            errors.append(f"{building.object_id}: fewer than four interior cells")
        if building.interact_npc_id:
            npc, access = building.interact_npc_cell, building.interaction_access_cell
            if npc not in building.walkable_cells or access not in building.walkable_cells:
                errors.append(f"{building.object_id}: NPC/access cell is not walkable")
            elif _chebyshev(npc, access) > 1:
                errors.append(f"{building.object_id}: NPC is not interactable")

    for stall in MARKET_STALLS:
        stall_blocked = stall.blocked_cells
        blocked.update(stall_blocked)
        if len(stall_blocked) != 1:
            errors.append(f"{stall.object_id}: invalid counter footprint")
            continue
        counter = next(iter(stall_blocked))
        if counter not in stall.footprint_cells:
            errors.append(f"{stall.object_id}: invalid counter footprint")
        if stall.vendor_cell in stall_blocked or stall.vendor_cell.y >= counter.y:
            errors.append(f"{stall.object_id}: vendor is not behind counter")
        if _chebyshev(stall.vendor_cell, stall.front_access_cell) != 1:
            errors.append(f"{stall.object_id}: customer access is not adjacent")
        if stall.front_access_cell not in CORE_ROAD_CELLS:
            errors.append(f"{stall.object_id}: customer access is not on a road")

    if FOUNTAIN_BLOCKED_CELLS != FOUNTAIN_BOUNDS.cells():
        errors.append("fountain blocked footprint differs from its bounds")
    if FOUNTAIN_WATER_CELLS != FOUNTAIN_WATER_BOUNDS.cells():
        errors.append("fountain water footprint differs from its bounds")
    if not FOUNTAIN_WATER_CELLS <= FOUNTAIN_BLOCKED_CELLS:
        errors.append("fountain water falls outside blocked footprint")
    if CORE_ROAD_CELLS & FOUNTAIN_BLOCKED_CELLS:
        errors.append("road overlaps fountain")
    if (PLAZA_REVEAL_ZONE != PLAZA_REVEAL_BOUNDS.cells()
            or not plaza_reveal_has_los()):
        errors.append("reveal zone differs from its bounds or fails SIGHT/LOS")
    if any(
        Cell(x, y) not in CORE_ROAD_CELLS
        for x in range(CORE_SIZE) for y in AVENUE_ROWS
        if Cell(x, y) not in FOUNTAIN_BLOCKED_CELLS
    ):
        errors.append("main avenue is narrower than three cells")
    north_path, south_path = plaza_bypass_path_lengths()
    direct_path = PLAZA_BOUNDS.right - PLAZA_BOUNDS.left
    if north_path is None or south_path is None:
        errors.append("plaza bypass is disconnected")
    elif north_path != south_path or north_path <= direct_path:
        errors.append("north/south plaza bypasses must be symmetric paths around the fountain")

    reachable_roads = _reachable_road_cells()
    if not reachable_roads:
        errors.append("main avenue has no connected road component")
    for stall in MARKET_STALLS:
        if stall.front_access_cell not in reachable_roads:
            errors.append(f"{stall.object_id}: customer access is disconnected from the main avenue")
    if CORE_ROAD_CELLS & blocked:
        errors.append("road network intersects blocked geometry")
    for building in BUILDINGS:
        if not any(
            Cell(building.entrance_cell.x + dx, building.entrance_cell.y + dy)
            in reachable_roads
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ):
            errors.append(f"{building.object_id}: entrance road is disconnected")
    return tuple(errors)


def build_capital_core(grid, *, gate, origin=CORE_ORIGIN):
    """Paint the authored core and connect it to the explicitly supplied regional gate."""
    if not grid or not grid[0]:
        raise ValueError("world grid must be a non-empty rectangle")
    height = len(grid)
    width = len(grid[0])
    if any(len(row) != width for row in grid):
        raise ValueError("world grid must be rectangular")

    gate_x, gate_y = gate
    if gate_y != origin.y + AVENUE_CENTER:
        raise ValueError("gate must align with the core's central avenue")
    if (origin.x < 0 or origin.y < 0
            or origin.x + CORE_SIZE > width
            or origin.y + CORE_SIZE > height
            or gate_x <= origin.x + CORE_SIZE
            or gate_x >= width
            or gate_y < 1 or gate_y >= height - 1):
        raise ValueError("world grid is too small for the Esterholm core and gate approach")

    errors = validate_capital_layout()
    if errors:
        raise ValueError("invalid Esterholm layout: " + "; ".join(errors))

    def world(cell):
        return origin.x + cell.x, origin.y + cell.y

    for y in range(CORE_SIZE):
        for x in range(CORE_SIZE):
            grid[origin.y + y][origin.x + x] = GRASS
    for cell in CORE_ROAD_CELLS | (PLAZA_BOUNDS.cells() - FOUNTAIN_BLOCKED_CELLS):
        x, y = world(cell)
        grid[y][x] = ROAD
    for building in BUILDINGS:
        for cell in building.footprint_cells:
            x, y = world(cell)
            grid[y][x] = HOUSE if cell in building.blocked_cells else FLOOR
        x, y = world(building.entrance_cell)
        grid[y][x] = DOOR
    for stall in MARKET_STALLS:
        x, y = world(stall.vendor_cell)
        grid[y][x] = ROAD
        for cell in stall.blocked_cells:
            x, y = world(cell)
            grid[y][x] = LOW_OBJECT
    for cell in FOUNTAIN_BLOCKED_CELLS:
        x, y = world(cell)
        grid[y][x] = WATER if cell in FOUNTAIN_WATER_CELLS else LOW_OBJECT

    # Keep a three-tile-wide approach ending immediately before the gate.
    for x in range(origin.x + CORE_SIZE, gate_x):
        for y in range(gate_y - AVENUE_HALF_WIDTH, gate_y + AVENUE_HALF_WIDTH + 1):
            grid[y][x] = ROAD
