"""Share curriculum labels separately from teachers' downloaded exam images.

Unreviewed candidates never become confirmed achievement-standard labels.
Question keys survive renderer changes; fingerprints catch a different source
being attached to an existing key. No exam text or images belong in this file.
"""
import json
import re
import copy
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import kice_identity, runtime, catalog

INDEX_PATH = Path(__file__).resolve().parent / 'data' / 'kice-curriculum-2022.json'
GENERAL_PHYSICS_EXPANSION_NAME = 'kice-curriculum-2022-general-physics-expansion.json'
CAREER_PHYSICS_EXPANSION_NAME = 'kice-curriculum-2022-career-physics-expansion.json'
GENERAL_CHEMISTRY_EXPANSION_NAME = 'kice-curriculum-2022-general-chemistry-expansion.json'
MATTER_ENERGY_EXPANSION_NAME = 'kice-curriculum-2022-matter-energy-expansion.json'
REACTION_WORLD_EXPANSION_NAME = 'kice-curriculum-2022-reaction-world-expansion.json'
LIFE_SCIENCE_EXPANSION_NAME = 'kice-curriculum-2022-general-life-science-expansion.json'
CELL_METABOLISM_EXPANSION_NAME = 'kice-curriculum-2022-cell-metabolism-expansion.json'
GENETICS_EXPANSION_NAME = 'kice-curriculum-2022-genetics-expansion.json'
GENERAL_EARTH_SCIENCE_EXPANSION_NAME = 'kice-curriculum-2022-general-earth-science-expansion.json'
EARTH_SYSTEM_SCIENCE_EXPANSION_NAME = 'kice-curriculum-2022-earth-system-science-expansion.json'
PLANETARY_ASTRONOMY_EXPANSION_NAME = 'kice-curriculum-2022-planetary-astronomy-expansion.json'
INTEGRATED_SCIENCE_NAME = 'kice-curriculum-2022-integrated-science.json'
RETYPE_PREFIX = 'kice-curriculum-2022-retype-'
INTEGRATED_SUBJECTS = frozenset(('10통과1', '10통과2'))
ROOT = Path(__file__).resolve().parents[1]
REVIEW_LOCK = threading.RLock()
STATUSES = ('unreviewed', 'reviewed', 'out_of_scope')
FITS = ('direct', 'adaptation')
HASH = re.compile(r'[a-f0-9]{64}')


def validate(data):
    if not isinstance(data, dict) or data.get('schema_version') != 1 or data.get('curriculum') != '2022':
        raise ValueError('2022 개정 성취기준 인덱스 형식 오류')
    standards, questions = data.get('standards'), data.get('questions')
    if not isinstance(standards, dict) or not isinstance(questions, dict):
        raise ValueError('성취기준 또는 문항 목록 오류')
    scope = data.get('scope_subjects', [])
    for code, standard in standards.items():
        if not isinstance(standard, dict) or not standard.get('name') or standard.get('subject') not in scope:
            raise ValueError(f'{code}: 성취기준 과목·원문 오류')
    for key, row in questions.items():
        kice_identity.parse_key(key)
        if not isinstance(row, dict) or not HASH.fullmatch(row.get('source_text_sha256', '')):
            raise ValueError(f'{key}: 원문 지문 해시 오류')
        if row.get('source_pdf_sha256') and not HASH.fullmatch(row['source_pdf_sha256']):
            raise ValueError(f'{key}: 원본 PDF 해시 오류')
        if row.get('source_text_available') is False and not row.get('source_pdf_sha256'):
            raise ValueError(f'{key}: 이미지 전용 문항에 원본 PDF 해시가 필요합니다.')
        status, links = row.get('status'), row.get('links')
        if status not in STATUSES or not isinstance(links, list):
            raise ValueError(f'{key}: 검토 상태·연결 목록 오류')
        if row.get('reviewed_by','teacher') not in ('ai','teacher'):
            raise ValueError(f'{key}: 검토자 구분 오류')
        if row.get('review_queue','none') not in ('none','teacher','agent'):
            raise ValueError(f'{key}: 확인 대상 구분 오류')
        codes = set()
        for link in links:
            if not isinstance(link, dict) or link.get('code') not in standards:
                raise ValueError(f'{key}: 등록되지 않은 성취기준')
            if link['code'] in codes or link.get('role') not in ('primary', 'secondary') or link.get('fit') not in FITS:
                raise ValueError(f'{key}: 중복 연결·주/보조·활용 범위 오류')
            if not isinstance(link.get('reason'), str) or not link['reason'].strip():
                raise ValueError(f'{key}: 연결 근거가 필요합니다.')
            codes.add(link['code'])
        if status == 'reviewed' and not any(l['role'] == 'primary' for l in links):
            raise ValueError(f'{key}: 확정하려면 주 성취기준이 필요합니다.')
        if status == 'out_of_scope' and (links or not str(row.get('note', '')).strip()):
            raise ValueError(f'{key}: 범위 밖 문항은 연결 없이 제외 근거를 적어 주세요.')
    return data


