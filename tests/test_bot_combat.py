from bot.combat import best_attack_angle


def open_cells(width=12, height=8):
    return {
        (x, y): 0
        for y in range(height)
        for x in range(width)
    }


def test_melee_aim_avoids_closer_bystander_when_an_angle_exists():
    player = (2, 2)
    bystander = {"x": 3, "y": 2, "hp": 5, "kind": "peaceful"}
    target = {"x": 4, "y": 3, "hp": 8, "kind": "enemy"}

    angle = best_attack_angle(
        player, target, [bystander, target], open_cells(),
        reach=2, ranged=False,
    )

    assert angle is not None
    assert angle > 45.0


def test_melee_aim_recommends_reposition_when_bystander_blocks_every_angle():
    player = (2, 2)
    bystander = {"x": 3, "y": 2, "hp": 5, "kind": "peaceful"}
    target = {"x": 4, "y": 2, "hp": 8, "kind": "enemy"}

    angle = best_attack_angle(
        player, target, [bystander, target], open_cells(),
        reach=2, ranged=False,
    )

    assert angle is None


def test_ranged_aim_reproduces_server_ray_to_visible_target():
    target = {"x": 6, "y": 2, "hp": 8, "kind": "enemy"}

    angle = best_attack_angle(
        (2, 2), target, [target], open_cells(),
        reach=5, ranged=True,
    )

    assert angle == 0.0


def test_ranged_aim_does_not_fire_through_opaque_terrain():
    target = {"x": 6, "y": 2, "hp": 8, "kind": "enemy"}
    cells = open_cells()
    cells[(4, 2)] = 1  # TREE

    angle = best_attack_angle(
        (2, 2), target, [target], cells,
        reach=5, ranged=True,
    )

    assert angle is None
