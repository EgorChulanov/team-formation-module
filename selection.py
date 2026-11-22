"""Build alternative teams from confirmed availability, roles and stage skills."""

from itertools import combinations
from math import comb

from engine import _known_ids, _profile, _skills, analyze, ROLE_IDS
from neural import explain
from match_ranker import MODEL_ID as RANK_MODEL, estimate


def suggest(required_roles, required_skills, members, size, fixed_members=None):
    """Find two distinct compositions, preferring coverage and then variety."""
    roles = _known_ids(required_roles, ROLE_IDS, "Требуемые роли")
    skills = _skills(required_skills)
    if not roles and not skills:
        raise ValueError("Укажите хотя бы одну роль или один необходимый навык этапа.")
    if type(size) is not int or not 1 <= size <= 48:
        raise ValueError("Выберите размер команды от 1 до 48.")
    if not isinstance(members, list) or len(members) > 48:
        raise ValueError("Можно подобрать состав из списка до 48 участников.")
    profiles = [_profile(member) for member in members]
    if len({p["id"] for p in profiles}) != len(profiles):
        raise ValueError("У участников должны быть разные идентификаторы.")
    pool = sorted((p for p in profiles if p["available"] is True), key=lambda p: p["id"])
    if size > len(pool):
        raise ValueError(f"Для этого этапа подтвердили доступность участники: {len(pool)}. "
                         "Уменьшите состав или уточните доступность.")

    fixed = _known_ids([] if fixed_members is None else fixed_members,
                       {p["id"] for p in pool}, "Закреплённые доступные участники")
    if len(fixed) > size:
        raise ValueError("Размер состава меньше числа закреплённых участников.")
    fixed_ids = set(fixed)
    core = [p for p in pool if p["id"] in fixed_ids]
    pool = [p for p in pool if p["id"] not in fixed_ids]
    vacancies = size - len(core)

    skill_bits = {skill.casefold(): 1 << i for i, skill in enumerate(skills)}
    role_bits = {role: 1 << i for i, role in enumerate(roles)}
    def coverage_masks(person):
        return (sum(role_bits.get(r, 0) for r in person["roles"]),
                sum(skill_bits.get(s.casefold(), 0) for s in person["skills"]))
    masks = [coverage_masks(person) for person in pool]
    core_roles = core_skills = backup_roles = backup_skills = 0
    for person in core:
        rmask, smask = coverage_masks(person)
        backup_roles |= core_roles & rmask
        backup_skills |= core_skills & smask
        core_roles |= rmask
        core_skills |= smask

    def extend(state, i):
        indexes, covered_roles, covered_skills, second_roles, second_skills = state
        rmask, smask = masks[i]
        return (indexes + (i,), covered_roles | rmask, covered_skills | smask,
                second_roles | (covered_roles & rmask), second_skills | (covered_skills & smask))

    initial = ((), core_roles, core_skills, backup_roles, backup_skills)
    def score(state):
        indexes, role_mask, skill_mask, second_roles, second_skills = state
        roles_count = role_mask.bit_count()
        covered = roles_count + skill_mask.bit_count()
        backup = second_roles.bit_count() + second_skills.bit_count()
        reserve_score = estimate(covered, backup, len(roles) + len(skills), len(indexes) + len(core))
        return covered, roles_count, reserve_score

    def exact_states():
        for choice in combinations(range(len(pool)), vacancies):
            state = initial
            for i in choice:
                state = extend(state, i)
            yield state

    exhaustive = comb(len(pool), vacancies) <= 40000
    if exhaustive:
        states = list(exact_states())
    else:
        # Each tuple is sorted. Keep the strongest partial teams at each size.
        states = [initial]
        for length in range(vacancies):
            limit = len(pool) - (vacancies - length) + 1
            next_states = (extend(state, i) for state in states
                           for i in range(state[0][-1] + 1 if state[0] else 0, limit))
            states = sorted(next_states, key=score, reverse=True)[:96]

    first = max(states, key=score)
    selected = [first]
    if len(states) > 1:
        first_indexes = set(first[0])
        selected.append(max((state for state in states if state != first),
                            key=lambda state: (score(state), len(set(state[0]) - first_indexes))))
    variants = []
    for state in selected:
        indexes, role_mask, skill_mask, _, _ = state
        variants.append({"members": [p["id"] for p in core] + [pool[i]["id"] for i in indexes],
                         "covered_roles": role_mask.bit_count(), "total_roles": len(roles),
                         "covered_skills": skill_mask.bit_count(), "total_skills": len(skills),
                         "rank_model": RANK_MODEL, "reserve_estimate": round(score(state)[2], 4)})
    method = "Проверены все сочетания." if exhaustive else (
        "Выполнен приближённый поиск с сохранением до 96 вариантов на каждом шаге.")
    return {"variants": variants, "method": "exact" if exhaustive else "beam",
            "note": method + " Учитываются доступность, покрытие ролей и навыков. "
                    "При одинаковом покрытии предпочтение отдаётся числу закрытых ролей. "
                    "При дальнейшем равенстве нейросеть оценивает резерв при потере одного участника. "
                    "Соционические отношения представлены в попарном разборе."}


