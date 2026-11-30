# -*- coding: utf-8 -*-
"""시험지 균등 정렬(2026-11-30 교사 지정, docs/intent/시험지-균등-정렬.md).

학교 원안지처럼 단마다 문항을 고르게 놓아, 교사가 한글에서 Enter로 손보지 않고 바로 인쇄하게 한다.

1. 측정: 문항마다 새 단 맨 위에서 시작하는 측정용 시험지를 한글로 그린다(tools/gen.py balanced_body 'measure').
   문항 뒤 @@E 표시 줄의 위치가 곧 문항 높이다. 끝의 @@F 줄로 줄 간격·한 단 줄 수·확인 사항 표 위 줄 수를 잰다.
2. 단 배정: 지금 순서 그대로 앞에서부터 한 단에 들어가는 만큼 채운다. 넘치는 문항은 통째로 다음 단으로.
   지문 세트는 되도록 한 단에 함께, 한 단보다 긴 지문만 새 단에서 시작해 다음 단으로 이어진다.
3. 빈 줄: 2문항 이상인 단은 맨 아래 한 줄만 비우고 남는 줄을 문항 사이에 똑같이(나머지는 위쪽 간격부터) 나눈다.
   문항이 1개인 단과 마지막 단은 문항을 위에 두고 빈 줄로 끝까지 채운다. 마지막 쪽의 빈 오른쪽 단도 표 위까지 채운다.
4. 확인: 빈 줄 대신 @@B 표시 줄을 찍은 시험지를 다시 그려, 모든 빈 줄이 계획한 단에 있는지 본다. 어긋나면 그 단의 줄을 줄여 다시 본다.

높이는 모두 '그 단 맨 위 줄에서 다음 줄이 시작할 자리까지'(pt)로 잰다. 한글은 줄의 글자 높이(11pt)만 단 안에 들어오면
그 줄을 놓으므로, 한 단에 놓을 수 있는 마지막 줄의 자리(limit)는 '(한 단 줄 수 - 1) × 줄 간격'이다.
"""
import math
import re

MARK = re.compile(r'@@([EFBL])(\d+)(?:\.(\d+))?')
SLACK = 0.3            # 마지막 줄 자리 여유(pt): 실측 여유는 약 0.86pt, 넘치면 빈 줄이 다음 단 맨 위로 밀리므로 작게 둔다
ATTEMPTS = 4           # 확인 그리기 횟수(첫 계획 + 고친 계획 세 번)


class LayoutError(RuntimeError):
    pass


def read_marks(pdf_path):
    """PDF에서 @@ 표시 줄을 읽는다: {('E', 3): (단 번호, y), ('B', (2, 0)): ...}. 단 번호 = 쪽×2 + (0 왼쪽 | 1 오른쪽)."""
    import pymupdf
    doc = pymupdf.open(str(pdf_path))
    marks = {}
    try:
        pages = len(doc)
        for page_no, page in enumerate(doc):
            half = page.rect.width / 2
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines', []):
                    text = ''.join(s['text'] for s in line['spans']).strip()
                    m = MARK.fullmatch(text)
                    if not m: continue
                    kind, a, b = m.group(1), int(m.group(2)), m.group(3)
                    key = (kind, (a, int(b)) if b is not None else a)
                    marks[key] = (page_no * 2 + (0 if line['bbox'][0] < half else 1), round(line['bbox'][1], 2))
    finally:
        doc.close()
    return marks, pages


def parse_measure(pdf_path, count):
    """측정용 시험지에서 단의 크기와 문항마다 높이를 읽는다."""
    marks, _ = read_marks(pdf_path)
    fills = sorted((marks[k] for k in marks if k[0] == 'F'), key=lambda x: (x[0], x[1]))
    if ('F', 1) not in marks: raise LayoutError('측정용 시험지에서 줄 표시를 찾지 못했습니다.')
    k0, top = marks[('F', 1)]
    left = [y for k, y in fills if k == k0]
    right = [y for k, y in fills if k == k0 + 1]
    if k0 % 2 or len(left) < 10: raise LayoutError('측정용 시험지의 단 모양이 예상과 다릅니다.')
    pitch = (left[-1] - left[0]) / (len(left) - 1)
    limit = (len(left) - 1) * pitch + SLACK
    missing = [i for i in range(count + 1) if ('E', i) not in marks]
    if missing: raise LayoutError(f'측정용 시험지에서 {len(missing)}개 문항의 끝 표시를 찾지 못했습니다.')
    first_col, first_y = marks[('E', 0)]
    if first_col != 0: raise LayoutError('첫 쪽 머리 아래 자리를 재지 못했습니다.')
    geometry = {'pitch': round(pitch, 3), 'top': top, 'lines': len(left), 'limit': round(limit, 2),
                'limit_first': round(limit - (first_y - top), 2),
                'lines_last_right': len(right),
                'limit_last_right': round((len(right) - 1) * pitch + SLACK, 2) if right else -1.0}
    units = []
    for i in range(1, count + 1):
        start = marks[('E', i - 1)][0] + 1                 # 문항은 새 단 맨 위에서 시작했다
        col, y = marks[('E', i)]
        if col == start: units.append({'height': round(y - top, 2), 'span': 0, 'tail': 0.0})
        else: units.append({'height': round((col - start) * (limit + pitch) + y - top, 2), 'span': col - start, 'tail': round(y - top, 2)})
    return geometry, units


