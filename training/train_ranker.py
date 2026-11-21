"""Воспроизводимое обучение модели приоритетов на авторских учебных ситуациях.

Строка представляет 8 агрегатов в порядке FEATURES и приоритетные темы.
Шкала каждого целого числа от 0 до 4 соответствует доле от 0 до 1.
Ранги обозначают важность обсуждения в примере, не качество человека.
Обучающие записи синтетические. Оценок сотрудников или историй команд нет.
Команда: python3 training/train_ranker.py
"""

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from neural import FEATURES, MODEL_ID, TOPICS, forward

# Есть этап, доля незакрытых ролей, доля непокрытых навыков, недоступность,
# неизвестная доступность, доля пар без двух типов, доля известных пар, резерв.
# В строке ровно один независимый синтетический сценарий.
TRAIN = """
00000000 stage
00000400 stage profiles
00000220 stage pairs profiles
00000040 stage pairs
00030130 availability stage pairs profiles
00003400 stage availability profiles
00400040 skills stage pairs
00200400 stage skills profiles
00430220 availability skills stage profiles pairs
40000000 coverage
40000040 coverage pairs
40000400 profiles coverage
40000220 coverage profiles pairs
40000134 coverage reserve pairs profiles
40000044 reserve coverage pairs
40000404 profiles reserve coverage
41000040 roles pairs
42000400 roles profiles
43000130 roles pairs profiles
44000400 roles profiles
41100221 roles skills pairs profiles reserve
42100042 roles skills reserve pairs
43100040 roles skills pairs
44100400 roles skills profiles
41400040 skills roles pairs
41300042 skills roles reserve pairs
42400400 skills roles profiles
43400220 skills roles profiles pairs
44300040 roles skills pairs
44400400 roles skills profiles
40400400 skills coverage profiles
40100040 skills coverage pairs
40200134 skills reserve coverage pairs profiles
40300042 skills reserve coverage pairs
40030040 availability coverage pairs
41030040 availability roles pairs
42030040 availability roles pairs
41020220 availability roles profiles pairs
43010040 roles availability pairs
44020220 roles availability profiles pairs
40003130 availability coverage pairs profiles
41003400 availability roles profiles
44001400 roles availability profiles
40330220 availability skills coverage profiles pairs
40410040 skills availability coverage pairs
41430220 skills availability roles pairs profiles
41130220 availability roles skills profiles pairs
44210040 roles skills availability pairs
40000042 coverage reserve pairs
40000224 reserve coverage profiles pairs
41000133 roles reserve pairs profiles
40300131 skills coverage pairs profiles reserve
40000402 profiles coverage reserve
"""
# Отложенные сценарии: значения и сочетания не дублируют обучающие строки.
# Второй результат допускается только для примеров с равноценными темами.
HOLDOUT = """
40000130 coverage
00000130 stage
43000220 roles
41300130 skills
43200040 roles
42230220 availability
40130220 availability
40400220 skills
40000310 profiles coverage
"""

def parse(rows):
    for line in rows.strip().splitlines():
        codes, *ranking = line.split()
        if len(codes) != len(FEATURES):
            raise ValueError(line)
        yield [int(code) / 4 for code in codes], ranking


def sigmoid(value):
    return 1 / (1 + math.exp(-value))


def train():
    seed = 2141
    generator = random.Random(seed)
    hidden_count = 12
    def matrix(rows, cols):
        return [[generator.uniform(-0.45, 0.45) for _ in range(cols)] for _ in range(rows)]
    w1 = matrix(hidden_count, len(FEATURES))
    w2 = matrix(len(TOPICS), hidden_count)
    b1 = [0.0] * hidden_count
    b2 = [0.0] * len(TOPICS)
    importance = (0.94, 0.67, 0.48, 0.34, 0.22)
    examples = []
    for features, rank in parse(TRAIN):
        targets = [importance[rank.index(topic)] if topic in rank else 0.04 for topic in TOPICS]
        examples.append((features, targets))
    for epoch in range(1000):
        generator.shuffle(examples)
        learning_rate = 0.06 / (1 + epoch / 800)
        for x, targets in examples:
            hidden = [math.tanh(bias + sum(weight * val for weight, val in zip(row, x)))
                      for row, bias in zip(w1, b1)]
            pred = [sigmoid(bias + sum(weight * val for weight, val in zip(row, hidden)))
                    for row, bias in zip(w2, b2)]
            delta_out = [value - target for value, target in zip(pred, targets)]
            delta_hidden = [(1 - val * val) * sum(delta * row[j] for delta, row in zip(delta_out, w2))
                            for j, val in enumerate(hidden)]
            for i, delta in enumerate(delta_out):
                change = learning_rate * delta
                b2[i] -= change
                for j, val in enumerate(hidden):
                    w2[i][j] -= change * val
            for i, delta in enumerate(delta_hidden):
                change = learning_rate * delta
                b1[i] -= change
                for j, val in enumerate(x):
                    w1[i][j] -= change * val
    return {"model_id": MODEL_ID, "features": FEATURES, "topics": TOPICS,
            "training": {"seed": seed, "examples": len(examples), "epochs": 1000, "hidden_units": hidden_count},
            "w1": w1, "b1": b1, "w2": w2, "b2": b2}


def evaluate(model):
    passed = 0
    rows = list(parse(HOLDOUT))
    for x, expected in rows:
        logits = forward(x, model)
        first = TOPICS[max(range(len(TOPICS)), key=logits.__getitem__)]
        passed += int(first in expected)
        print(f"  {first:12s} | допустимо: {', '.join(expected)}")
    print(f"Попаданий по первой теме на отложенных учебных примерах: {passed}/{len(rows)}.")
    return {"holdout_examples": len(rows), "first_topic_hits": passed}


if __name__ == "__main__":
    model = train()
    model["evaluation"] = evaluate(model)
    (ROOT / "ranker_weights.json").write_text(
        json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
