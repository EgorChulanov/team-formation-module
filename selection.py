"""Build alternative teams from confirmed availability, roles and stage skills."""

from itertools import combinations
from math import comb

from engine import _known_ids, _profile, _skills, ROLE_IDS


def suggest(required_roles, required_skills, members, size):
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

    skill_bits = {skill.casefold(): 1 << i for i, skill in enumerate(skills)}
    role_bits = {role: 1 << i for i, role in enumerate(roles)}
    masks = [(sum(role_bits.get(r, 0) for r in person["roles"]),
              sum(skill_bits.get(s.casefold(), 0) for s in person["skills"])) for person in pool]

    def extend(state, i):
        indexes, covered_roles, covered_skills = state
        return indexes + (i,), covered_roles | masks[i][0], covered_skills | masks[i][1]

    def score(state):
        role_count = state[1].bit_count()
        skill_count = state[2].bit_count()
        return role_count + skill_count, role_count

    def exact_states():
        for choice in combinations(range(len(pool)), size):
            covered_roles = covered_skills = 0
            for i in choice:
                covered_roles |= masks[i][0]
                covered_skills |= masks[i][1]
            yield choice, covered_roles, covered_skills

    exhaustive = comb(len(pool), size) <= 40000
    if exhaustive:
        states = list(exact_states())
    else:
        # Each tuple is sorted. Keep the strongest partial teams at each size.
        states = [((), 0, 0)]
        for length in range(size):
            limit = len(pool) - (size - length) + 1
            next_states = (extend(state, i) for state in states
                           for i in range(state[0][-1] + 1 if state[0] else 0, limit))
            states = sorted(next_states, key=score, reverse=True)[:96]

    first = max(states, key=score)
    selected = [first]
    if len(states) > 1:
        first_indexes = set(first[0])
        selected.append(max((state for state in states if state != first),
                            key=lambda state: (score(state), len(set(state[0]) - first_indexes))))
    variants = [{"members": [pool[i]["id"] for i in indexes],
                 "covered_roles": role_mask.bit_count(), "total_roles": len(roles),
                 "covered_skills": skill_mask.bit_count(), "total_skills": len(skills)}
                for indexes, role_mask, skill_mask in selected]
    method = "Проверены все сочетания." if exhaustive else (
        "Выполнен приближённый поиск с сохранением до 96 вариантов на каждом шаге.")
    return {"variants": variants, "method": "exact" if exhaustive else "beam",
            "note": method + " Учитываются доступность, покрытие ролей и навыков. "
                    "При одинаковом покрытии предпочтение отдаётся числу закрытых ролей. "
                    "Социотипы показываются в попарном разборе."}
