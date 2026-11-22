"""Расчёт профиля и состава команды. Модуль работает без сетевых запросов."""

from collections import Counter
from itertools import combinations


BELBIN_SOURCE = "https://www.belbin.com/about/belbin-team-roles"
SOCIONICS_SOURCE = "https://intertype.socionic.info/index_ru.html"
TYPE_NAMES_SOURCE = "https://www.andrewbozhko.com/16-sociotipov"

# Формулировки для самонаблюдения написаны для этого приложения.
ROLE_ROWS = (
    ("plant", "Генератор идей", "Предлагает новые варианты решения.",
     "Когда команде нужен выбор, я предлагаю несколько разных решений."),
    ("monitor", "Аналитик-стратег", "Сравнивает варианты по критериям.",
     "Перед выбором решения я сопоставляю варианты с критериями проекта."),
    ("coordinator", "Координатор", "Согласует цель и распределяет ответственность.",
     "Я уточняю общий результат и договариваюсь, кто за что отвечает."),
    ("resource", "Исследователь ресурсов", "Находит внешние связи и возможности.",
     "Я нахожу людей и ресурсы, которых команде пока не хватает."),
    ("implementer", "Исполнитель", "Переводит замысел в практические шаги.",
     "Получив идею, я разбиваю её на шаги и приступаю к выполнению."),
    ("finisher", "Педант", "Проверяет детали и готовность работы к сдаче.",
     "Перед сдачей я проверяю результат по списку и исправляю недочёты."),
    ("teamworker", "Душа команды", "Помогает участникам услышать друг друга.",
     "Когда коллеги расходятся во мнениях, я помогаю им услышать друг друга."),
    ("shaper", "Мотиватор", "Помогает перейти от обсуждения к действию.",
     "Если работа остановилась, я предлагаю следующий шаг и беру его в работу."),
    ("specialist", "Специалист", "Вносит глубокие знания в предметной области.",
     "Я разбираю узкие технические или предметные вопросы, когда нужен опыт."),
)
ROLE_IDS = {row[0] for row in ROLE_ROWS}
ROLE_LABELS = {row[0]: row[1] for row in ROLE_ROWS}

AXIS_ROWS = (
    ("interaction", "Работа с идеей", "Обсудить с другими", "Обдумать самостоятельно",
     ("С чего мне удобнее начать, получив новое задание?",
      "Как я предпочитаю готовить предложение к встрече?")),
    ("information", "Рассмотрение задачи", "Исследовать возможности", "Разобрать конкретные факты",
     ("Что я делаю в первую очередь, когда оцениваю идею?",
      "С какого подхода я начинаю анализ нового запроса?")),
    ("decision", "Выбор решения", "Сопоставить критерии", "Учесть позиции людей",
     ("Что для меня естественнее сделать первым при выборе варианта?",
      "С чего я начинаю, если команде нужно согласовать изменения?")),
    ("structure", "Организация работы", "Наметить порядок заранее", "Уточнять по ходу",
     ("Как мне удобнее организовать новый этап проекта?",
      "Как я предпочитаю готовить последовательность задач перед началом работы?")),
)
AXIS_LETTERS = ("EI", "NS", "TF", "JP")

# Порядок строк и столбцов соответствует таблице Международного института соционики.
# Последняя колонка кодирует четыре полюса; это техническая запись, а не тест MBTI.
TYPE_ROWS = (
    ("ILE", "Дон Кихот", "ИЛЭ", "ENTP"), ("SEI", "Дюма", "СЭИ", "ISFP"),
    ("ESE", "Гюго", "ЭСЭ", "ESFJ"), ("LII", "Робеспьер", "ЛИИ", "INTJ"),
    ("EIE", "Гамлет", "ЭИЭ", "ENFJ"), ("LSI", "Максим Горький", "ЛСИ", "ISTJ"),
    ("SLE", "Жуков", "СЛЭ", "ESTP"), ("IEI", "Есенин", "ИЭИ", "INFP"),
    ("SEE", "Наполеон", "СЭЭ", "ESFP"), ("ILI", "Бальзак", "ИЛИ", "INTP"),
    ("LIE", "Джек Лондон", "ЛИЭ", "ENTJ"), ("ESI", "Драйзер", "ЭСИ", "ISFJ"),
    ("LSE", "Штирлиц", "ЛСЭ", "ESTJ"), ("EII", "Достоевский", "ЭИИ", "INFJ"),
    ("IEE", "Гексли", "ИЭЭ", "ENFP"), ("SLI", "Габен", "СЛИ", "ISTP"),
)
TYPE_INDEX = {row[0]: i for i, row in enumerate(TYPE_ROWS)}

