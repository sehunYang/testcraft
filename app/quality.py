# -*- coding: utf-8 -*-
"""문항 생성 품질 단계(2026-11-26, 교사 공동 출제와 앱 기본 출력 비교에서 나온 1단계 개선).

설계서(blueprint) → 초안 → 기계 검증(코드) → 비판(critic) → 고치기 순서로 문항을 만든다.
- 설계서: 수치·풀이·정답 식·선지별 근거·학생에게 주지 않을 양·교사에게 물을 점.
- 기계 검증: 정답 식과 정답 선지 값 대조, 미완 표현, 누설, 합답형 균형, 어미 단서, 단서 조항 위치, 선지 순서.
- 설계서 응답에 설계(design)가 없으면(예전 방식의 응답·시험용 가짜 응답) 그 응답을 그대로 초안으로 쓴다.
"""
import json, re

STRING = {'type': 'string'}
BLUEPRINT_SCHEMA = {'type': 'object', 'additionalProperties': False,
    'properties': {
        'design': STRING,                                            # 평가 요소, 상황, 수치, 풀이 경로
        'answer_expr': STRING,                                       # 계산 문항의 정답 SymPy 식, 아니면 ''
        'choice_plan': {'type': 'array', 'items': STRING},          # 선지 다섯 개(또는 〈보기〉 진술)별 정답/오개념 근거
        'withheld': {'type': 'array', 'items': STRING},             # 학생이 구해야 하므로 자료·문두에 주지 않을 양
        'questions_for_teacher': {'type': 'array', 'items': STRING}},
    'required': ['design', 'answer_expr', 'choice_plan', 'withheld', 'questions_for_teacher']}
CRITIC_SCHEMA = {'type': 'object', 'additionalProperties': False,
    'properties': {'issues': {'type': 'array', 'items': STRING}}, 'required': ['issues']}

BLUEPRINT_TEXT = '''[이번 단계: 설계서만 만든다]
문두·선지·해설을 아직 쓰지 말고 설계서 JSON만 반환한다.
- design: 평가 요소, 물리 상황과 모든 수치, 풀이 경로를 단계별로. 계산 문항은 수치를 먼저 정하고 정답을 계산한다. 교사가 값을 맡긴 곳은 정답이 깔끔하게 나오도록 역산해서 정한다.
- answer_expr: 계산 문항이면 정답 값을 SymPy 식으로(예: 3/2, -pi**2/10, (6+pi**2/8)*m*g/k). 비는 a:b 대신 a/b로. 계산 문항이 아니면 빈 문자열.
- choice_plan: 선지(또는 〈보기〉 진술)마다 "정답/오답 · 근거(어떤 오개념·실수)"를 한 줄씩.
- withheld: 학생이 구해야 하므로 자료·문두에 주면 안 되는 양(예: 흡수한 열량).
- questions_for_teacher: 아이디어에 오기·모순·물리적으로 불가능한 조건이 있거나, 해석에 따라 정답·참거짓이 달라지는 점만 묻는다(최대 3개, 없으면 빈 배열). 사소한 표현·수치 선택은 묻지 말고 스스로 정한다.'''

DRAFT_TEXT = '''[이번 단계: 설계서대로 문항을 쓴다]
아래 설계서의 수치·정답·선지 근거를 바꾸지 말고 문항을 완성한다. withheld에 든 양은 자료·문두에 쓰지 않는다.
결과에 answer_expr(설계서와 같은 정답 식)와 choice_values(선지 ①~⑤ 순서대로 각 선지의 값을 SymPy 식으로, 값이 아닌 선지는 빈 문자열)를 함께 넣는다.
설계서:
{blueprint}
{fixes}'''

CRITIC_TEXT = '''[이번 단계: 다른 출제위원으로서 완성 문항을 비판한다]
아래 완성 문항을 교사 출제 규칙과 출제 지침으로 따져, 반드시 고쳐야 할 문제만 issues에 한 줄씩 적는다(없으면 빈 배열).
따질 것: 물리 타당성(모순·불가능 조건), 교사 아이디어 보존(진술·조건을 바꾸거나 지어내지 않았는지), 정답의 유일성, 자료·문두만으로 판정 가능한지, 정답 누설, 조건의 과부족과 이의 가능성(셈 기준, 경계 포함 여부), 시험 범위, 그림 계획과 문항의 일치, 평가원 문장 꼴, 수치가 손 계산에 알맞은지(선지가 작은 정수비·간단한 분수인지).
적지 말 것: 취향 차이나 사소한 표현, 고등학교 교과에서 당연히 전제하는 조건(녹는점 0 ℃, 압력이 녹는점에 주는 영향 등)을 단서에 더하라는 요구, 발문에 "다음 표/그림을 이용하여"를 덧붙이라는 요구.
고칠 점마다 어떻게 고칠지 한 줄로 함께 적는다.
완성 문항:
{draft}'''

