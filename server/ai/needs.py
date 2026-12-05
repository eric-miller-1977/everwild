"""Shared, deterministic need updates for living NPCs."""

HUNGER_INCREASE_PER_TICK = 0.02
GRAZE_HUNGER_RELIEF_PER_TICK = 0.25


def update_hunger(npc, tick):
    """Advance normalized hunger (0=sated, 1=hungry) by elapsed world ticks.

    Grazing only relieves hunger during the NPC's already-scheduled graze
    interval. Missed AI updates are accounted for from the absolute tick,
    keeping the result independent of decision scheduling frequency.
    """
    hunger = min(1.0, max(0.0, float(getattr(npc, "ai_hunger", 1.0))))
    last_tick = getattr(npc, "ai_needs_tick", None)
    if last_tick is None:
        last_tick = tick

    elapsed = max(0, tick - last_tick)
    grazing_ticks = 0
    if getattr(npc, "ai_state", None) == "graze":
        graze_until = getattr(npc, "ai_graze_until", last_tick)
        grazing_ticks = max(0, min(tick, graze_until) - last_tick)
        grazing_ticks = min(elapsed, grazing_ticks)

    active_ticks = elapsed - grazing_ticks
    hunger += active_ticks * HUNGER_INCREASE_PER_TICK
    hunger -= grazing_ticks * GRAZE_HUNGER_RELIEF_PER_TICK

    npc.ai_hunger = min(1.0, max(0.0, hunger))
    npc.ai_needs_tick = max(last_tick, tick)
    return npc.ai_hunger


ENERGY_DRAIN_PER_TICK = 0.002
ENERGY_RECOVERY_PER_TICK = 0.03


def update_energy(npc, tick, *, resting=False):
    """Advance normalized energy (0=exhausted, 1=rested) by elapsed world ticks."""
    energy = min(1.0, max(0.0, float(getattr(npc, "ai_energy", 1.0))))
    last_tick = getattr(npc, "ai_energy_tick", None)
    if last_tick is None:
        last_tick = tick

    elapsed = max(0, tick - last_tick)
    rate = ENERGY_RECOVERY_PER_TICK if resting else -ENERGY_DRAIN_PER_TICK
    npc.ai_energy = min(1.0, max(0.0, energy + elapsed * rate))
    npc.ai_energy_tick = max(last_tick, tick)
    return npc.ai_energy