# Коды даны с позиции участника строки. Для заказа и ревизии направление важно.
RELATION_ROWS = {
    "ID": ("identity", "Тождественные", "Как разделить похожие предпочтения между разными задачами?"),
    "DU": ("dual", "Дуальные", "Кто отвечает за результат и как второй участник подключится?"),
    "AC": ("activation", "Активация", "Как выбрать одну идею для проверки до следующей встречи?"),
    "MI": ("mirror", "Зеркальные", "Как сверить представления о результате на одном примере?"),
    "BG": ("request_giver", "Социальный заказ: первый задаёт запрос", "Каким будет подтверждение, что запрос понят одинаково?"),
    "SV": ("supervisor", "Ревизия: первый проверяет", "Как согласовать критерии проверки и право ответить на замечания?"),
    "BU": ("business", "Деловые", "Как согласовать формат передачи результатов друг другу?"),
    "MG": ("mirage", "Миражные", "Что каждый считает законченным результатом этапа?"),
    "SE": ("superego", "Суперэго", "Как участники заранее обозначат свои ожидания от работы?"),
    "EX": ("extinguishment", "Погашение", "Как фиксировать разные доводы перед выбором решения?"),
    "QI": ("quasi_identity", "Квазитождественные", "Какие термины из задачи стоит пояснить на примере?"),
    "CF": ("conflict", "Конфликтные", "Какой порядок выбора решения устроит обоих при разногласии?"),
    "BR": ("request_receiver", "Социальный заказ: первый принимает запрос", "Каким будет подтверждение, что запрос понят одинаково?"),
    "SP": ("supervisee", "Ревизия: первый получает обратную связь", "Как согласовать критерии проверки и право ответить на замечания?"),
    "KI": ("kindred", "Родственные", "Как распределить общую область интереса и остальные задачи?"),
    "SD": ("semi_dual", "Полудуальные", "В каких случаях потребуется дополнительная сверка действий?"),
}
# В таблице МИС дана роль партнёра («кто он мне?»); здесь хранится роль первого участника.
RELATION_MATRIX = (
    "ID DU AC MI BG SV BU MG SE EX QI CF BR SP KI SD".split(),
    "DU ID MI AC SV BG MG BU EX SE CF QI SP BR SD KI".split(),
    "AC MI ID DU KI SD BR SP QI CF SE EX BU MG BG SV".split(),
    "MI AC DU ID SD KI SP BR CF QI EX SE MG BU SV BG".split(),
    "BR SP KI SD ID DU AC MI BG SV BU MG SE EX QI CF".split(),
    "SP BR SD KI DU ID MI AC SV BG MG BU EX SE CF QI".split(),
    "BU MG BG SV AC MI ID DU KI SD BR SP QI CF SE EX".split(),
    "MG BU SV BG MI AC DU ID SD KI SP BR CF QI EX SE".split(),
    "SE EX QI CF BR SP KI SD ID DU AC MI BG SV BU MG".split(),
    "EX SE CF QI SP BR SD KI DU ID MI AC SV BG MG BU".split(),
    "QI CF SE EX BU MG BG SV AC MI ID DU KI SD BR SP".split(),
    "CF QI EX SE MG BU SV BG MI AC DU ID SD KI SP BR".split(),
    "BG SV BU MG SE EX QI CF BR SP KI SD ID DU AC MI".split(),
    "SV BG MG BU EX SE CF QI SP BR SD KI DU ID MI AC".split(),
    "KI SD BR SP QI CF SE EX BU MG BG SV AC MI ID DU".split(),
    "SD KI SP BR CF QI EX SE MG BU SV BG MI AC DU ID".split(),
)


def catalog():
    """Вернуть независимую копию справочников для экрана профиля."""
    return {
        "roles": [dict(id=k, label=l, description=d, question=q) for k, l, d, q in ROLE_ROWS],
        "types": [dict(id=k, label=l, code=c) for k, l, c, _ in TYPE_ROWS],
        "axes": [dict(id=k, label=l, left=a, right=b, questions=list(q))
                 for k, l, a, b, q in AXIS_ROWS],
        "sources": {"belbin": BELBIN_SOURCE, "types": TYPE_NAMES_SOURCE,
                    "relations": SOCIONICS_SOURCE},
        "role_scale": ["Пока не беру", "Изредка", "Часто", "Обычно беру на себя"],
        "role_rule": "После девяти ответов предлагаются роли с максимальной оценкой от 2 баллов. "
                     "Равные максимумы сохраняются. Если все оценки одинаковы, выбор остаётся за участником.",
        "type_rule": "Каждый из двух ответов даёт по оси −1, 0 или +1. При двух ответах знак суммы "
                     "выбирает полюс. Нулевая сумма или пропуск оставляют ось открытой. "
                     "Самоописание можно сверить с опытом и изменить.",
    }


