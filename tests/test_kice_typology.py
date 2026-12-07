import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import kice_identity, kice_typology, variants


class KiceTypologyTests(unittest.TestCase):
    def test_bundled_index_can_be_browsed_without_originals(self):
        courses = kice_typology.browse(None)['courses']
        self.assertEqual(len(courses), 14)
        self.assertIn('10통과1', {course['id'] for course in courses})
        biology = kice_typology.browse(None, '12생과')
        self.assertEqual(min(row['year'] for row in biology['questions']), 2008)
        self.assertEqual(max(row['year'] for row in biology['questions']), 2027)
        self.assertTrue(all(row['original_status'] == 'missing' for row in biology['questions']))
        self.assertTrue(all(set(row['standards']) <= biology['standards'].keys()
                            and set(row['types']) <= biology['types'].keys()
                            for row in biology['questions']))

    def test_image_only_source_requires_matching_pdf_for_preview_and_variant(self):
        data = kice_typology.load()
        course = '12물리'
        key = next(key for key in data['courses'][course]['questions']
                   if data['sources'][key].get('source_text_available') is False)
        identity = data['sources'][key]
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / 'pack'
            (pack / 'q').mkdir(parents=True)
            (pack / 'text').mkdir()
            (pack / 'q' / f'{key}.webp').write_bytes(b'fixture image')
            (pack / 'text' / f'{key}.txt').write_text('', encoding='utf-8')
            row = {'key': key, 'source_pdf_sha256': identity['source_pdf_sha256']}
            index = pack / 'index.json'

            def status():
                index.write_text(json.dumps({'questions': [row]}), encoding='utf-8')
                return next(item['original_status'] for item in kice_typology.browse(pack, course)['questions']
                            if item['key'] == key)

            with patch.object(variants, 'pack_dir', return_value=pack):
                self.assertEqual(status(), 'available')
                self.assertEqual(variants.pack_image(key, course), b'fixture image')
                for pdf_sha in (None, '0' * 64):
                    with self.subTest(pdf_sha=pdf_sha):
                        row['source_pdf_sha256'] = pdf_sha
                        self.assertEqual(status(), 'source_mismatch')
                        with self.assertRaisesRegex(ValueError, '일치하지 않습니다'):
                            variants.pack_image(key, course)
                        with self.assertRaisesRegex(ValueError, '일치하지 않습니다'):
                            variants.save_source(Path(tmp), {'kind': 'kice', 'key': key, 'course': course}, 'a' * 16)
                        self.assertEqual(variants.pack_image(key), b'fixture image')

    def test_legacy_text_source_can_match_without_a_pdf_hash(self):
        text = '1. 원문 내용'
        record = {'source_text_sha256': kice_identity.text_digest(text), 'source_pdf_sha256': 'a' * 64}
        self.assertTrue(kice_identity.matches_source({}, text, record))
        self.assertFalse(kice_identity.matches_source({}, text + ' 수정', record))


if __name__ == '__main__':
    unittest.main()
