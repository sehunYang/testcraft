# -*- coding: utf-8 -*-
"""배치 순서 제안(2026-11-27, 2026-11-30 균등 정렬에 맞춰 다시 씀, docs/intent/시험지-균등-정렬.md).

시험지를 만들 때 한글로 잰 문항 높이(app/paper_layout.py, 출력본의 .배치측정.json)로, 균등 정렬했을 때
문항 사이 빈칸이 가장 작아지는 순서를 찾는다. 시험 데이터는 바꾸지 않고 제안만 한다.

우선순위(교사 지정):
1. 쪽·단 수를 늘리지 않는다.
2. 난이도 순서를 크게 흐트러뜨리지 않는다: 원래 자리에서 앞뒤 3칸 안, 같은 난이도 구간 안,
   지문 세트는 함께(세트 안 순서 그대로), 서답형은 맨 뒤.
3. 문항 사이 빈칸이 가장 큰 단의 빈칸을 최소로 한다. 빈칸은 (남는 공간) ÷ (그 단의 문항 사이 칸 수),
   문항이 1개인 단은 남는 공간 전체다. 줄 수로 센다. 마지막 단은 문항을 위에 모아 두므로 보지 않는다.
4. 같은 정답이 연달아 나오지 않게 한다(3개 이상 연속 금지). 지금보다 늘리는 순서는 고르지 않는다.
순서가 바뀌면 배점은 자리를 따라 앱 자동 배점으로 다시 나누고 교사가 다시 승인한다(화면에서 한다).
"""
import math
import random

from . import paper_layout

NEAR = 3                    # 원래 자리에서 움직일 수 있는 칸 수(문항 번호 기준)
ROUNDS, RESTARTS = 4000, 3  # 담금질 횟수


def blocks_of(cards):
    """움직이는 단위: 지문 세트는 한 묶음, 나머지는 문항 하나."""
    from . import core
    blocks = []
    for c in cards:
        sid = c.get('set_id')
        if sid and blocks and blocks[-1]['set_id'] == sid:
            blocks[-1]['cards'].append(c['id']); blocks[-1]['answers'].append(str(c.get('answer') or '')); continue
        written = bool(core.written_order(cards, c))
        blocks.append({'cards': [c['id']], 'set_id': sid, 'written': written, 'difficulty': c.get('difficulty') or '',
                       'answers': [] if written else [str(c.get('answer') or '')]})
    return blocks


def _runs(answers):
    """같은 정답 번호가 세 번 이상 이어진 묶음 수."""
    count, streak = 0, 1
    for a, b in zip(answers, answers[1:]):
        streak = streak + 1 if a and a == b else 1
        if streak == 3: count += 1
    return count


def _starts(blocks):
    out, n = [], 0
    for b in blocks: out.append(n); n += len(b['cards'])
    return out


def _allowed(order, blocks):
    seen_written = False
    origin = _starts(blocks); at = 0
    for p, i in enumerate(order):
        b = blocks[i]
        if b['written']: seen_written = True
        elif seen_written: return False                       # 서답형은 선택형 뒤
        if abs(at - origin[i]) > NEAR: return False            # 앞뒤 3칸(문항 번호로 센다)
        at += len(b['cards'])
        if b['difficulty'] != blocks[p]['difficulty']: return False   # 같은 난이도 구간 안
    return True


def _layout(order, blocks, unit_of, geometry, detail=False):
    ids = [cid for i in order for cid in blocks[i]['cards']]
    sets = [blocks[i]['set_id'] or None for i in order for _ in blocks[i]['cards']]
    return ids, paper_layout.assign([unit_of[cid] for cid in ids], sets, geometry, detail=detail)


def _cost(order, blocks, unit_of, geometry, base_runs):
    """작을수록 좋다: 단 수 → 같은 정답 3연속을 늘렸는지 → 가장 큰 문항 사이 빈 줄 → 3연속 수 → 빈 줄 고르기 → 움직인 칸 수."""
    try: _, plan = _layout(order, blocks, unit_of, geometry)
    except paper_layout.LayoutError: return (math.inf,)
    runs = _runs([a for i in order for a in blocks[i]['answers']])
    lines = [g['lines'] for g in plan['gaps']]
    return (plan['column_count'], int(runs > base_runs), max(lines or [0]), runs, sum(x * x for x in lines),
            sum(abs(p - i) for p, i in enumerate(order)))