def _known_ids(values, allowed, field):
    if not isinstance(values, list):
        raise ValueError(f"{field}: нужен список.")
    if any(not isinstance(item, str) or item not in allowed for item in values):
        raise ValueError(f"{field}: неизвестное значение.")
    return list(dict.fromkeys(values))


def assess(role_scores, axis_scores):
    """Предварительные подсказки по авторской анкете; готовность взять роль подтверждает участник."""
    if not isinstance(role_scores, dict) or not isinstance(axis_scores, dict):
        raise ValueError("Ответы на анкету должны быть объектами.")
    axis_ids = {a[0] for a in AXIS_ROWS}
    if role_scores.keys() - ROLE_IDS or axis_scores.keys() - axis_ids:
        raise ValueError("Неизвестный вопрос анкеты.")
    scores = {k: n for k, n in role_scores.items() if n is not None}
    if any(type(n) is not int or n not in range(4) for n in scores.values()):
        raise ValueError("Оценка роли должна быть целым числом от 0 до 3.")
    suggested = []
    if len(scores) == len(ROLE_ROWS) and len(set(scores.values())) > 1:
        peak = max(scores.values())
        if peak >= 2:
            suggested = [k for k, *_ in ROLE_ROWS if scores[k] == peak]

    axes = {}
    letters = []
    for (axis_id, *_), poles in zip(AXIS_ROWS, AXIS_LETTERS):
        answers = axis_scores.get(axis_id, [None, None])
        if not isinstance(answers, list) or len(answers) != 2:
            raise ValueError("Для каждой оси нужны два ответа либо пропуска.")
        known = [n for n in answers if n is not None]
        if any(type(n) is not int or n not in (-1, 0, 1) for n in known):
            raise ValueError("Выберите левый полюс, середину, правый полюс или пропуск.")
        score = sum(known)
        side = None
        if len(known) == 2 and score:
            side = "left" if score < 0 else "right"
        axes[axis_id] = dict(score=score, answered=len(known), side=side)
        letters.append({"left": poles[0], "right": poles[1], None: None}[side])

    candidates = [
        key for key, _, _, profile in TYPE_ROWS
        if all(choice is None or choice == letter for choice, letter in zip(letters, profile))
    ]
    return {"roles": suggested, "type": candidates[0] if len(candidates) == 1 else None,
            "axes": axes, "candidates": candidates, "role_answered": len(scores)}


def _skills(values):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("Навыки должны быть списком из не более 100 названий.")
    unique = {}
    for value in values:
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120:
            raise ValueError("Название навыка должно содержать от 1 до 120 символов.")
        skill = " ".join(value.split())
        unique.setdefault(skill.casefold(), skill)
    return list(unique.values())


def _profile(member):
    if not isinstance(member, dict):
        raise ValueError("Нужна карточка участника.")
    key, name = member.get("id"), member.get("name")
    if not isinstance(key, str) or not 1 <= len(key.strip()) <= 100:
        raise ValueError("Укажите корректный идентификатор участника.")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160:
        raise ValueError("Укажите имя участника длиной до 160 символов.")
    typ, available = member.get("type"), member.get("available")
    if typ is not None and (not isinstance(typ, str) or typ not in TYPE_INDEX):
        raise ValueError("Неизвестный социотип.")
    if available is not None and type(available) is not bool:
        raise ValueError("Доступность может быть подтверждена, исключена или неизвестна.")
    return {"id": key.strip(), "name": name.strip(),
            "roles": _known_ids(member.get("roles", []), ROLE_IDS, "Роли"),
            "type": typ, "skills": _skills(member.get("skills", [])), "available": available}