def review_path():
    return runtime.user_root(ROOT) / 'kice-curriculum-review-2022.json'


def apply_subject_override(data, supplement, subjects, label, note, keep_teacher=False):
    """Replace every link of `subjects` with the supplement's reviewed links.

    The supplement is the complete decision for those subjects: a question it
    omits loses its links to them, and becomes out of scope if nothing is left.
    With keep_teacher, a bundled teacher decision is left exactly as it is.
    """
    validate({**data, 'questions': supplement['questions']})
    codes = {code for code, standard in data['standards'].items()
             if standard['subject'] in subjects}
    questions = data['questions']
    reviewed = supplement['questions']
    for key, record in reviewed.items():
        if record['status'] != 'reviewed' or any(link['code'] not in codes for link in record['links']):
            raise ValueError(f'{key}: {label} 성취기준 인덱스 오류')
        previous = questions.get(key)
        if previous:
            pdf_hashes = {previous.get('source_pdf_sha256'), record.get('source_pdf_sha256')} - {None}
            if previous['source_text_sha256'] != record['source_text_sha256'] or len(pdf_hashes) > 1:
                raise ValueError(f'{key}: {label} 인덱스 원문 불일치')
    for key, previous in questions.items():
        if keep_teacher and previous.get('reviewed_by', 'teacher') == 'teacher':
            continue
        links = [link for link in previous['links'] if link['code'] not in codes]
        if len(links) == len(previous['links']) and key not in reviewed:
            continue
        if key in reviewed:
            record = reviewed[key]
            kept_note = previous.get('note') if previous['status'] == 'reviewed' else None
            questions[key] = {**previous, **record, 'links': links + record['links'],
                              'note': '\n'.join(filter(None, (kept_note, record.get('note')))),
                              'visual_reviewed': previous.get('visual_reviewed', False)
                              or record.get('visual_reviewed', False)}
        elif links:
            if previous['status'] == 'reviewed' and not any(link['role'] == 'primary' for link in links):
                links[0] = {**links[0], 'role': 'primary'}
            questions[key] = {**previous, 'links': links}
        else:
            questions[key] = {**previous, 'status': 'out_of_scope', 'links': [], 'note': note}
    questions.update((key, record) for key, record in reviewed.items() if key not in questions)


def apply_integrated_science(data, index_path):
    path = index_path.with_name(INTEGRATED_SCIENCE_NAME)
    if not path.is_file():
        return
    supplement = json.loads(path.read_text(encoding='utf-8'))
    apply_subject_override(data, supplement, INTEGRATED_SUBJECTS, '통합과학',
                           '2022 개정 통합과학 직접 활용 범위를 재검토했다.')


def retype_paths(index_path=INDEX_PATH):
    """Subject retype supplements, applied in name order after every expansion."""
    return sorted(Path(index_path).parent.glob(RETYPE_PREFIX + '*.json'))


def apply_retypes(data, index_path=INDEX_PATH):
    for path in retype_paths(index_path):
        supplement = json.loads(path.read_text(encoding='utf-8'))
        subjects = frozenset(supplement.get('subjects') or ())
        if not subjects or not subjects <= set(data.get('scope_subjects', ())):
            raise ValueError(f'{path.name}: 재유형화 대상 과목 오류')
        apply_subject_override(data, supplement, subjects, supplement.get('label', path.stem),
                               supplement.get('out_of_scope_note') or '과목 재유형화에서 직접 활용 범위를 재검토했다.',
                               keep_teacher=True)


def apply_teacher_record(record, baseline):
    exception = baseline.get('independent_of_teacher_exception')
    if exception and record.get('exception_group') == exception and record['status'] == 'out_of_scope':
        links = [link for link in baseline['links'] if link['code'].startswith('[10통과')]
        if links:
            return {**record, 'status': 'reviewed', 'links': links, 'usage': None,
                    'reviewed_by': baseline['reviewed_by'],
                    'visual_reviewed': record.get('visual_reviewed', False) or baseline.get('visual_reviewed', False),
                    'note': '\n'.join(filter(None, (record.get('note'), baseline.get('note'))))}
    return record


