"""Grow Esterholm's street network and block territories from scratch.

The capital used to be painted from a fixed lattice of five straight streets.
Nothing here knows about a lattice. Roads are grown the way a real town grew:
a few trunk roads leave the market square and the gate, then wander with a
lazy heading, fork where a new quarter needs access, dead-end into a yard and
stop when they run into an existing street. Because every road terminates on
another road, the network is born connected and full of T-junctions.

Whatever ground is left becomes block territory. Territories are grown from
scattered seeds by a randomised region-growth pass, so their borders wobble
around courtyards and never line up with a neighbour.
"""

from __future__ import annotations

import math
from collections import deque
from heapq import heapify, heappop, heappush

from capital_layout import CORE_ORIGIN, CORE_ROAD_CELLS, CORE_SIZE
from config import GRASS

CARDINALS = ((1, 0), (-1, 0), (0, 1), (0, -1))
BOARD_MARGIN = 3


def core_bounds():
    """Return the inclusive bounding box of the authored market core."""
    left = CORE_ORIGIN.x
    top = CORE_ORIGIN.y
    return (left, top, left + CORE_SIZE - 1, top + CORE_SIZE - 1)


def _in_rect(rect, x, y, pad=0):
    x0, y0, x1, y1 = rect
    return x0 - pad <= x <= x1 + pad and y0 - pad <= y <= y1 + pad


