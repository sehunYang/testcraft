"""문항 생성 품질 단계(2026-11-26): 기계 검증과 설계서 → 초안 → 비판 흐름.
원본 앱 출력(교사 공동 출제와 비교한 시험)에서 나온 결함을 그대로 재현해 반드시 걸리는지 확인한다."""
import sys
import unittest
from pathlib import Path
from PIL import Image     # .runtime/packages 의 PIL보다 먼저(설치된 Python에 맞는 것)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.runtime/packages'))
from app import cli, quality

FIVE = lambda *xs: '\n'.join(f'{n} {x}' for n, x in zip('①②③④⑤', xs))

def item(**kw):
    base = dict(type='최선답형', stem='그림은 물체의 운동을 나타낸 것이다.', question='이에 대한 설명으로 옳은 것은?', statements='',
                choices=FIVE('가', '나나', '다다다', '라라라라', '마마마마마'), answer=3, explanation='정답 ③ 이유가 있다.', review_note='', materials=[])
    base.update(kw); return base

class Checks(unittest.TestCase):
    def test_clean_item_passes(self):
        self.assertEqual(quality.issues(item()), [])

    def test_original_13_no_answer_in_choices(self):
        bad = item(explanation='따라서 $a=-0.20\\pi^{2}$ m/s²이다. 다만 제시된 선택지에 이 값이 없으므로 문항을 수정해야 한다.')
        self.assertTrue(any('미완 표현' in x for x in quality.issues(bad)))

    def test_original_17_answer_value_matches_no_choice(self):
        bad = item(choices=FIVE('$1:3$', '$1:2$', '$1:1$', '$2:1$', '$3:1$'), answer=4,
                   answer_expr='(1-0.3744)/0.3744', choice_values=['1/3', '1/2', '1', '2', '3'])
        self.assertTrue(any('정답 식' in x for x in quality.issues(bad)))

    def test_answer_value_matches_answer_choice(self):
        ok = item(choices=FIVE('$1:2$', '$2:3$', '$1:1$', '$3:2$', '$2:1$'), answer=4,
                  answer_expr='(1-2/5)/(2/5)', choice_values=['1/2', '2/3', '1', '3/2', '2'])
        self.assertEqual(quality.issues(ok), [])
        wrong = dict(ok, answer=3)
        self.assertTrue(any('정답 번호' in x for x in quality.issues(wrong)))

    def test_original_12_table_leaks_withheld_quantity(self):
        table = {'kind': 'table', 'content': '| 과정 | 일의 크기 | 기체가 흡수한 열량 |\n|---|---|---|\n| B→C | 3Q | 4Q |'}
        bad = item(materials=[table])
        found = quality.issues(bad, {'withheld': ['흡수한 열량']})
        self.assertTrue(any('정답 누설' in x for x in found))
        self.assertEqual(quality.issues(item(), {'withheld': ['흡수한 열량']}), [])

    def test_caveat_in_stem(self):
        self.assertTrue(any('단서 조항' in x for x in quality.issues(item(stem='그림은 운동이다. (단, 마찰은 무시한다.)'))))

    def test_hapdap_letter_balance(self):
        st = 'ㄱ. 첫째이다.\nㄴ. 둘째이다.\nㄷ. 셋째이다.'
        unbalanced = item(type='합답형', statements=st, choices=FIVE('ㄱ', 'ㄴ', 'ㄷ', 'ㄱ, ㄴ', 'ㄴ, ㄷ'), answer=4)
        balanced = item(type='합답형', statements=st, choices=FIVE('ㄱ', 'ㄷ', 'ㄱ, ㄴ', 'ㄴ, ㄷ', 'ㄱ, ㄴ, ㄷ'), answer=3)
        self.assertTrue(any('세 번씩' in x for x in quality.issues(unbalanced)))
        self.assertEqual(quality.issues(balanced), [])

    def test_only_answer_has_different_ending(self):
        cue = item(choices=FIVE('줄었다고 볼 수 있겠군.', '낮아졌다고 볼 수 있겠군.', '바꾸었다고 볼 수 있겠군.', '바꾼다고 볼 수 있겠군.', '훨씬 적다는 것을 시사하겠군.'), answer=5)
        self.assertTrue(any('어미' in x for x in quality.issues(cue)))

    def test_trial_17_ugly_ratio_choices(self):
        """2026-11-27 실제 생성 시험: 1:3, 1:2, 13:11, 2:1, 19:5 처럼 큰 수가 든 비 선지를 고치게 한다."""
        ugly = item(choices=FIVE('$1:3$', '$1:2$', '$13:11$', '$2:1$', '$19:5$'), answer=4)
        self.assertTrue(any('작은 정수비' in x for x in quality.issues(ugly)))
        clean = item(choices=FIVE('$9:11$', '$9:10$', '$1:1$', '$10:9$', '$11:9$'), answer=3)
        self.assertFalse(any('작은 정수비' in x for x in quality.issues(clean)))

    def test_missing_parts(self):
        self.assertTrue(quality.issues(item(choices='① 가\n② 나')))