def optimize(blocks, unit_of, geometry, seed=7):
    n = len(blocks)
    original = list(range(n))
    base_runs = _runs([a for b in blocks for a in b['answers']])
    cost_of = lambda order: _cost(order, blocks, unit_of, geometry, base_runs)
    weights = (1e12, 1e10, 1e6, 1e4, 1, 0.5)
    scalar = lambda c: math.inf if c[0] == math.inf else sum(w * x for w, x in zip(weights, c))
    best, best_cost = list(original), cost_of(original)
    if n < 2: return best, best_cost
    for r in range(RESTARTS):
        rng = random.Random(seed + r)
        current, current_cost = list(original), best_cost if r == 0 else cost_of(original)
        for step in range(ROUNDS):
            a, b = rng.randrange(n), rng.randrange(n)
            if a == b or abs(a - b) > 2 * NEAR: continue
            cand = list(current)
            if rng.random() < 0.5: cand[a], cand[b] = cand[b], cand[a]
            else: cand.insert(b, cand.pop(a))
            if not _allowed(cand, blocks): continue
            cost = cost_of(cand)
            temp = max(0.02, 1 - step / ROUNDS) * 3e4
            delta = scalar(cost) - scalar(current_cost)
            if delta <= 0 or rng.random() < math.exp(-delta / temp):
                current, current_cost = cand, cost
                if scalar(cost) < scalar(best_cost): best, best_cost = list(cand), cost
    return best, best_cost


def describe(order, blocks, unit_of, geometry):
    ids, plan = _layout(order, blocks, unit_of, geometry)
    gap_of = {g['column']: g for g in plan['gaps']}
    columns = []
    for col in plan['columns']:
        k, g = col['column'], gap_of.get(col['column'])
        columns.append({'page': k // 2 + 1, 'side': '왼쪽' if k % 2 == 0 else '오른쪽', 'cards': [ids[i] for i in col['cards']],
                        'gap_lines': g['lines'] if g else 0, 'single': bool(g and g['items'] == 1)})
    return {'columns': columns, 'column_count': plan['column_count'], 'pages': plan['pages'], 'order': ids,
            'max_gap': max([c['gap_lines'] for c in columns] or [0])}


def answer_runs(cards):
    """같은 정답 번호가 세 번 이상 이어지는 곳(선택형만)."""
    from . import core
    runs, start = [], 0
    answers = [str(c.get('answer') or '') if not core.written_order(cards, c) else '' for c in cards]
    for i in range(1, len(answers) + 1):
        if i == len(answers) or answers[i] != answers[start]:
            if answers[start] and i - start >= 3: runs.append({'answer': answers[start], 'from': start + 1, 'to': i})
            start = i
    return runs


def plan(cards, measured):
    """출력본의 균등 정렬 측정값(.배치측정.json)으로 새 순서를 제안한다(시험 데이터는 바꾸지 않는다)."""
    if not measured or measured.get('version') != 2: raise ValueError('이 출력본에는 균등 정렬 측정값이 없습니다. 시험지를 다시 만든 뒤 배치 순서를 제안받으세요.')
    report = measured['report']
    if sorted(measured.get('cards') or []) != sorted(c['id'] for c in cards):
        raise ValueError('출력본과 지금 문항 구성이 다릅니다. 시험지를 다시 만든 뒤 배치 순서를 제안받으세요.')
    unit_of = dict(zip(measured['cards'], report['units']))
    geometry = report['geometry']
    blocks = blocks_of(cards)
    original = list(range(len(blocks)))
    order, cost = optimize(blocks, unit_of, geometry)
    before = describe(original, blocks, unit_of, geometry)
    base = _cost(original, blocks, unit_of, geometry, _runs([a for b in blocks for a in b['answers']]))
    # 단 수 → 같은 정답 3연속을 늘리지 않음 → 가장 큰 빈칸 → 3연속 수 중 하나라도 나아질 때만 바꾸자고 한다
    better = cost[:4] < base[:4]
    after = describe(order, blocks, unit_of, geometry) if better else dict(before)
    by_id = {c['id']: c for c in cards}
    return {'before': before, 'after': after, 'changed': better and after['order'] != before['order'],
            'answer_runs': answer_runs([by_id[cid] for cid in after['order']]),
            'runs_before': len(answer_runs(cards))}
