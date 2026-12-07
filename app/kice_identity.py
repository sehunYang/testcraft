"""Stable exam identities; rendering changes never rename a question."""
import hashlib
import re
import unicodedata

SCIENCE = ('물리학Ⅰ', '물리학Ⅱ', '화학Ⅰ', '화학Ⅱ', '생명과학Ⅰ', '생명과학Ⅱ', '지구과학Ⅰ', '지구과학Ⅱ')
ROUNDS = ('수능', '9월', '6월')
# Increment when splitting, clipping or rasterization settings change. This is
# provenance, not part of the semantic question ID or the curriculum mapping.
CROP_VERSION = 'kice-column-v1'


def question_key(year, round_name, subject, no):
    if isinstance(year, bool) or not isinstance(year, int) or not 1994 <= year <= 2100:
        raise ValueError('학년도 오류')
    if round_name not in ROUNDS or subject not in SCIENCE:
        raise ValueError('시험 또는 과목 오류')
    if isinstance(no, bool) or not isinstance(no, int) or not 1 <= no <= 20:
        raise ValueError('문항 번호는 1~20이어야 합니다.')
    return f'{year}-{round_name}-{subject}-{no:02d}'


def parse_key(key):
    if not isinstance(key, str):
        raise ValueError('기출 문항 ID 오류')
    parts = key.split('-')
    if len(parts) != 4 or not parts[0].isdigit() or not parts[3].isdigit():
        raise ValueError('기출 문항 ID 오류')
    year, round_name, subject, no = int(parts[0]), parts[1], parts[2], int(parts[3])
    if question_key(year, round_name, subject, no) != key:
        raise ValueError('기출 문항 ID는 학년도-시행-과목-두자리번호 형식입니다.')
    return year, round_name, subject, no


def text_digest(text):
    normalized = re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text)).strip()
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def matches_source(row, text, record):
    if text is None or text_digest(text) != record['source_text_sha256']:
        return False
    source_pdf = row.get('source_pdf_sha256')
    expected_pdf = record.get('source_pdf_sha256')
    if record.get('source_text_available') is False:
        return bool(source_pdf and expected_pdf and source_pdf == expected_pdf)
    return not (source_pdf and expected_pdf and source_pdf != expected_pdf)