class Pipeline(unittest.TestCase):
    BP = {'design': '수치를 정했다.', 'answer_expr': '3/2', 'choice_plan': ['오답'] * 4 + ['정답'], 'withheld': [], 'questions_for_teacher': []}
    def draft(self, answer):
        return item(choices=FIVE('$1:2$', '$2:3$', '$1:1$', '$3:2$', '$2:1$'), answer=answer, answer_expr='3/2', choice_values=['1/2', '2/3', '1', '3/2', '2'])

    def runner(self, replies):
        calls = []
        def run(extra, schema, tag):
            calls.append((tag, extra)); return replies.pop(0)
        return run, calls

    def test_fixes_wrong_answer_then_passes_critic(self):
        run, calls = self.runner([self.BP, self.draft(3), self.draft(4), {'issues': []}])
        out = quality.generate(run, {'type': '최선답형'})
        self.assertEqual(out['answer'], 4)
        self.assertEqual([c[0] for c in calls], ['blueprint', 'draft0', 'draft1', 'critic'])
        self.assertIn('고칠 점(기계 검증)', calls[2][1])
        self.assertNotIn('자동 검토에서 남은 점', out['review_note'])

    def test_critic_issue_triggers_revision(self):
        revised = dict(self.draft(4), explanation='정답 ④ 고친 해설')
        run, calls = self.runner([self.BP, self.draft(4), {'issues': ['조건이 부족하다']}, revised])
        out = quality.generate(run, {'type': '최선답형'})
        self.assertEqual(out['explanation'], '정답 ④ 고친 해설')
        self.assertEqual(calls[-1][0], 'revise')
        self.assertIn('조건이 부족하다', calls[-1][1])

    def test_unresolved_problems_go_to_review_note(self):
        run, calls = self.runner([self.BP, self.draft(3), self.draft(3), self.draft(3), {'issues': []}])
        out = quality.generate(run, {'type': '최선답형'})
        self.assertIn('자동 검토에서 남은 점', out['review_note'])

    def test_questions_for_teacher_stop_without_feedback(self):
        bp = dict(self.BP, questions_for_teacher=['q가 보강인지 상쇄인지 아이디어에 두 번 나온다.'])
        run, calls = self.runner([bp])
        with self.assertRaises(quality.NeedsTeacher) as stop:
            quality.generate(run, {'type': '최선답형'})
        self.assertIn('q가 보강', str(stop.exception))
        run, calls = self.runner([bp, self.draft(4), {'issues': []}])
        self.assertEqual(quality.generate(run, {'type': '최선답형'}, feedback='p, r 보강, q 상쇄')['answer'], 4)

    def test_old_style_reply_is_used_as_is(self):
        old = item()
        run, calls = self.runner([old])
        self.assertIs(quality.generate(run, {'type': '최선답형'}), old)
        self.assertEqual(len(calls), 1)

    def test_teacher_rules_reach_science_prompts(self):
        self.assertIn('교사 출제 규칙', cli.question_instructions('physics') if 'physics' in cli.GROUP_OF else cli.question_instructions(next(k for k, v in cli.GROUP_OF.items() if v == '과학')))

if __name__ == '__main__':
    unittest.main()