def load(path=None):
    explicit = path is not None
    path = Path(path) if explicit else INDEX_PATH
    if not path.is_file(): return None
    data = json.loads(path.read_text(encoding='utf-8'))
    if not explicit:
        supplemental = {}
        for name in (GENERAL_PHYSICS_EXPANSION_NAME, CAREER_PHYSICS_EXPANSION_NAME,
                     GENERAL_CHEMISTRY_EXPANSION_NAME, MATTER_ENERGY_EXPANSION_NAME,
                     REACTION_WORLD_EXPANSION_NAME, LIFE_SCIENCE_EXPANSION_NAME, CELL_METABOLISM_EXPANSION_NAME,
                     GENETICS_EXPANSION_NAME, GENERAL_EARTH_SCIENCE_EXPANSION_NAME,
                     EARTH_SYSTEM_SCIENCE_EXPANSION_NAME, PLANETARY_ASTRONOMY_EXPANSION_NAME):
            expansion = path.with_name(name)
            if not expansion.is_file():
                continue
            extra = json.loads(expansion.read_text(encoding='utf-8'))
            validate({**data, **extra})
            for key, record in extra['questions'].items():
                previous = supplemental.get(key)
                if previous is None:
                    supplemental[key] = record
                    continue
                if any(previous.get(field) != record.get(field) for field in
                       ('source_text_sha256', 'source_pdf_sha256', 'source_text_available')):
                    raise ValueError(f'{key}: 추가 성취기준 인덱스 원문 불일치')
                existing_codes = {link['code'] for link in previous['links']}
                previous['links'].extend(link for link in record['links'] if link['code'] not in existing_codes)
                previous['visual_reviewed'] |= record['visual_reviewed']
        # The main bundle and saved teacher decisions keep precedence.
        data['questions'] = {**supplemental, **data['questions']}
        apply_integrated_science(data, path)
        apply_retypes(data, path)
    if not explicit and review_path().is_file():
        overlay = json.loads(review_path().read_text(encoding='utf-8'))
        if overlay.get('schema_version') != 1 or not isinstance(overlay.get('questions'), dict):
            raise ValueError('저장된 성취기준 검토 목록 형식 오류')
        for key, record in overlay['questions'].items():
            # A newer bundle must not silently replace a teacher's reviewed
            # decision, nor transplant it onto a changed reference source.
            baseline = data['questions'].get(key)
            if baseline and record.get('source_text_sha256') == baseline['source_text_sha256']:
                data['questions'][key] = apply_teacher_record(record, baseline)
    return validate(data)


def annotation(row, text, index):
    """Return reviewed labels only after verifying this local source's identity."""
    record = index['questions'].get(row['key']) if index else None
    if record is None:
        return {'status': 'unindexed', 'links': []}
    # Read the saved source text rather than trusting an index row copied from
    # another pack. Images may be recropped without invalidating a mapping.
    if not kice_identity.matches_source(row, text, record):
        return {'status': 'source_mismatch', 'links': []}
    source_sha = row.get('source_pdf_sha256')
    status = record['status']
    result = {'status': status, 'links': record['links'] if status == 'reviewed' else [],
              'verification': 'pdf_and_text' if source_sha and record.get('source_pdf_sha256') else 'text',
              'note': record.get('note', ''), 'reviewed_by':record.get('reviewed_by','teacher'),
              'review_queue':record.get('review_queue','teacher' if status=='unreviewed' else 'none')}
    if status == 'unreviewed':
        result['candidates'] = record['links']
    return result