UNFINISHED = ('수정해야', '수정이 필요', '선지에 없', '선택지에 없', '선지에 해당하는 답이 없', '정답이 없', '교사 검토가 필요', '교사의 수정이 필요', '교사가 수정', '확정하기 어렵')

def _choices(text):
    return [m.group(2).strip() for m in re.finditer(r'([①②③④⑤])\s*([^①②③④⑤]*)', str(text or ''))]

def _same(a, b):
    from . import core
    import sympy as sp
    return sp.simplify(core.safe_expr(a) - core.safe_expr(b)) == 0

def issues(fields, blueprint=None):
    """완성 문항(카드 필드와 생성 결과를 합친 dict)의 기계 검증. 문제마다 한 줄 설명."""
    from . import core
    out = []
    objective = fields.get('type') not in core.SUBJECTIVE_TYPES
    question, choices, expl = str(fields.get('question') or ''), str(fields.get('choices') or ''), str(fields.get('explanation') or '')
    if not question.strip() or not expl.strip() or (objective and len(_choices(choices)) != 5):
        out.append('발문·선지 5개·해설 가운데 빠진 것이 있다.')
        return out
    note = str(fields.get('review_note') or '')
    for word in UNFINISHED:
        if word in expl or word in note:
            out.append(f'해설이나 검토 메모에 미완 표현("{word}")이 있다. 정답이 선지에 정확히 하나 있도록 수치·선지를 고쳐 완성한다.'); break
    answer = fields.get('answer')
    expr = str(fields.get('answer_expr') or (blueprint or {}).get('answer_expr') or '').strip()
    values = fields.get('choice_values') or []
    if objective and expr and isinstance(values, list) and len(values) == 5 and isinstance(answer, int) and 1 <= answer <= 5:
        try:
            hits = [i + 1 for i, v in enumerate(values) if str(v).strip() and _same(expr, v)]
            if hits != [answer]:
                out.append(f'정답 식 {expr}의 값과 같은 선지가 {hits or "없음"}이다. 정답 번호({answer})의 선지만 정답 값이어야 한다.')
        except Exception as e:
            out.append(f'정답 식이나 선지 값을 검산하지 못했다({str(e)[:60]}). SymPy로 읽히는 식으로 쓴다.')
    if fields.get('calculation'):
        bad = [r['label'] for r in core.verify_checks(fields.get('checks') or []) if not r['ok']]
        if bad: out.append('검산이 맞지 않는다: ' + ', '.join(bad[:4]))
    withheld = [w.strip() for w in (blueprint or {}).get('withheld') or [] if len(str(w).strip()) >= 3]
    shown = ' '.join([str(fields.get('stem') or '')] + [str(m.get('content') or '') for m in fields.get('materials') or [] if isinstance(m, dict)])
    shown_flat = re.sub(r'\s+', '', shown)
    for w in withheld:
        if re.sub(r'\s+', '', w) in shown_flat:
            out.append(f'학생이 구해야 할 "{w}"이(가) 자료나 문두에 나와 있다(정답 누설).')
    if '(단,' in str(fields.get('stem') or '') or '(단 ' in str(fields.get('stem') or ''):
        out.append('단서 조항이 문두에 있다. 단서 조항은 발문 뒤에 쓴다.')
    statements = str(fields.get('statements') or '')
    if objective and re.search(r'^ㄱ\.', statements, re.M) and re.search(r'^ㄷ\.', statements, re.M) and not re.search(r'^ㄹ\.', statements, re.M):
        body = _choices(choices)
        if all(re.fullmatch(r'[ㄱㄴㄷ,\s]+', b) for b in body):
            counts = {k: sum(k in b for b in body) for k in 'ㄱㄴㄷ'}
            if set(counts.values()) != {3}:
                out.append(f'합답형 선지에서 ㄱ, ㄴ, ㄷ가 세 번씩 나오지 않는다({counts}). 예: ① ㄱ ② ㄷ ③ ㄱ, ㄴ ④ ㄴ, ㄷ ⑤ ㄱ, ㄴ, ㄷ')
    if objective and isinstance(answer, int) and 1 <= answer <= 5:
        body = [b.rstrip(' .') for b in _choices(choices)]
        ends = [b.split()[-1] if b.split() and '$' not in b else '' for b in body]
        others = {ends[i] for i in range(len(ends)) if i != answer - 1}
        if len(ends) == 5 and all(ends) and len(others) == 1 and ends[answer - 1] not in others:
            out.append('정답 선지만 어미가 달라 단서가 된다. 선지 어미를 고루 섞는다.')
    ratios = [re.fullmatch(r'\$?\s*(\d+)\s*:\s*(\d+)\s*\$?', b.strip()) for b in _choices(choices)]
    if objective and len(ratios) == 5 and all(ratios) and max(int(x) for m in ratios for x in m.groups()) > 12:
        out.append('비 선지에 큰 수가 있다(' + ', '.join(m.group(0).strip('$ ') for m in ratios) + '). 정답과 오답 모두 작은 정수비로 만든다(예: 1:2, 2:3, 1:1, 3:2, 2:1). 오개념 계산값이 지저분하면 정답 주변의 단순한 비를 오답으로 쓴다.')
    if objective and core.choices_out_of_order(choices):
        out.append('선지가 짧은 것부터 배열되어 있지 않다.')
    return out

