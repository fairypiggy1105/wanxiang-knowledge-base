import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from export_monsters import MONSTER_FILE
from kb_paths import ALL_CARDS, ALL_SKILLS
from query import make_parser, read_json, run
from validate_monsters import validate_encounters


class MonsterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.atlas = read_json(ROOT / MONSTER_FILE)
        cls.skills = read_json(ROOT / ALL_SKILLS)
        cls.cards = read_json(ROOT / ALL_CARDS)
        cls.monsters = {(r['config_set'], r['id']): r for r in cls.atlas['monsters']}

    def test_verified_day_one_roster_and_lineup(self):
        day_one = [self.monsters['atlas', i]['name'] for i in self.atlas['day_index']['atlas']['1']]
        self.assertEqual(day_one, ['抱钱童子', '白鼬挑夫', '灶下鼠', '鲶鱼小将', '紫僵魅', '黑熊头陀', '糯墩墩'])
        catfish = self.monsters['atlas', 3]
        self.assertEqual(catfish['max_hp'], 100)
        self.assertEqual(catfish['rewards'], {'gold': 2, 'experience': 3})
        self.assertEqual([c['name'] for c in catfish['deck']], ['金晶葫芦', '饮血刀', '铁矛剑', '龙须糖', '金晶葫芦'])
        self.assertEqual([c['preview_slot_start'] for c in catfish['deck']], [3, 4, 5, 7, 8])
        self.assertEqual(catfish['skills'][0]['name'], '受训之身')
        self.assertEqual(len(self.monsters['ascension', 3]['deck']), 4)

    def test_day_seven_hp_rewards_and_repeated_cards(self):
        qing = self.monsters['atlas', 58]
        self.assertEqual((qing['max_hp'], qing['rewards']), (1925, {'gold': 4, 'experience': 3}))
        self.assertEqual(qing['skills'][0]['name'], '寻踪之火')
        god = self.monsters['atlas', 111]
        self.assertEqual((god['max_hp'], god['rewards']), (2325, {'gold': 5, 'experience': 4}))
        self.assertEqual([r['name'] for r in god['deck']], ['骨弓', '太一火符'] * 5)
        self.assertEqual([r['tier'] for r in god['deck']], [3, 3, 4, 4, 4, 4, 4, 4, 3, 3])

    def test_skill_parameters_bound_to_explicit_operations(self):
        skills = {r['name']: r for r in self.skills['skills']}
        trained = skills['受训之身']['tiers'][0]['effects'][0]
        self.assertEqual(trained['text'], '当己方物品触发减速时，随机1件己方武器攻击力+5')
        stage = self.monsters['atlas', 58]['skills'][0]['tier']
        tracing = next(tier for tier in skills['寻踪之火']['tiers'] if tier['tier'] == stage)['effects'][0]
        self.assertIn('暴击率+2%', tracing['text'])
        self.assertEqual(tracing['legacy_token_bindings'], {'CritChance': 'crit_delta'})
        archived = skills['一箭穿心']['tiers'][0]['effects'][0]
        self.assertEqual(archived['kind'], 'description')
        self.assertIn('攻击力变为原来的3倍', archived['text'])

    def test_source_and_indexes(self):
        report = validate_encounters(ROOT, self.cards, True)
        self.assertEqual(report['atlas_days'], list(range(1, 11)))
        self.assertEqual(report['counts']['atlas'], {'records': 70, 'atlas_flagged': 56})
        self.assertEqual(report['counts']['ascension']['records'], 47)
        self.assertEqual((report['referenced_skills'], report['referenced_skill_tiers']), (50, 58))
        self.assertEqual(report['skill_lines_with_unresolved_tokens'], 0)

    def test_query_roster_detail_and_visibility(self):
        parser = make_parser()
        query = lambda *args: run(parser.parse_args(list(args)))['result']
        first_day = query('monsters', '--day', '1')
        self.assertEqual(first_day['matched_count'], 7)
        self.assertNotIn('deck', first_day['monsters'][0])
        qing = query('monster', '58', '--skill-effects')['monsters'][0]
        self.assertEqual(qing['skills'][0]['effects'][0]['legacy_token_bindings'], {'CritChance': 'crit_delta'})
        self.assertEqual(query('monster', '910002', '--visibility', 'all')['monsters'][0]['max_hp'], 75)
        matches = query('monsters', '--day', '1', '--card', '龙须糖')['monsters']
        self.assertEqual([row['name'] for row in matches], ['鲶鱼小将'])
        self.assertEqual(query('monsters', '--day', '7', '--mode', 'ascension')['matched_count'], 5)


if __name__ == '__main__':
    unittest.main()
