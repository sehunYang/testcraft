"""Browse reviewed science classifications and match them to the local pack."""
import json
from functools import lru_cache
from pathlib import Path

from . import kice_identity

INDEX_PATH = Path(__file__).resolve().parent / 'data' / 'kice-science-typology.json'
ROUND_ORDER = {name: rank for rank, name in enumerate(kice_identity.ROUNDS)}


@lru_cache(maxsize=1)
def read_index(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema_version') != 1:
        raise ValueError('기출 분류 인덱스 형식 오류')
    return data


def load():
    if not INDEX_PATH.is_file():
        return {'courses': {}, 'sources': {}}
    return read_index(INDEX_PATH)


def source_text(pack, key):
    try:
        return (pack / 'text' / f'{key}.txt').read_text(encoding='utf-8')
    except (FileNotFoundError, UnicodeDecodeError):
        return None


def check_source(course, row, text):
    """Use the same check for the preview and when attaching a variant source."""
    data = load()
    key = row['key']
    if (key not in data['courses'].get(course, {}).get('questions', {})
            or not kice_identity.matches_source(row, text, data['sources'][key])):
        raise ValueError('분류에 연결된 기출 원문과 이 PC의 파일이 일치하지 않습니다.')


def browse(pack, course=''):
    data = load()
    courses = data['courses']
    if not course:
        return {'courses': [{'id': code, 'name': info['name']} for code, info in courses.items()]}
    if course not in courses:
        raise ValueError('지원하는 2022 개정 과학 과목을 선택해 주세요.')
    local = {}
    if pack:
        pack_index = json.loads((pack / 'index.json').read_text(encoding='utf-8'))
        local = {row['key']: row for row in pack_index['questions']}
    info = courses[course]
    questions = []
    for key, classification in info['questions'].items():
        year, round_name, subject, no = kice_identity.parse_key(key)
        original = local.get(key)
        status = 'missing'
        if original and (pack / 'q' / f'{key}.webp').is_file():
            status = ('available' if kice_identity.matches_source(
                original, source_text(pack, key), data['sources'][key]) else 'source_mismatch')
        questions.append({'key': key, 'year': year, 'round': round_name,
                          'subject': subject, 'no': no, 'original_status': status,
                          **classification})
    questions.sort(key=lambda row: (-row['year'], ROUND_ORDER[row['round']],
                                   row['subject'], row['no']))
    return {'standards': info['standards'], 'types': info['types'], 'questions': questions}