def match_projects(person_id, members, projects):
    """Найти проекты, где участник может закрыть ещё свободную роль или навык."""
    if not isinstance(members, list) or len(members) > 100:
        raise ValueError("Для поиска доступно до 100 профилей.")
    profiles = [_profile(item) for item in members]
    roster = {p["id"]: p for p in profiles}
    if len(roster) != len(profiles):
        raise ValueError("В базе повторяется идентификатор участника.")
    if not isinstance(person_id, str) or person_id not in roster:
        raise ValueError("Выберите участника из списка профилей.")
    candidate = roster[person_id]
    if candidate["available"] is not True:
        raise ValueError("Для поиска проекта подтвердите доступность участника.")
    if not isinstance(projects, list) or len(projects) > 30:
        raise ValueError("За один раз можно сравнить до 30 проектов.")

    matches = []
    excluded = {"already_member": 0, "full": 0, "no_open_role": 0}
    seen = set()
    for project in projects:
        if not isinstance(project, dict):
            raise ValueError("Для поиска нужна карточка проекта.")
        key, name = project.get("id"), project.get("name")
        if not isinstance(key, str) or not 1 <= len(key.strip()) <= 100 or key in seen:
            raise ValueError("У проектов должны быть разные непустые идентификаторы.")
        seen.add(key)
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160:
            raise ValueError("Укажите название проекта длиной до 160 символов.")
        assigned = _known_ids(project.get("members", []), roster, "Состав проекта")
        roles = _known_ids(project.get("required_roles", []), ROLE_IDS, "Роли проекта")
        skills = _skills(project.get("required_skills", []))
        capacity = project.get("capacity")
        if capacity is not None and (type(capacity) is not int or not 1 <= capacity <= 100):
            raise ValueError("Предельная численность проекта должна быть от 1 до 100.")
        if person_id in assigned:
            excluded["already_member"] += 1
            continue
        if capacity is not None and len(assigned) >= capacity:
            excluded["full"] += 1
            continue
        team = [roster[ident] for ident in assigned]
        before = analyze(roles, team, skills)
        added_roles = [r for r in before["missing_roles"] if r in candidate["roles"]]
        portfolio = {s.casefold() for s in candidate["skills"]}
        added_skills = [s for s in before["skills"]["missing"] if s.casefold() in portfolio]
        if not (added_roles if roles else added_skills):
            excluded["no_open_role"] += 1
            continue
        after = analyze(roles, team + [candidate], skills)
        discussion = explain(after)
        assignments = [*after["assignments"].values(), *after["skills"]["assignments"].values()]
        covered = sum(bool(people) for people in assignments)
        backup = sum(len(people) > 1 for people in assignments)
        reserve_score = estimate(covered, backup, len(assignments), len(after["availability"]["available"]))
        matches.append({
            "id": key, "name": name.strip(), "added_roles": added_roles,
            "added_skills": added_skills,
            "pairs": [pair for pair in after["pairs"] if person_id in (pair["left"], pair["right"])],
            "question": discussion["summary"], "question_model": discussion["model"],
            "rank_model": RANK_MODEL, "reserve_estimate": round(reserve_score, 4),
        })
    matches.sort(key=lambda m: (-(len(m["added_roles"]) + len(m["added_skills"])),
                                -len(m["added_roles"]), -m["reserve_estimate"], m["name"].casefold(), m["id"]))
    return {"matches": matches, "considered": len(projects), "excluded": excluded}