class NeedsTeacher(ValueError):
    pass

def generate(run, card, feedback='', report=lambda text: None, attempts=2):
    """run(extra_text, schema, tag) → CLI 결과 dict. card는 교사 문항카드(유형 등 검증에 쓰는 필드).
    완성 문항 결과 dict를 돌려준다. 교사에게 물을 점이 있고 수정 요청(feedback)이 비어 있으면 NeedsTeacher로 멈춘다."""
    from . import cli
    result_fields = lambda r: {'type': card.get('type'), 'calculation': card.get('calculation'), **(r or {})}
    checked = cli.object_schema({**cli.QUESTION_SCHEMA['properties'], 'answer_expr': STRING, 'choice_values': {'type': 'array', 'items': STRING}})
    report('설계서 작성 중')
    bp = run(BLUEPRINT_TEXT, BLUEPRINT_SCHEMA, 'blueprint')
    if not isinstance(bp, dict) or 'design' not in bp:          # 예전 방식의 응답: 그대로 초안으로 쓴다
        return bp
    asks = [str(q).strip() for q in bp.get('questions_for_teacher') or [] if str(q).strip()]
    if asks and not str(feedback).strip():
        raise NeedsTeacher('출제 전에 교사 확인이 필요합니다. 답을 "수정 요청"에 적고 다시 생성해 주세요: ' + ' / '.join(f'{i}) {q}' for i, q in enumerate(asks, 1)))
    blueprint = json.dumps({k: bp.get(k) for k in BLUEPRINT_SCHEMA['properties'] if k != 'questions_for_teacher'}, ensure_ascii=False)
    fixes, result, problems = '', None, []
    for n in range(attempts + 1):
        report('문항 작성 중' if n == 0 else f'기계 검증에서 나온 문제 고치는 중({n}/{attempts})')
        result = run(DRAFT_TEXT.format(blueprint=blueprint, fixes=fixes), checked, f'draft{n}')
        problems = issues(result_fields(result), bp)
        if not problems: break
        fixes = '고칠 점(기계 검증):\n' + '\n'.join('- ' + p for p in problems)
    report('다른 출제위원 시각으로 검토 중')
    critic = run(CRITIC_TEXT.format(draft=json.dumps(_brief(result), ensure_ascii=False)), CRITIC_SCHEMA, 'critic')
    found = [str(x).strip() for x in (critic or {}).get('issues') or [] if str(x).strip()]
    if found:
        report('검토 의견 반영 중')
        revised = run(DRAFT_TEXT.format(blueprint=blueprint, fixes='고칠 점(검토 의견):\n' + '\n'.join('- ' + f for f in found)), checked, 'revise')
        left = issues(result_fields(revised), bp)
        if len(left) <= len(problems): result, problems, found = revised, left, []
    leftover = problems + [f'(검토 의견) {f}' for f in found]
    if leftover:
        result['review_note'] = (str(result.get('review_note') or '') + '\n자동 검토에서 남은 점: ' + ' / '.join(leftover)).strip()
    return result

def _brief(result):
    keys = ('stem', 'materials', 'question', 'statements', 'choices', 'answer', 'explanation', 'image_locked', 'image_creative', 'checks')
    return {k: result.get(k) for k in keys if k in (result or {})}