def snapshot(pack):
    index = load()
    if not index:
        raise ValueError('공유 성취기준 인덱스가 없습니다.')
    standards = index['standards']
    questions = []
    if pack and (pack / 'index.json').is_file():
        for row in json.loads((pack / 'index.json').read_text(encoding='utf-8'))['questions']:
            path = pack / 'text' / f"{row['key']}.txt"
            text = path.read_text(encoding='utf-8') if path.is_file() else None
            a = annotation(row, text, index)
            record = index['questions'].get(row['key'])
            questions.append({'key':row['key'], 'year':row['year'], 'round':row['round'],
                              'subject':row['subject'], 'no':row['no'], 'label':row['label'],
                              'status':a['status'], 'verification':a.get('verification'),
                              'links':record['links'] if record and a['status']!='source_mismatch' else [],
                              'note':record.get('note','') if record else '',
                              'reviewed_at':record.get('reviewed_at') if record else None,
                              'reviewed_by':record.get('reviewed_by','teacher') if record else None,
                              'review_queue':'agent' if a['status']=='source_mismatch' else record.get('review_queue','teacher' if a['status']=='unreviewed' else 'none') if record else 'agent',
                              'exception_group':(record.get('exception_group') or ('individual' if a['status']=='unreviewed' else None)) if record else None,
                              'visual_reviewed':record.get('visual_reviewed',False) if record else False,
                              'usage':record.get('usage') if record else None})
    groups=[]
    for gid,definition in index.get('review_groups',{}).items():
        pending=[r for r in questions if r.get('exception_group')==gid and r.get('review_queue')=='teacher' and r['status']=='unreviewed']
        if not pending:continue
        # Present a small, diverse set instead of every duplicate instance.
        representatives=[];seen=set()
        for row in pending:
            field=row['subject'].rstrip('ⅠⅡ')
            if field not in seen:representatives.append(row['key']);seen.add(field)
        for row in pending:
            if len(representatives)>=4:break
            if row['key'] not in representatives:representatives.append(row['key'])
        groups.append({'id':gid,**definition,'count':len(pending),'representatives':representatives[:4]})
    summary={'total':len(questions),
             'ai_included':sum(r['status']=='reviewed' and r['reviewed_by']=='ai' for r in questions),
             'ai_excluded':sum(r['status']=='out_of_scope' and r['reviewed_by']=='ai' for r in questions),
             'teacher_done':sum(r['status'] in ('reviewed','out_of_scope') and r['reviewed_by']!='ai' for r in questions),
             'teacher_pending':sum(r['review_queue']=='teacher' and r['status']=='unreviewed' for r in questions),
             'agent_pending':sum(r['review_queue']=='agent' for r in questions)}
    return {'curriculum':'2022', 'standards':standards, 'questions':questions,
            'subjects':[{'id':sid, 'name':catalog.subject_name(sid)} for sid in index['scope_subjects']],
            'draft_method':index.get('draft_method',{}), 'review_policy':index.get('review_policy',{}),
            'groups':groups,'summary':summary,'available':bool(questions)}


