"""Учебная модель оценки покрытия требований при потере одного участника."""
import json
from functools import lru_cache
from math import tanh
from pathlib import Path

MODEL_ID = "coverage-reserve-1"
FEATURES = ("covered_share", "backup_share", "inverse_size")
WEIGHTS = Path(__file__).with_name("reserve_weights.json")


def hidden(inputs, weights, biases):
    return [tanh(bias + sum(x * w for x, w in zip(inputs, row)))
            for row, bias in zip(weights, biases)]


@lru_cache(maxsize=1)
def load_model():
    model = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    if model["model"] != MODEL_ID or model["features"] != list(FEATURES):
        raise ValueError("Несовместимые параметры нейросети подбора.")
    return model


@lru_cache(maxsize=8192)
def estimate(covered, backed_up, total, size):
    """Оценка средней доли требований, закрытых при исключении одного участника."""
    if not total or size < 2 or not covered:
        return 0.0
    model = load_model()
    features = (covered / total, backed_up / total, 1 / size)
    values = hidden(features, model["hidden_weights"], model["hidden_bias"])
    result = model["output_bias"] + sum(w * v for w, v in zip(model["output_weights"], values))
    return max(0.0, min(covered / total, result))
