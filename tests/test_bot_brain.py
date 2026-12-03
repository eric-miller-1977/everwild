"""Tests for the standalone bot's tiny online neural policy."""
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from bot.brain import INTENTS, INPUT_SIZE, NeuralBrain  # noqa: E402


def test_brain_returns_scores_for_every_intent():
    brain = NeuralBrain(seed=7)
    scores = brain.predict([0.0] * INPUT_SIZE)

    assert set(scores) == set(INTENTS)
    assert all(isinstance(value, float) for value in scores.values())


def test_brain_only_selects_from_available_intents():
    brain = NeuralBrain(epsilon=1.0, seed=5)

    choices = {
        brain.choose([0.0] * INPUT_SIZE, ("explore", "wait"))
        for _ in range(30)
    }

    assert choices <= {"explore", "wait"}
    assert choices


def test_brain_learns_from_terminal_reward_and_decays_exploration():
    brain = NeuralBrain(seed=11)
    state = [0.25] * INPUT_SIZE
    initial = brain.predict(state)["explore"]
    initial_epsilon = brain.epsilon

    brain.learn_transition(
        state, "explore", reward=1.0,
        next_state=[0.0] * INPUT_SIZE,
        next_intents=(), done=True,
    )

    assert brain.training_steps == 1
    assert brain.epsilon < initial_epsilon
    assert brain.predict(state)["explore"] > initial


def test_brain_persists_and_restores_learned_weights(tmp_path):
    path = tmp_path / "brain.json"
    brain = NeuralBrain(path=path, seed=13)
    state = [0.1 * index for index in range(INPUT_SIZE)]
    brain.learn_transition(
        state, "gather", reward=0.75,
        next_state=[0.0] * INPUT_SIZE,
        next_intents=(), done=True,
    )
    expected = brain.predict(state)
    brain.save()

    restored = NeuralBrain(path=path, seed=999)

    assert restored.training_steps == brain.training_steps
    assert restored.epsilon == brain.epsilon
    assert restored.predict(state) == expected


def test_brain_rejects_wrong_feature_count():
    brain = NeuralBrain(seed=17)

    try:
        brain.predict([0.0, 1.0])
    except ValueError as exc:
        assert "state features" in str(exc)
    else:
        raise AssertionError("wrong feature count should be rejected")