def save_review(pack, payload):
    key = payload.get('key'); kice_identity.parse_key(key)
    with REVIEW_LOCK:
        data = load()
        if not data or key not in data['questions']:
            raise ValueError('공유 인덱스에 없는 문항입니다.')
        rows = json.loads((pack / 'index.json').read_text(encoding='utf-8'))['questions'] if pack else []
        row = next((r for r in rows if r['key']==key),None)
        if not row: raise ValueError('이 PC에 받은 문항이 없습니다.')
        text_path = pack / 'text' / f'{key}.txt'
        text = text_path.read_text(encoding='utf-8') if text_path.is_file() else None
        if annotation(row,text,data)['status']=='source_mismatch':
            raise ValueError('원문이 공유 인덱스와 다릅니다. 이 문항은 확정할 수 없습니다.')
        record = copy.deepcopy(data['questions'][key])
        links = payload.get('links')
        if not isinstance(links,list) or len(links)>len(data['standards']):raise ValueError('성취기준 연결 목록 오류')
        record['links'] = [{k:link.get(k) for k in ('code','role','fit','reason')}
                           for link in links if isinstance(link,dict)]
        if len(record['links'])!=len(links): raise ValueError('성취기준 연결 형식 오류')
        if any(not isinstance(l['reason'],str) or len(l['reason'])>3000 for l in record['links']):
            raise ValueError('연결 근거는 3,000자 이하여야 합니다.')
        note = payload.get('note','')
        if not isinstance(note,str) or len(note)>5000:raise ValueError('검토 메모는 5,000자 이하여야 합니다.')
        record.update(status=payload.get('status'),note=note,reviewed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      reviewed_by='teacher',review_queue='teacher' if payload.get('status')=='unreviewed' else 'none')
        if payload.get('status')=='unreviewed':record.setdefault('exception_group','individual')
        data['questions'][key] = record
        validate(data)
        path = review_path()
        overlay = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'schema_version':1,'questions':{}}
        overlay['questions'][key] = record
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp = path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(overlay,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        tmp.replace(path)
        return {'key':key,'status':record['status'],'links':record['links'],'note':record['note'],'reviewed_at':record['reviewed_at'],
                'reviewed_by':'teacher','review_queue':record['review_queue']}


def save_group_review(pack,payload):
    """Apply one explicit teacher decision to the pending cases in one issue."""
    group_id=payload.get('group'); decision=payload.get('decision')
    if decision not in ('include','exclude'):raise ValueError('묶음 판단은 포함 또는 제외여야 합니다.')
    with REVIEW_LOCK:
        data=load();definition=data.get('review_groups',{}).get(group_id) if data else None
        if not definition or not definition.get('include_label'):raise ValueError('일괄 판단할 수 없는 쟁점입니다.')
        if not pack:raise ValueError('이 PC에 기출 묶음이 없습니다.')
        rows={r['key']:r for r in json.loads((pack/'index.json').read_text(encoding='utf-8'))['questions']}
        path=review_path()
        overlay=json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'schema_version':1,'questions':{}}
        now=datetime.now(timezone.utc).isoformat(timespec='seconds')
        result={'changed':0,'source_mismatch':0,'unavailable':0}
        for key,record in data['questions'].items():
            if record.get('exception_group')!=group_id or record.get('review_queue')!='teacher' or record['status']!='unreviewed':continue
            row=rows.get(key);text_path=pack/'text'/f'{key}.txt'
            if not row or not text_path.is_file():result['unavailable']+=1;continue
            if annotation(row,text_path.read_text(encoding='utf-8'),data)['status']=='source_mismatch':result['source_mismatch']+=1;continue
            updated=copy.deepcopy(record)
            if decision=='include':
                if not updated['links'] or not any(l['role']=='primary' for l in updated['links']):raise ValueError(f'{key}: 개별 성취기준 연결이 먼저 필요합니다.')
                updated['status']='reviewed'
                updated['usage']='learning_support' if group_id=='prerequisite' else 'adaptation_source' if group_id=='quantitative_scope' else 'learning_bridge'
                for l in updated['links']:l['fit']='adaptation'
                policy_reason=definition['include_reason']
            else:
                updated.update(status='out_of_scope',links=[],usage='excluded');policy_reason=definition['exclude_reason']
            updated.update(reviewed_by='teacher',review_queue='none',reviewed_at=now,policy_decision=decision)
            updated['note']=record.get('note','')+'\n교사 묶음 판단: '+policy_reason
            overlay['questions'][key]=updated;data['questions'][key]=updated;result['changed']+=1
        validate(data)
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_suffix('.json.tmp');tmp.write_text(json.dumps(overlay,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(path)
        return result


def import_reviews(shared):
    """Merge confirmed shared decisions, preserving a teacher's own confirmations."""
    validate(shared)
    with REVIEW_LOCK:
        baseline = load(INDEX_PATH)
        current = load()
        if not baseline: raise ValueError('기준 성취기준 인덱스가 없습니다.')
        # A shared label cannot redefine the official standard behind a code.
        for code, standard in shared['standards'].items():
            reference = baseline['standards'].get(code)
            if not reference or any(standard.get(k)!=reference.get(k) for k in ('subject','name','note')):
                raise ValueError(f'{code}: 현재 성취기준 원문과 다릅니다.')
        path = review_path()
        overlay = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'schema_version':1,'questions':{}}
        result = {'imported':0,'kept':0,'unreviewed_skipped':0,'source_mismatch':0,'unknown':0}
        for key, record in shared['questions'].items():
            if record['status']=='unreviewed':result['unreviewed_skipped']+=1;continue
            reference = baseline['questions'].get(key)
            if not reference:result['unknown']+=1;continue
            if (record['source_text_sha256']!=reference['source_text_sha256']
                    or (record.get('source_pdf_sha256') and reference.get('source_pdf_sha256')
                        and record['source_pdf_sha256']!=reference['source_pdf_sha256'])):
                result['source_mismatch']+=1;continue
            if (current['questions'][key]['status'] in ('reviewed','out_of_scope')
                    and current['questions'][key].get('reviewed_by','teacher')!='ai'):
                result['kept']+=1;continue
            overlay['questions'][key] = copy.deepcopy(record)
            result['imported']+=1
        validate({**baseline,'questions':{**baseline['questions'],**overlay['questions']}})
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(overlay,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(path)
        return result
