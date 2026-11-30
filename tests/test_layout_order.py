"""시험지 균등 정렬과 배치 순서 제안(2026-11-30, docs/intent/시험지-균등-정렬.md)."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image     # .runtime/packages 의 PIL보다 먼저(설치된 Python에 맞는 것)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.runtime/packages'))
from app import core, layout_order as L, paper_layout as P
from tools import gen

PITCH = 17.6
# 한글 실측(B4 2단 학교 양식): 한 단 48줄, 첫 쪽 왼쪽 단은 머리 한 줄만큼 덜, 마지막 쪽 오른쪽 단은 확인 사항 표 위 44줄
GEO = {'pitch': PITCH, 'top': 106.08, 'lines': 48, 'limit': 47 * PITCH + P.SLACK, 'limit_first': 46 * PITCH + P.SLACK,
       'lines_last_right': 44, 'limit_last_right': 43 * PITCH + P.SLACK}

def units(*lines):
    """문항 높이를 줄 수로: 높이 = 줄 수 × 줄 간격(다음 줄이 시작할 자리까지)."""
    return [{'height': n * PITCH, 'span': 0, 'tail': 0.0} for n in lines]

def card(no, difficulty='중', **kw):
    c = core.blank_card(no); c.update(id=f'{no:016x}', type='최선답형', difficulty=difficulty, answer=no % 5 + 1); c.update(kw)
    return c

def measured(cards, lines):
    return {'version': 2, 'cards': [c['id'] for c in cards], 'report': {'geometry': GEO, 'units': units(*lines)}}


class Assign(unittest.TestCase):
    def test_two_question_column_keeps_one_line_at_the_bottom_and_splits_the_rest_evenly(self):
        plan = P.assign(units(10, 10, 10, 30, 30), [None] * 5, GEO)
        self.assertEqual([c['cards'] for c in plan['columns']], [[0, 1, 2], [3], [4]])
        # 첫 쪽 왼쪽 단 47줄 = 문항 30줄 + 빈 줄 17: 맨 아래 1, 사이 두 칸에 16을 8·8
        self.assertEqual(plan['blanks'][:3], [8, 8, 1])

    def test_leftover_lines_go_to_the_upper_gaps_first(self):
        plan = P.assign(units(9, 9, 10, 40), [None] * 4, GEO)       # 47 - 28 = 19줄: 맨 아래 1, 사이 18을 9·9
        self.assertEqual(plan['blanks'][:3], [9, 9, 1])
        plan = P.assign(units(9, 9, 9, 40), [None] * 4, GEO)        # 47 - 27 = 20줄: 맨 아래 1, 사이 19를 10·9
        self.assertEqual(plan['blanks'][:3], [10, 9, 1])

    def test_a_question_that_does_not_fit_moves_whole_and_a_single_question_column_fills_below(self):
        plan = P.assign(units(20, 26, 10), [None] * 3, GEO)        # 20+1+26+1 = 48 > 47: 둘째 문항은 다음 단으로
        self.assertEqual([c['cards'] for c in plan['columns']], [[0], [1, 2]])
        self.assertEqual(plan['blanks'][0], 47 - 20)                # 문항 위에, 빈 줄로 끝까지

    def test_every_column_is_filled_to_the_last_line(self):
        sizes = [12, 15, 9, 22, 18, 7, 30, 11]
        plan = P.assign(units(*sizes), [None] * len(sizes), GEO)
        for col in plan['columns'][:-1]:
            k = col['column']; lines = 47 if k == 0 else 48
            self.assertEqual(sum(sizes[i] + plan['blanks'][i] for i in col['cards']), lines)

    def test_last_page_empty_right_column_is_filled_above_the_check_table(self):
        plan = P.assign(units(20, 20, 20), [None] * 3, GEO)        # 첫 쪽 왼쪽 [0,1] → 오른쪽 [2]가 마지막 단(표 위 44줄)
        self.assertEqual([c['cards'] for c in plan['columns']], [[0, 1], [2]])
        self.assertEqual(plan['blanks'][2], 44 - 20)
        plan = P.assign(units(20, 20, 30, 20), [None] * 4, GEO)    # 마지막 단이 왼쪽이면 빈 오른쪽 단 44줄도 채운다
        self.assertEqual(plan['columns'][-1]['column'], 2)
        self.assertEqual(plan['blanks'][3], (48 - 20) + 44)
        self.assertEqual(sum(1 for k in plan['where'].values() if k == 3), 44)

    def test_questions_that_do_not_fit_above_the_check_table_move_to_a_new_page(self):
        plan = P.assign(units(20, 20, 25, 20), [None] * 4, GEO)    # 오른쪽 단 25+1+20 = 46 > 44
        self.assertEqual([c['cards'] for c in plan['columns']], [[0, 1], [2], [3]])
        self.assertEqual(plan['pages'], 2)

    def test_passage_set_stays_together_and_a_long_passage_starts_a_new_column(self):
        plan = P.assign(units(20, 15, 10, 10), [None, None, 's', 's'], GEO)   # 세트(10+10)는 남은 자리에 안 들어가면 함께 넘어간다
        self.assertEqual([c['cards'] for c in plan['columns']], [[0, 1], [2, 3]])
        long = units(10) + [{'height': 1200.0, 'span': 1, 'tail': 300.0}] + units(10)
        plan = P.assign(long, [None, 't', 't'], GEO)
        self.assertEqual([(c['cards'], c['span']) for c in plan['columns']], [([0], False), ([1], True), ([1, 2], False)])


class BalancedBody(unittest.TestCase):
    def setUp(self):
        self.body = [gen.section_start('', '물리'), gen.mkP('1번'), gen.mkP(''), gen.mkP('2번'), gen.mkP('자료'), gen.mkP(''), gen.mkP('')]
        self.starts = [1, 3]

    def text(self, ps):
        return [''.join(p.itertext()) for p in ps[1:]]

    def test_measure_starts_each_question_in_a_new_column_and_ends_with_fill_lines(self):
        out = gen.balanced_body(self.body, self.starts, {'mode': 'measure'}, [])
        self.assertEqual(self.text(out)[:5], ['@@E0', '1번', '@@E1', '2번', '자료'])
        self.assertEqual(out[2].get('ColumnBreak'), 'true')
        fill = [p for p in out if ''.join(p.itertext()).startswith('@@F')]
        self.assertEqual(len(fill), gen.LAYOUT_FILL); self.assertEqual(fill[0].get('PageBreak'), 'true')

    def test_final_puts_planned_blank_lines_with_the_same_shape(self):
        out = gen.balanced_body(self.body, self.starts, {'mode': 'final', 'blanks': [3, 2]}, [])
        self.assertEqual(self.text(out), ['1번', '', '', '', '2번', '자료', '', ''])
        marked = gen.balanced_body(self.body, self.starts, {'mode': 'final', 'blanks': [1, 1], 'mark': True}, [])
        self.assertEqual(self.text(marked), ['1번', '@@B0.0', '2번', '자료', '@@B1.0'])
        blank, mark = out[2], marked[2]
        self.assertEqual(ET.tostring(blank).replace(b'<CHAR />', b''), ET.tostring(mark).replace(b'<CHAR>@@B0.0</CHAR>', b''))


class Score(unittest.TestCase):
    def test_points_print_with_one_decimal(self):
        self.assertEqual([gen.score_text(v) for v in ('4', 4, '3.5', '4.25', '10', 50, '')], ['4.0', '4.0', '3.5', '4.25', '10.0', '50.0', ''])


class Proposal(unittest.TestCase):
    def test_order_keeps_difficulty_band_three_places_sets_and_written_last(self):
        cards = [card(1, '하'), card(2, '하'), card(3, '중', set_id='s1'), card(4, '중', set_id='s1'), card(5, '중'),
                 card(6, '중'), card(7, '상'), card(8, '상'), card(9, '중', type='서술형')]
        result = L.plan(cards, measured(cards, [30, 25, 12, 10, 14, 20, 28, 15, 12]))
        order = result['after']['order']; pos = {cid: i for i, cid in enumerate(order)}
        self.assertEqual(pos[cards[3]['id']], pos[cards[2]['id']] + 1)          # 세트는 붙어 있고 순서 그대로
        self.assertEqual(order[-1], cards[8]['id'])                              # 서답형은 맨 뒤
        by_id = {c['id']: c for c in cards}
        self.assertEqual([by_id[cid]['difficulty'] for cid in order], [c['difficulty'] for c in cards])
        ids = [c['id'] for c in cards]
        self.assertTrue(all(abs(i - ids.index(cid)) <= L.NEAR + 1 for i, cid in enumerate(order)))   # 세트 둘째 문항은 첫 문항을 따라간다

    def test_fewer_columns_are_proposed_without_adding_answer_runs(self):
        # 지금: 30 / 25·15 / 8 세 단. 30·15 / 25·8 이면 두 단(마지막 단은 확인 사항 표 위 44줄)
        cards = [card(i + 1, answer=(i % 5) + 1) for i in range(4)]
        result = L.plan(cards, measured(cards, [30, 25, 15, 8]))
        self.assertTrue(result['changed'])
        self.assertLess(result['after']['column_count'], result['before']['column_count'])
        self.assertLessEqual(len(result['answer_runs']), result['runs_before'])

    def test_no_change_when_columns_are_already_even(self):
        cards = [card(i + 1) for i in range(4)]
        result = L.plan(cards, measured(cards, [20, 20, 20, 20]))
        self.assertFalse(result['changed']); self.assertEqual(result['after']['order'], [c['id'] for c in cards])

    def test_old_exports_and_other_cards_are_refused(self):
        cards = [card(1), card(2)]
        with self.assertRaisesRegex(ValueError, '다시 만든 뒤'): L.plan(cards, None)
        with self.assertRaisesRegex(ValueError, '문항 구성이 다릅니다'): L.plan(cards, measured([card(1), card(3)], [10, 10]))

    def test_answer_runs_are_reported(self):
        cards = [card(i, answer=3) for i in range(1, 5)] + [card(5, answer=1)]
        self.assertEqual(L.answer_runs(cards), [{'answer': '3', 'from': 1, 'to': 4}])


if __name__ == '__main__':
    unittest.main()