def _pair(left, right):
    common = set(left["roles"]) & set(right["roles"])
    difference = set(left["roles"]) ^ set(right["roles"])
    pair = {
        "left": left["id"], "right": right["id"],
        "shared_roles": [k for k, *_ in ROLE_ROWS if k in common],
        "complementary_roles": [k for k, *_ in ROLE_ROWS if k in difference],
        "relation_id": None, "reverse_relation_id": None,
        "relation": None, "reverse_relation": None,
        "signal": "unknown",
        "question": "Кто за какую задачу готов отвечать на ближайшем этапе?",
    }
    if left["type"] and right["type"]:
        i, j = TYPE_INDEX[left["type"]], TYPE_INDEX[right["type"]]
        relation, label, question = RELATION_ROWS[RELATION_MATRIX[i][j]]
        reverse, reverse_label, _ = RELATION_ROWS[RELATION_MATRIX[j][i]]
        pair.update(relation_id=relation, relation=label, reverse_relation_id=reverse,
                    reverse_relation=reverse_label, question=question)
        pair["signal"] = ("complement" if relation == "dual" else
                          "discuss" if relation in ("conflict", "supervisor", "supervisee") else "possible")

    different = ", ".join(ROLE_LABELS[r].lower() for r in pair["complementary_roles"])
    shared = ", ".join(ROLE_LABELS[r].lower() for r in pair["shared_roles"])
    if not left["roles"] or not right["roles"]:
        strength = "Уточните роли обоих участников, чтобы увидеть, чем они могут дополнять друг друга."
    elif different:
        strength = "У пары есть разные заявленные роли: " + different + "."
    else:
        strength = "Для заявленных ролей есть взаимная подмена: " + shared + "."
    if relation_note := {
        "dual": " В модели соционики эти типы описаны как взаимодополняющие.",
        "activation": " По справочнику эта пара относится к отношениям активации.",
    }.get(pair["relation_id"]):
        strength += relation_note
    risk = {
        "conflict": "По справочнику это конфликтное отношение. Полезно заранее выбрать способ разрешения разногласий.",
        "supervisor": "Ревизия направлена от первого участника ко второму. Согласуйте границы и критерии обратной связи.",
        "supervisee": "Ревизия направлена от второго участника к первому. Согласуйте границы и критерии обратной связи.",
        "request_giver": "Первый участник передаёт запрос второму. Полезно вслух сверить ожидаемый результат.",
        "request_receiver": "Второй участник передаёт запрос первому. Полезно вслух сверить ожидаемый результат.",
    }.get(pair["relation_id"])
    if risk is None and pair["signal"] == "unknown":
        risk = "Без двух указанных социотипов интертипное отношение определить нельзя."
    if shared:
        overlap = "Для общих ролей договоритесь, кто отвечает за итог: " + shared + "."
        risk = (risk + " " if risk else "") + overlap
    pair["strength"] = strength
    pair["risk"] = risk or "Проверьте на общей задаче, как участники передают результат друг другу."
    return pair


def team_review(assignments, pairs):
    """Сводка по ролям этапа и всем связям между участниками выбранного состава."""
    role_balance = {
        "uncovered": [role for role, owners in assignments.items() if not owners],
        "single_owner": [role for role, owners in assignments.items() if len(owners) == 1],
        "backed_up": [role for role, owners in assignments.items() if len(owners) > 1],
    }
    signals = Counter(pair["signal"] for pair in pairs)
    communication = {
        "total": len(pairs),
        "known": len(pairs) - signals["unknown"],
        "unknown": signals["unknown"],
        "complement": signals["complement"],
        "discuss": signals["discuss"],
        "other": signals["possible"],
    }
    return {"role_balance": role_balance, "communication": communication}


def analyze(required_roles, members, required_skills=None):
    """Покрытие задач этапа и тематические вопросы к каждой уникальной паре."""
    required = _known_ids(required_roles, ROLE_IDS, "Требуемые роли")
    skills = _skills([] if required_skills is None else required_skills)
    if not isinstance(members, list) or len(members) > 100:
        raise ValueError("В одном составе можно сравнить до 100 участников.")
    profiles = [_profile(m) for m in members]
    if len({p["id"] for p in profiles}) != len(profiles):
        raise ValueError("В составе повторяется идентификатор участника.")

    available = [p for p in profiles if p["available"] is True]
    unconfirmed = [p for p in profiles if p["available"] is None]
    assignments = {r: [p["id"] for p in available if r in p["roles"]] for r in required}
    possible = {r: [p["id"] for p in unconfirmed if r in p["roles"]] for r in required}
    covered = [r for r in required if assignments[r]]
    missing = [r for r in required if not assignments[r]]
    skill_assignments = {s: [] for s in skills}
    for p in available:
        portfolio = {s.casefold() for s in p["skills"]}
        for s in skills:
            if s.casefold() in portfolio:
                skill_assignments[s].append(p["id"])
    pairs = [_pair(left, right) for left, right in combinations(profiles, 2)]
    return {
        "required_roles": required, "covered_roles": covered, "missing_roles": missing,
        "coverage": {"covered": len(covered), "total": len(required),
                     "percent": round(100 * len(covered) / len(required), 1) if required else None},
        "assignments": assignments, "possible_assignments": possible,
        "skills": {"assignments": skill_assignments, "missing": [s for s in skills if not skill_assignments[s]]},
        "availability": {"available": [p["id"] for p in available],
                         "unavailable": [p["id"] for p in profiles if p["available"] is False],
                         "unknown": [p["id"] for p in unconfirmed]},
        "pairs": pairs,
        "team_review": team_review(assignments, pairs),
        "members": profiles,
    }
