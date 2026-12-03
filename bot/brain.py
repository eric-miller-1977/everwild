"""Tiny online Q-learning network for the standalone Everwild bot.

The model ranks feasible high-level intentions. Pathfinding and action
validation remain deterministic, so the network cannot invent protocol actions.
"""
from __future__ import annotations

import json
import math
import os
import random
import tempfile
from collections import deque
from pathlib import Path


INTENTS = (
    "escape", "survival", "combat", "gather",
    "hunt", "explore", "prepare", "wait",
)
INPUT_SIZE = 16
HIDDEN_SIZE = 16
MODEL_VERSION = 1


def default_brain_path() -> Path:
    """Return the shared per-user model path, honoring XDG_STATE_HOME."""
    state_home = Path(
        os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")
    )
    return state_home / "everwild" / "bot-brain.json"


class NeuralBrain:
    """Small tanh MLP trained online with Q-learning and replay samples."""

    def __init__(self, path=None, learning_rate=0.003, gamma=0.92,
                 epsilon=0.30, min_epsilon=0.05, seed=None):
        self.path = Path(path).expanduser() if path is not None else None
        self.learning_rate = float(learning_rate)
        self.gamma = float(gamma)
        self.epsilon = float(epsilon)
        self.min_epsilon = float(min_epsilon)
        self.rng = random.Random(seed)
        self.hidden_size = HIDDEN_SIZE
        self.weights_in = [
            [self.rng.uniform(-0.08, 0.08) for _ in range(INPUT_SIZE)]
            for _ in range(self.hidden_size)
        ]
        self.bias_hidden = [0.0] * self.hidden_size
        self.weights_out = [
            [self.rng.uniform(-0.08, 0.08) for _ in range(self.hidden_size)]
            for _ in INTENTS
        ]
        self.bias_out = [0.0] * len(INTENTS)
        self.training_steps = 0
        self.replay = deque(maxlen=256)
        if self.path is not None and self.path.exists():
            self.load()

    @staticmethod
    def _check_state(state):
        values = [float(value) for value in state]
        if len(values) != INPUT_SIZE:
            raise ValueError(
                f"expected {INPUT_SIZE} state features, got {len(values)}"
            )
        if not all(math.isfinite(value) for value in values):
            raise ValueError("state features must be finite")
        return values

    def _forward(self, state):
        values = self._check_state(state)
        hidden = []
        for weights, bias in zip(self.weights_in, self.bias_hidden):
            total = bias + sum(w * x for w, x in zip(weights, values))
            hidden.append(math.tanh(total))
        outputs = []
        for weights, bias in zip(self.weights_out, self.bias_out):
            outputs.append(bias + sum(w * h for w, h in zip(weights, hidden)))
        return hidden, outputs

    def predict(self, state):
        """Return one estimated Q-value per high-level intention."""
        _, outputs = self._forward(state)
        return dict(zip(INTENTS, outputs))

    def choose(self, state, available_intents):
        """Select only from currently feasible intentions using epsilon-greedy."""
        available = tuple(dict.fromkeys(available_intents))
        if not available:
            raise ValueError("at least one intention must be available")
        unknown = set(available) - set(INTENTS)
        if unknown:
            raise ValueError(f"unknown intentions: {sorted(unknown)}")
        if self.rng.random() < self.epsilon:
            return self.rng.choice(available)

        values = self.predict(state)
        best_value = max(values[intent] for intent in available)
        best = [
            intent for intent in available
            if abs(values[intent] - best_value) <= 1e-12
        ]
        return self.rng.choice(best)

    def learn_transition(self, state, intent, reward, next_state=(),
                         next_intents=(), done=False):
        """Store one transition and train from a small replay batch."""
        if intent not in INTENTS:
            raise ValueError(f"unknown intention: {intent}")
        state_values = self._check_state(state)
        next_values = self._check_state(next_state) if next_state else [0.0] * INPUT_SIZE
        next_available = tuple(
            item for item in dict.fromkeys(next_intents) if item in INTENTS
        )
        self.replay.append((
            state_values, INTENTS.index(intent), float(reward),
            next_values, next_available, bool(done),
        ))

        batch_size = min(8, len(self.replay))
        for sample in self.rng.sample(tuple(self.replay), batch_size):
            self._train_one(*sample)

        self.training_steps += 1
        self.epsilon = max(self.min_epsilon, self.epsilon * 0.999)
        if self.path is not None and self.training_steps % 25 == 0:
            self.save()

    def _train_one(self, state, action_index, reward, next_state,
                   next_available, done):
        hidden, outputs = self._forward(state)
        if done or not next_available:
            target = reward
        else:
            next_q = self.predict(next_state)
            target = reward + self.gamma * max(
                next_q[intent] for intent in next_available
            )
        target = max(-5.0, min(5.0, target))
        error = max(-1.0, min(1.0, outputs[action_index] - target))

        old_output_weights = self.weights_out[action_index][:]
        for index, activation in enumerate(hidden):
            self.weights_out[action_index][index] -= (
                self.learning_rate * error * activation
            )
        self.bias_out[action_index] -= self.learning_rate * error

        for hidden_index, activation in enumerate(hidden):
            gradient = (
                error * old_output_weights[hidden_index]
                * (1.0 - activation * activation)
            )
            self.bias_hidden[hidden_index] -= self.learning_rate * gradient
            weights = self.weights_in[hidden_index]
            for input_index, value in enumerate(state):
                weights[input_index] -= (
                    self.learning_rate * gradient * value
                )

    def save(self):
        """Atomically persist weights and exploration rate."""
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": MODEL_VERSION,
            "input_size": INPUT_SIZE,
            "hidden_size": self.hidden_size,
            "intents": list(INTENTS),
            "learning_rate": self.learning_rate,
            "gamma": self.gamma,
            "epsilon": self.epsilon,
            "min_epsilon": self.min_epsilon,
            "training_steps": self.training_steps,
            "weights_in": self.weights_in,
            "bias_hidden": self.bias_hidden,
            "weights_out": self.weights_out,
            "bias_out": self.bias_out,
        }
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self.path.parent,
                prefix=f".{self.path.name}.", suffix=".tmp", delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump(payload, stream, separators=(",", ":"))
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    def load(self):
        """Load a compatible model; reject malformed or incompatible files."""
        with self.path.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
        if payload.get("version") != MODEL_VERSION:
            raise ValueError("unsupported bot brain model version")
        if payload.get("intents") != list(INTENTS):
            raise ValueError("bot brain intentions do not match this version")

        hidden_size = int(payload.get("hidden_size", 0))
        if hidden_size != HIDDEN_SIZE or payload.get("input_size") != INPUT_SIZE:
            raise ValueError("bot brain dimensions do not match this version")

        def matrix(name, rows, columns):
            result = payload[name]
            if len(result) != rows or any(len(row) != columns for row in result):
                raise ValueError(f"invalid {name} dimensions")
            values = [[float(value) for value in row] for row in result]
            if not all(math.isfinite(value) for row in values for value in row):
                raise ValueError(f"non-finite values in {name}")
            return values

        def vector(name, size):
            result = payload[name]
            if len(result) != size:
                raise ValueError(f"invalid {name} dimensions")
            values = [float(value) for value in result]
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f"non-finite values in {name}")
            return values

        self.weights_in = matrix("weights_in", HIDDEN_SIZE, INPUT_SIZE)
        self.bias_hidden = vector("bias_hidden", HIDDEN_SIZE)
        self.weights_out = matrix("weights_out", len(INTENTS), HIDDEN_SIZE)
        self.bias_out = vector("bias_out", len(INTENTS))
        self.learning_rate = float(payload.get("learning_rate", self.learning_rate))
        self.gamma = float(payload.get("gamma", self.gamma))
        self.min_epsilon = float(payload.get("min_epsilon", self.min_epsilon))
        self.epsilon = max(
            self.min_epsilon,
            min(1.0, float(payload.get("epsilon", self.epsilon))),
        )
        self.training_steps = max(0, int(payload.get("training_steps", 0)))
