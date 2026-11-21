"""Локальная модель расстановки акцентов в объяснении состава команды.

Модель видит восемь долей и признаков, но не имена, роли или социотипы людей.
Текст карточек строится из результатов engine.analyze, а не из весов модели.
"""

import json
from functools import lru_cache
from math import tanh
from pathlib import Path

from engine import ROLE_LABELS

FEATURES = (
    "stage_defined", "role_gap", "skill_gap", "unavailable", "availability_unknown",
    "unknown_pairs", "known_pairs", "reserve",
)
TOPICS = ("stage", "roles", "skills", "availability", "profiles", "pairs", "reserve", "coverage")
MODEL_ID = "explain-ranker-1"
WEIGHTS = Path(__file__).with_name("ranker_weights.json")



def fraction(numerator, denominator):
    return numerator / denominator if denominator else 0.0


@lru_cache(maxsize=1)
def load_model():
    parameters = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    if parameters["features"] != list(FEATURES) or parameters["topics"] != list(TOPICS):
        raise ValueError("Несовместимая схема весов локальной модели пояснений.")
    return parameters


def forward(features, model):
    """Два плотных слоя. Возвращает оценки приоритета тем до нормализации."""
    def layer(inputs, weights, biases):
        return [bias + sum(x * weight for x, weight in zip(inputs, row))
                for row, bias in zip(weights, biases)]

    hidden = [tanh(value) for value in layer(features, model["w1"], model["b1"])]
    return layer(hidden, model["w2"], model["b2"])


def list_roles(role_ids):
    return ", ".join(ROLE_LABELS[role].lower() for role in role_ids)


def feature_vector(analysis):
    pairs = analysis["pairs"]
    known = sum(bool(pair.get("relation")) for pair in pairs)
    available = analysis["availability"]
    reserved = sum(len(ids) > 1 for ids in analysis["assignments"].values())
    required = len(analysis["required_roles"])
    skill_total = len(analysis["skills"]["assignments"])
    members = len(analysis["members"])
    return [
        float(bool(required)),
        fraction(len(analysis["missing_roles"]), required),
        fraction(len(analysis["skills"]["missing"]), skill_total),
        fraction(len(available["unavailable"]), members),
        fraction(len(available["unknown"]), members),
        fraction(len(pairs) - known, len(pairs)),
        fraction(known, len(pairs)),
        fraction(reserved, required),
    ]


def available_insights(analysis):
    """Каждая карточка появляется только при наличии фактов для неё."""
    result = {}

    def add(kind, title, text, question, evidence):
        result[kind] = dict(kind=kind, title=title, text=text, question=question, evidence=evidence)

    members = analysis["members"]
    required = analysis["required_roles"]
    missing = analysis["missing_roles"]
    available = analysis["availability"]
    role_count = len(required)
    covered = len(analysis["covered_roles"])
    if not required:
        add("stage", "Выберите роли для этапа",
            "Для расчёта покрытия нужны виды работы, которые команда должна выполнить сейчас.",
            "Кто предложит варианты, кто сравнит их и кто проверит результат?",
            "В запросе этапа выбрано ролей: 0.")
    elif missing:
        add("roles", "Роли без подтверждённого исполнителя",
            f"Пока открыты роли: {list_roles(missing)}.",
            "Кто готов взять эти задачи и располагает временем на этом этапе?",
            f"Закрыто ролей: {covered} из {role_count}.")
    else:
        add("coverage", "У каждой роли есть исполнитель",
            "По каждой роли этапа в расчёте есть хотя бы один доступный участник.",
            "Как проверить загрузку людей, которые взяли несколько задач?",
            f"Закрыто ролей: {covered} из {role_count}.")
    skills = analysis["skills"]["missing"]
    if skills:
        add("skills", "Навыки, которые нужно подтвердить",
            "В запросе остались навыки без подтверждённого покрытия: " + ", ".join(skills) + ".",
            "Кто может показать пример нужной работы или помочь на этом этапе?",
            f"Навыков без доступного исполнителя: {len(skills)}.")
    absent, unknown = len(available["unavailable"]), len(available["unknown"])
    if absent or unknown:
        add("availability", "Доступность состава",
            "Проверьте распределение задач с учётом занятости и ещё не подтверждённых сроков.",
            "Кто точно сможет участвовать в нужный период и кому потребуется замена?",
            f"Из {len(members)} участников недоступны: {absent}. Доступность не указана: {unknown}.")
    pairs = analysis["pairs"]
    known_pairs = [pair for pair in pairs if pair.get("relation")]
    if len(known_pairs) < len(pairs):
        add("profiles", "Попарный разбор доступен частично",
            "Для части пар пока можно обсудить роли без справочного описания социотипов.",
            "Для каких пар полезнее обсудить прошлый опыт совместной работы?",
            f"Обе стороны указали социотип в {len(known_pairs)} из {len(pairs)} пар.")
    if known_pairs:
        pair = known_pairs[0]
        names = {person["id"]: person["name"] for person in members}
        left, right = names.get(pair["left"], pair["left"]), names.get(pair["right"], pair["right"])
        question = pair.get("question") or "Какие правила принятия решений вы хотите согласовать заранее?"
        reverse = pair.get("reverse_relation")
        view = f"{left} → {right}: {pair['relation']}"
        if reverse and reverse != pair["relation"]:
            view += f". {right} → {left}: {reverse}"
        add("pairs", "Вопрос для совместного обсуждения",
            "Справочник поясняет выбранную пару. Опыт совместной работы помогут уточнить сами участники.",
            question, view + ".")
    shared = [role for role, ids in analysis["assignments"].items() if len(ids) > 1]
    if shared:
        add("reserve", "Одна роль у нескольких участников",
            "Для этих ролей можно согласовать основного ответственного и подмену.",
            "Кто примет итоговое решение и кому можно передать задачу при необходимости?",
            "Несколькими участниками закрыты роли: " + list_roles(shared) + ".")
    return result


def explain(analysis):
    """Выбрать до четырёх актуальных тем и дать основание для каждой из них."""
    members = analysis["members"]
    if not members:
        return {"mode": "empty", "model": MODEL_ID, "summary": "В составе пока нет участников.",
                "insights": [], "limitation": "Для содержательного разбора добавьте хотя бы один профиль."}
    candidates = available_insights(analysis)
    scores = forward(feature_vector(analysis), load_model())
    priorities = dict(zip(TOPICS, scores))
    keys = sorted(candidates, key=lambda key: priorities[key], reverse=True)[:4]
    selected = [candidates[key] for key in keys]
    first = selected[0]
    return {
        "mode": "local-neural", "model": MODEL_ID,
        "summary": first["question"],
        "insights": selected,
        "limitation": "Локальная нейросеть расставляет темы по порядку на основе примеров проектных ситуаций. "
                      "Пояснения опираются на введённые данные. Порядок тем не измеряет совместимость людей.",
    }