def _limit(geometry, k):
    return geometry['limit_first'] if k == 0 else geometry['limit']


def assign(units, set_ids, geometry, detail=True):
    """단 배정과 빈 줄 수. 반환: columns(단마다 문항), lead(첫 문항 앞 빈 줄), blanks(문항 뒤 빈 줄 수), where(빈 줄마다 놓일 단),
    gaps(단마다 가장 큰 문항 사이 빈 줄 수: 배치 순서 제안이 본다). detail=False면 where를 만들지 않는다(순서 탐색용)."""
    p = geometry['pitch']
    n = len(units)
    cols = []

    def new():
        cols.append({'units': [], 'head': 0.0, 'head_unit': None, 'span': False})
        return cols[-1]

    def items(col):
        return ([col['head_unit']] if col['head_unit'] is not None else []) + col['units']

    def used(col):
        return col['head'] + sum(units[i]['height'] for i in col['units'])

    def fits(col, k, heights, limit=None):
        """문항마다 뒤에 빈 줄 하나씩: 마지막 빈 줄 자리가 limit 안이면 들어간다."""
        offset = used(col) + len(items(col)) * p + sum(heights) + (len(heights) - 1) * p
        return offset <= (_limit(geometry, k) if limit is None else limit)

    def place_long(g):
        nonlocal cur
        u = units[g]
        if items(cur): cur = new()
        tail = u['tail'] + (geometry['limit'] - _limit(geometry, len(cols) - 1))   # 첫 쪽 왼쪽 단은 덜 들어간다
        cur['units'].append(g); cur['span'] = True
        for _ in range(u['span'] - 1): new()['span'] = True
        cur = new()
        if tail > 0.5: cur['head'], cur['head_unit'] = tail, g

    cur = new()
    i = 0
    while i < n:
        j = i + 1
        while j < n and set_ids[i] and set_ids[j] == set_ids[i]: j += 1
        group = list(range(i, j)); i = j
        heights = [units[g]['height'] for g in group]
        if len(group) > 1 and all(units[g]['span'] == 0 for g in group):
            k = len(cols) - 1
            if fits(cur, k, heights): cur['units'] += group; continue
            if items(cur) and fits({'units': [], 'head': 0.0, 'head_unit': None}, k + 1, heights):
                cur = new(); cur['units'] += group; continue
        for g in group:
            if units[g]['span']: place_long(g); continue
            k = len(cols) - 1
            if fits(cur, k, [units[g]['height']]): cur['units'].append(g); continue
            cur = new(); cur['units'].append(g)       # 측정에서 한 단에 들어간 문항이다
    if not items(cur) and len(cols) > 1: cols.pop()

    # 확인 사항 표는 마지막 쪽 오른쪽 단 아래에 있다. 마지막 단이 오른쪽 단이면 표 위에 들어가지 않는 문항(세트는 통째로)을 새 쪽으로 옮긴다.
    last = len(cols) - 1
    if last % 2 and not cols[last]['span']:
        col, moved = cols[last], []
        while col['units'] and not fits({'units': col['units'][:-1], 'head': col['head'], 'head_unit': col['head_unit']},
                                        last, [units[col['units'][-1]]['height']], geometry['limit_last_right']):
            g = col['units'].pop(); moved.insert(0, g)
            while col['units'] and set_ids[g] and set_ids[col['units'][-1]] == set_ids[g]: moved.insert(0, col['units'].pop())
        if moved:
            if not items(col): raise LayoutError('마지막 쪽에 확인 사항 표와 문항을 함께 놓을 자리가 없습니다.')
            new()['units'] = moved
    last = len(cols) - 1

    lead, blanks, where = 0, [0] * n, {}
    gaps = []                                          # 배치 제안이 보는 단마다 가장 큰 문항 사이 빈 줄 수
    for k, col in enumerate(cols):
        if col['span']: continue                       # 긴 지문이 단을 꽉 채운다
        limit = geometry['limit_last_right'] if (k == last and k % 2) else _limit(geometry, k)
        its = items(col)
        lines = int(math.floor((limit - used(col)) / p + 1e-9)) + 1
        if not its:                                    # 첫 쪽 왼쪽 단이 빈 경우뿐
            if detail:
                for j in range(max(lines, 0)): where[(-1, lead + j)] = k
            lead += max(lines, 0); continue
        if lines < len(its):
            if len(its) > 1: raise LayoutError(f'{k + 1}번째 단의 문항이 넘칩니다.')
            lines = 1                                  # 측정에서 단에 꼭 맞게 들어간 문항 하나
        if k < last and len(its) >= 2:
            base, rem = divmod(lines - 1, len(its) - 1)
            counts = [base + (1 if j < rem else 0) for j in range(len(its) - 1)] + [1]
            gaps.append({'column': k, 'lines': base + (1 if rem else 0), 'items': len(its), 'free': lines - len(its)})
        else:
            counts = [1] * (len(its) - 1) + [lines - (len(its) - 1)]
            if k < last: gaps.append({'column': k, 'lines': lines, 'items': 1, 'free': lines - 1})
        for g, c in zip(its, counts):
            if detail:
                for j in range(c): where[(g, blanks[g] + j)] = k
            blanks[g] += c
    if last % 2 == 0:                                  # 마지막 쪽 오른쪽 단은 비어 있다: 확인 사항 표 위까지 빈 줄
        if detail:
            for j in range(geometry['lines_last_right']): where[(n - 1, blanks[-1] + j)] = last + 1
        blanks[-1] += geometry['lines_last_right']
    columns = [{'column': k, 'cards': items(col), 'span': col['span']} for k, col in enumerate(cols)]
    return {'columns': columns, 'lead': lead, 'blanks': blanks, 'where': where, 'gaps': gaps,
            'column_count': len(cols), 'pages': (len(cols) + 1) // 2}


def verify(pdf_path, plan):
    """확인용 시험지(@@B 표시 줄)에서 빈 줄마다 계획한 단에 놓였는지 본다.
    반환: {처음 어긋난 단: 그 단에 있어야 할 빈 줄 중 밖으로 밀린 수}. 뒤 단의 어긋남은 앞 단이 밀어낸 것이라 고친 뒤 다시 본다."""
    marks, pages = read_marks(pdf_path)
    over = {}
    for (g, j), k in plan['where'].items():
        found = marks.get(('L', j) if g < 0 else ('B', (g, j)))
        if found is None or found[0] != k:
            over[k] = over.get(k, 0) + 1
    if over:
        first = min(over)
        return {first: over[first]}
    return {plan['column_count'] - 1: 1} if pages != plan['pages'] else {}


def shrink(plan, over):
    """넘친 단에서 그만큼 빈 줄을 줄인다. 위쪽 간격이 더 넓게 남도록 아래쪽 간격부터, 단 맨 아래 한 줄은 남긴다."""
    by_column = {}
    for (g, j), k in plan['where'].items():
        if g >= 0: by_column.setdefault(k, {}).setdefault(g, []).append(j)
    changed = False
    for k, count in over.items():
        units = by_column.get(k, {})
        order = sorted(units, reverse=True)
        for _ in range(count):
            candidates = [g for g in order[1:] if plan['blanks'][g] > 1] or [g for g in order[:1] if plan['blanks'][g] > 1]
            if not candidates: break
            g = max(candidates, key=lambda x: (len(units[x]), x))
            j = units[g].pop()
            del plan['where'][(g, j)]; plan['blanks'][g] -= 1; changed = True
    # 줄인 문항 뒤의 빈 줄 번호를 0부터 다시 매긴다
    renumbered = {key: k for key, k in plan['where'].items() if key[0] < 0}
    for g in range(len(plan['blanks'])):
        ks = [k for (h, j), k in sorted(plan['where'].items()) if h == g]
        for j, k in enumerate(ks): renumbered[(g, j)] = k
    plan['where'] = renumbered
    return changed


def balance(build, embed, render, set_ids):
    """측정 → 배정 → 확인(필요하면 고쳐서 다시) → 최종 HML. build(layout) → HML, embed(HML) → 그림을 넣은 HML, render(HML, 이름) → PDF."""
    measure_pdf = render(embed(build({'mode': 'measure'})), 'measure')
    geometry, units = parse_measure(measure_pdf, len(set_ids))
    plan = assign(units, set_ids, geometry)
    for attempt in range(ATTEMPTS):
        layout = {'mode': 'final', 'lead': plan['lead'], 'blanks': plan['blanks'], 'mark': True}
        over = verify(render(embed(build(layout)), 'check'), plan)
        if not over: break
        if attempt == ATTEMPTS - 1 or not shrink(plan, over):
            raise LayoutError('한글 배치가 계획과 달라 균등 정렬을 맞추지 못했습니다.')
    final = build({'mode': 'final', 'lead': plan['lead'], 'blanks': plan['blanks'], 'mark': False})
    report = {'geometry': geometry, 'units': units, 'set_ids': list(set_ids), 'columns': plan['columns'],
              'blanks': plan['blanks'], 'lead': plan['lead'], 'pages': plan['pages'], 'checks': attempt + 1}
    return final, report
