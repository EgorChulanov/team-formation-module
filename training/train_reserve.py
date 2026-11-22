"""Обучение локальной сети на воспроизводимых синтетических сценариях выпадения участника."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from match_ranker import FEATURES, MODEL_ID, WEIGHTS, hidden


def cases(seed, count):
    """Метка получается удалением каждого участника и повторным подсчётом покрытия."""
    rng = random.Random(seed)
    for _ in range(count):
        n = rng.choice((2, 2, 3, 4, 5, 6, 8, 12, 20, 48, 96))
        tasks = rng.randint(1, 28)
        masks = [0] * n
        for j in range(tasks):
            degree = rng.choice((0, 1, 1, 2, min(n, 4)))
            for i in rng.sample(range(n), degree):
                masks[i] |= 1 << j
        prefix = [0]
        reserve = 0
        for mask in masks:
            reserve |= prefix[-1] & mask
            prefix.append(prefix[-1] | mask)
        suffix = 0
        remaining = 0
        for i in reversed(range(n)):
            remaining += (suffix | prefix[i]).bit_count()
            suffix |= masks[i]
        inputs = (prefix[-1].bit_count() / tasks, reserve.bit_count() / tasks, 1 / n)
        yield inputs, remaining / (n * tasks)


def solve(matrix):
    """Решить небольшую регуляризованную систему для выходного слоя с выбором ведущей строки."""
    n = len(matrix)
    for k in range(n):
        pivot = max(range(k, n), key=lambda r: abs(matrix[r][k]))
        matrix[k], matrix[pivot] = matrix[pivot], matrix[k]
        value = matrix[k][k]
        matrix[k] = [x / value for x in matrix[k]]
        for i in range(n):
            if i != k:
                factor = matrix[i][k]
                matrix[i] = [v - factor * u for v, u in zip(matrix[i], matrix[k])]
    return [row[-1] for row in matrix]


def main():
    # Односкрытая сеть типа extreme learning machine. Выходной слой обучается
    # гребневой регрессией; входные веса нелинейных нейронов воспроизводимы.
    rng = random.Random(87)
    w1 = [[rng.uniform(-2.5, 2.5) for _ in FEATURES] for _ in range(28)]
    b1 = [rng.uniform(-1.25, 1.25) for _ in w1]
    count = 4096
    rows = [(hidden(x, w1, b1) + [1.0], y) for x, y in cases(6881, count)]
    width = len(w1) + 1
    gram = [[sum(x[i] * x[j] for x, _ in rows) + (1e-7 if i == j else 0)
             for j in range(width)] + [sum(x[i] * y for x, y in rows)] for i in range(width)]
    weights = solve(gram)
    test = list(cases(47099, 1024))
    error = sum(abs(y - (weights[-1] + sum(w * h for w, h in zip(weights, hidden(x, w1, b1)))))
                for x, y in test) / len(test)
    model = {"model": MODEL_ID, "features": list(FEATURES), "hidden_weights": w1, "hidden_bias": b1,
             "output_weights": weights[:-1], "output_bias": weights[-1],
             "synthetic_training_cases": count, "synthetic_holdout_cases": len(test),
             "synthetic_mean_absolute_error": error}
    WEIGHTS.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    print(f"{MODEL_ID}: {count} учебных составов, {len(test)} контрольных; средняя ошибка {error*100:.3f} п.п.")


if __name__ == "__main__":
    main()