def _stamp(roads, x, y, width, horizontal):
    """Paint one road step with a controlled cross-section."""
    low = -(width // 2)
    high = low + width - 1
    if horizontal:
        for dy in range(low, high + 1):
            roads.add((x, y + dy))
    else:
        for dx in range(low, high + 1):
            roads.add((x + dx, y))


def _near_road(roads, x, y, reach=1, ignore=()):
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            cell = (x + dx, y + dy)
            if cell in roads and cell not in ignore:
                return True
    return False


def _core_exits():
    """Return the four trunk roads leaving the market square, as (x, y, hx, hy)."""
    exits = {}
    for cell in CORE_ROAD_CELLS:
        if cell.y == 0:
            exits.setdefault("north", []).append((cell.x, 0))
        if cell.y == CORE_SIZE - 1:
            exits.setdefault("south", []).append((cell.x, CORE_SIZE - 1))
        if cell.x == 0:
            exits.setdefault("west", []).append((0, cell.y))
        if cell.x == CORE_SIZE - 1:
            exits.setdefault("east", []).append((CORE_SIZE - 1, cell.y))

    directions = {
        "north": (0.0, -1.0), "south": (0.0, 1.0),
        "west": (-1.0, 0.0), "east": (1.0, 0.0),
    }
    seeds = []
    for side, cells in exits.items():
        runs = []
        current = []
        horizontal = side in ("north", "south")
        ordered = sorted(cells, key=lambda cell: cell[0] if horizontal else cell[1])
        for x, y in ordered:
            if current:
                px, py = current[-1]
                if abs(x - px) + abs(y - py) > 1:
                    runs.append(current)
                    current = []
            current.append((x, y))
        if current:
            runs.append(current)
        hx, hy = directions[side]
        for run in runs:
            mx, my = run[len(run) // 2]
            seeds.append((CORE_ORIGIN.x + mx, CORE_ORIGIN.y + my, hx, hy))
    return seeds


def _wander_to(start, goal, rng, forbidden, core_rect, roads):
    """Draw a crooked path from one node toward another.

    The path always leans toward its goal but takes sidesteps, so it reads as
    a hand-drawn track. It stops the moment it touches an existing street,
    which is what creates the junctions.
    """
    x, y = start
    path = [(x, y)]
    guard = 0
    # A track leaving the square starts on the kerb, two steps inside the
    # square's reserved ring; those first steps are exempt from the exclusion.
    grace = 2
    sx, sy = start
    while (x, y) != goal and guard < 600:
        guard += 1
        grace = max(0, grace - 1)
        gx = (goal[0] > x) - (goal[0] < x)
        gy = (goal[1] > y) - (goal[1] < y)
        moves = []
        if gx:
            moves.append((gx, 0))
        if gy:
            moves.append((0, gy))
        roll = rng.random()
        if roll < 0.22:
            moves.append(rng.choice(CARDINALS))
        elif roll < 0.30 and gx and gy:
            moves.append(((gx, 0), (0, gy))[rng.randint(0, 1)])
        rng.shuffle(moves)
        stepped = False
        for mx, my in moves:
            if not mx and not my:
                continue
            nx, ny = x + mx, y + my
            if not (BOARD_MARGIN <= nx < len_cached(width_hint[0])
                    and BOARD_MARGIN <= ny < len_cached(width_hint[1])):
                continue
            if grace == 0 and (
                _in_rect(core_rect, nx, ny, pad=1) or forbidden(nx, ny)
            ):
                continue
            if (nx, ny) in roads and (
                abs(nx - sx) + abs(ny - sy) > 3
            ):
                return path + [(nx, ny)]
            x, y = nx, ny
            path.append((x, y))
            stepped = True
            break
        if not stepped:
            break
    return path


width_hint = (0, 0)


def len_cached(value):
    return value


def _settlement_nodes(width, height, core_rect, rng, forbidden, spacing=25):
    """Scatter the hamlets and crossroad points the town grew around."""
    nodes = []
    for y in range(18, height - 18, spacing):
        for x in range(18, width - 18, spacing):
            px = x + rng.randint(-7, 7)
            py = y + rng.randint(-7, 7)
            if _in_rect(core_rect, px, py, pad=7):
                continue
            if forbidden(px, py):
                continue
            nodes.append((px, py))
    return nodes


def grow_streets(width, height, rng, forbidden, core_rect, max_cells=None):
    """Grow a web of tracks joining the square to scattered settlement nodes.

    Each step attaches the nearest unconnected node to the web with a crooked
    track that stops when it touches pavement, which is what makes the
    junctions. Trunk tracks are three tiles wide; the rest are two.
    """
    global width_hint
    width_hint = (width, height)

    roads = set()
    connected = []
    for x, y, hx, hy in _core_exits():
        connected.append((x, y))
        for dx in range(-1, 2):
            for dy in range(-1, 2):
                roads.add((x + dx, y + dy))

    remaining = _settlement_nodes(width, height, core_rect, rng, forbidden)
    staged = []
    trunk_budget = 6
    while remaining:
        best = None
        for node in remaining:
            for anchor in connected:
                distance = abs(node[0] - anchor[0]) + abs(node[1] - anchor[1])
                if best is None or distance < best[0]:
                    best = (distance, node, anchor)
        distance, node, anchor = best
        remaining.remove(node)

        lane = 3 if (trunk_budget > 0 and distance > 34) else 2
        trunk_budget -= 1
        path = _wander_to(anchor, node, rng, forbidden, core_rect, roads)
        arrived = path[-1] == node
        if not arrived and path[0] not in roads:
            # A track that neither starts nor ends on pavement would be a
            # floating stub; leave it for the second attempt.
            staged.append(node)
            continue
        for index, (px, py) in enumerate(path):
            if index:
                ox, oy = path[index - 1]
                horizontal = abs(px - ox) >= abs(py - oy)
            else:
                horizontal = abs(node[0] - anchor[0]) >= abs(node[1] - anchor[1])
            _stamp(roads, px, py, lane, horizontal)
        if arrived:
            connected.append(node)

    # A second pass reaches the nodes the first attempt could not walk to.
    for node in staged:
        anchor = min(
            connected,
            key=lambda point: (
                abs(node[0] - point[0]) + abs(node[1] - point[1])
            ),
        )
        path = _wander_to(anchor, node, rng, forbidden, core_rect, roads)
        for index, (px, py) in enumerate(path):
            if index:
                ox, oy = path[index - 1]
                horizontal = abs(px - ox) >= abs(py - oy)
            else:
                horizontal = abs(node[0] - anchor[0]) >= abs(node[1] - anchor[1])
            _stamp(roads, px, py, 2, horizontal)
        if path[-1] == node:
            connected.append(node)

    _add_cow_paths(roads, width, height, rng, forbidden, core_rect, set())
    _stitch_network(roads, width, height, forbidden, core_rect)
    _close_slivers(roads)
    return roads


def _components(roads):
    """Split a road set into 4-connected groups."""
    seen = set()
    groups = []
    for cell in roads:
        if cell in seen:
            continue
        stack = [cell]
        seen.add(cell)
        group = []
        while stack:
            x, y = stack.pop()
            group.append((x, y))
            for dx, dy in CARDINALS:
                nxt = (x + dx, y + dy)
                if nxt in roads and nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        groups.append(group)
    return groups


def _stitch_network(roads, width, height, forbidden, core_rect):
    """Join stray tracks to the main web so no street ends in mid-air.

    Growing each track only until it touches pavement normally welds the town
    together, but a track can be walled off by the church plot or the square.
    A single breadth-first walk over open ground finds the nearest way back
    for every leftover group.
    """
    from collections import deque

    groups = _components(roads)
    if len(groups) <= 1:
        return
    hub = max(groups, key=len)
    seen = set(hub)
    queue = deque(hub)
    parent = {}
    while queue:
        cx, cy = queue.popleft()
        for dx, dy in CARDINALS:
            nxt = (cx + dx, cy + dy)
            if nxt in seen:
                continue
            nx, ny = nxt
            if not (BOARD_MARGIN <= nx < width - BOARD_MARGIN
                    and BOARD_MARGIN <= ny < height - BOARD_MARGIN):
                continue
            if _in_rect(core_rect, nx, ny, pad=1) or forbidden(nx, ny):
                continue
            seen.add(nxt)
            parent[nxt] = (cx, cy)
            queue.append(nxt)

    for group in sorted(groups, key=len):
        if group is hub:
            continue
        reachable = [cell for cell in group if cell in seen]
        if not reachable:
            continue
        target = min(reachable, key=lambda cell: _distance_field(cell, hub))
        path = [target]
        cell = target
        while cell in parent:
            cell = parent[cell]
            path.append(cell)
        path.reverse()
        for index, (px, py) in enumerate(path):
            if index:
                ox, oy = path[index - 1]
                horizontal = abs(px - ox) >= abs(py - oy)
            else:
                horizontal = True
            _stamp(roads, px, py, 2, horizontal)
        seen.update(group)


def _distance_field(cell, hub):
    """Cheap stand-in for path length when picking a reconnection point."""
    return min(
        abs(cell[0] - other[0]) + abs(cell[1] - other[1]) for other in hub
    )


def _close_slivers(roads, passes=2):
    """Absorb the one-cell gaps between two nearly parallel tracks.

    Two roads that run a tile apart leave a strip no house can stand in.
    Closing those notches keeps the street surface continuous and leaves the
    quarters with ground deep enough for real plots.
    """
    for _ in range(passes):
        added = set()
        for (x, y) in roads:
            for dx, dy in CARDINALS:
                cell = (x + dx, y + dy)
                if cell in roads:
                    continue
                neighbours = sum(
                    (cell[0] + ax, cell[1] + ay) in roads for ax, ay in CARDINALS
                )
                if neighbours >= 3:
                    added.add(cell)
        if not added:
            break
        roads |= added


def _add_cow_paths(roads, width, height, rng, forbidden, core_rect, own):
    """Sprinkle the occasional one-cell footpath and dead-end yard spur."""
    for _ in range(26):
        cell = rng.choice(sorted(roads))
        path = []
        x, y = cell
        heading = rng.uniform(-math.pi, math.pi)
        for _ in range(rng.randint(6, 16)):
            heading += rng.gauss(0.0, 0.5)
            cos_h, sin_h = math.cos(heading), math.sin(heading)
            # One axis per step keeps the footpath 4-connected to the street it
            # leaves; a diagonal hop would leave a cell stranded in the grass.
            if abs(cos_h) >= abs(sin_h):
                x += 1 if cos_h > 0 else -1
            else:
                y += 1 if sin_h > 0 else -1
            if not (BOARD_MARGIN <= x < width - BOARD_MARGIN
                    and BOARD_MARGIN <= y < height - BOARD_MARGIN):
                break
            if (x, y) in roads or forbidden(x, y):
                break
            if _in_rect(core_rect, x, y, pad=2):
                break
            roads.add((x, y))
            path.append((x, y))
        if not path:
            continue


def paint_shoulders(roads, width, height, rng, forbidden, core_rect):
    """Scatter trodden earth along the kerb so street edges are not doubled."""
    shoulders = set()
    for x, y in roads:
        for dx, dy in CARDINALS:
            nx, ny = x + dx, y + dy
            if (nx, ny) in roads or not passable(width, height, nx, ny):
                continue
            if _in_rect(core_rect, nx, ny, pad=1) or forbidden(nx, ny):
                continue
            if rng.random() < 0.30:
                shoulders.add((nx, ny))
    return shoulders


def passable(width, height, x, y):
    return BOARD_MARGIN - 1 <= x < width - BOARD_MARGIN + 1 and \
        BOARD_MARGIN - 1 <= y < height - BOARD_MARGIN + 1


def free_ground(width, height, core_rect, roads, shoulders, forbidden):
    """Every cell that can belong to a block, kerbs included.

    Shoulders stay in the territory on purpose: they are its frontage, and a
    block that lost them would sit behind a moat of trodden earth.
    """
    free = set()
    for y in range(BOARD_MARGIN, height - BOARD_MARGIN):
        for x in range(BOARD_MARGIN, width - BOARD_MARGIN):
            cell = (x, y)
            if cell in roads:
                continue
            if _in_rect(core_rect, x, y, pad=1) or forbidden(x, y):
                continue
            free.add(cell)
    return free


def grow_blocks(free, rng, spacing=19, min_size=60):
    """Split the leftover ground into irregular territories.

    Seeds are dropped with a minimum spacing, then every free cell joins the
    seed that reaches it cheapest under a randomised edge cost. The random
    cost is what makes the borders wobble instead of running as straight
    bisectors.
    """
    if not free:
        return []

    cells = list(free)
    rng.shuffle(cells)
    taken_buckets = set()
    seeds = []
    for cell in cells:
        bucket = (cell[0] // spacing, cell[1] // spacing)
        if any(
            (bucket[0] + dx, bucket[1] + dy) in taken_buckets
            for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        ):
            continue
        taken_buckets.add(bucket)
        seeds.append(cell)
    if not seeds:
        seeds = [cells[0]]

    owner = {}
    heap = []
    for index, (x, y) in enumerate(seeds):
        owner[(x, y)] = index
        heap.append((0.0, index, x, y))
    heapify(heap)

    while heap:
        cost, bid, x, y = heappop(heap)
        for dx, dy in CARDINALS:
            nxt = (x + dx, y + dy)
            if nxt not in free or nxt in owner:
                continue
            owner[nxt] = bid
            heappush(heap, (cost + 1.0 + rng.random() * 0.4, bid, nxt[0], nxt[1]))

    # Two smoothing passes rub out single-cell fingers. Without them every
    # block border frays into a comb, which leaves no straight frontage to
    # line with houses.
    for _ in range(2):
        updated = dict(owner)
        for cell, bid in owner.items():
            counts = {}
            for dx, dy in CARDINALS:
                neighbour = owner.get((cell[0] + dx, cell[1] + dy))
                if neighbour is not None:
                    counts[neighbour] = counts.get(neighbour, 0) + 1
            if not counts:
                continue
            rival, votes = max(counts.items(), key=lambda item: (item[1], -item[0]))
            if votes > counts.get(bid, 0) + 1:
                updated[cell] = rival
        owner = updated

    groups = {}
    for cell, bid in owner.items():
        groups.setdefault(bid, set()).add(cell)

    # Park strips and leftover wedges are too small to be a block; hand them
    # to whichever neighbour they mostly touch, or drop them if isolated.
    while len(groups) > 1:
        small = [
            bid for bid, group in groups.items() if len(group) < min_size
        ]
        if not small:
            break
        progress = False
        for bid in sorted(small, key=lambda key: len(groups[key])):
            if bid not in groups:
                continue
            group = groups[bid]
            votes = {}
            for x, y in group:
                for dx, dy in CARDINALS:
                    neighbour = owner.get((x + dx, y + dy))
                    if (neighbour is not None and neighbour != bid
                            and neighbour in groups):
                        votes[neighbour] = votes.get(neighbour, 0) + 1
            if votes:
                target = max(votes, key=votes.get)
                groups[target] |= group
                for cell in group:
                    owner[cell] = target
                progress = True
            del groups[bid]
        if not progress and len(groups) <= 1:
            break

    blocks = []
    for bid, group in groups.items():
        if len(group) < min_size:
            continue
        xs = [cell[0] for cell in group]
        ys = [cell[1] for cell in group]
        blocks.append({
            "id": bid,
            "cells": group,
            "bounds": (min(xs), min(ys), max(xs), max(ys)),
            "centroid": (sum(xs) / len(xs), sum(ys) / len(ys)),
        })
    blocks.sort(key=lambda block: (block["bounds"][1], block["bounds"][0]))
    for index, block in enumerate(blocks):
        block["id"] = (index,)
    return blocks


def carve_link(grid, roads, start, limit=60):
    """Pave the shortest open run from a cell to the nearest street."""
    from collections import deque as _deque

    queue = _deque([start])
    parent = {start: None}
    goal = None
    while queue and len(parent) < 4000:
        x, y = queue.popleft()
        if (x, y) in roads and (x, y) != start:
            goal = (x, y)
            break
        for dx, dy in CARDINALS:
            nxt = (x + dx, y + dy)
            nx, ny = nxt
            if nxt in parent:
                continue
            if not (1 <= nx < len(grid[0]) - 1 and 1 <= ny < len(grid) - 1):
                continue
            if grid[ny][nx] != GRASS:
                continue
            parent[nxt] = (x, y)
            queue.append(nxt)
    if goal is None:
        return []
    path = []
    cell = goal
    while cell is not None:
        path.append(cell)
        cell = parent[cell]
    path.reverse()
    return path


def carve_river_cells(width, height, roads, rng):
    """Return the water cells of a stream that wanders across the south.

    The stream ignores the streets: where a grown road meets it the road stays
    paved, which turns every crossing into a ford or a bridge.
    """
    water = set()
    y = float(rng.uniform(height * 0.70, height * 0.78))
    heading = 0.0
    for x in range(4, width - 4):
        heading += rng.gauss(0.0, 0.16)
        heading = max(-0.75, min(0.75, heading))
        y += math.sin(heading) * 1.1
        y = max(height * 0.58, min(height * 0.86, y))
        centre = int(round(y))
        band = 2 if rng.random() < 0.6 else 1
        for dy in range(-band + 1, band):
            cell = (x, centre + dy)
            if cell in roads:
                continue
            water.add(cell)
    return water, set()
