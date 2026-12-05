import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from query import make_parser, read_json, run
from card_tables import SWORD_FACTION_ID
from kb_paths import ALL_CARDS, ALL_CARD_INDEX
from validate import InvalidData, check_math, schema_check, validate_release


class KnowledgeBaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = read_json(ROOT / ALL_CARDS)
        cls.index = read_json(ROOT / ALL_CARD_INDEX)
        cls.schema = read_json(ROOT / 'schemas/cards.schema.json')
        cls.before = read_json(ROOT / 'source/baseline/剑心卡牌.v1.json')
        cls.by_name = {c['name']: c for c in cls.facts['cards'] if c['faction_id'] == SWORD_FACTION_ID}
        cls.by_variant = {(e['card_id'], e['tier'], e['refinement']): e['rules'] for e in cls.index['entries']}

    def tier(self, name, tier):
        return next(t for t in self.by_name[name]['tiers'] if t['tier'] == tier)

    def rules(self, name, tier, refinement=None):
        return self.by_variant[self.by_name[name]['id'], tier, refinement]

    def test_qingfeng_progression_and_refinements(self):
        self.assertEqual([self.tier('青锋', i)['stats']['attack'] for i in range(1, 5)], [8, 16, 32, 64])
        bronze = self.tier('青锋', 1)
        self.assertEqual(bronze['stats']['cooldown_seconds'], 2)
        self.assertNotIn('crit_chance_percent', bronze['component_stats'])
        self.assertEqual(bronze['refinements']['连珠']['modified_stats']['multicast'], 2)
        self.assertEqual(bronze['refinements']['会心']['modified_stats']['crit_chance_percent'], 50)
        self.assertEqual(bronze['refinements']['武魂']['modified_stats']['attack'], 16)
        self.assertEqual(bronze['refinements']['武魂']['base_effect_changes'][0]['after'], '造成16伤害')

    def test_fenshuici_health_based_damage(self):
        for level, percent in ((3, 20), (4, 30)):
            tier = self.tier('分水刺', level)
            self.assertEqual(tier['component_stats']['attack'], 0)
            self.assertNotIn('attack', tier['stats'])
            self.assertIn(f'敌方最大生命值的{percent}%', tier['dynamic_stats']['attack'])
            soul = tier['refinements']['武魂']
            self.assertNotIn('attack', soul.get('modified_stats', {}))
            self.assertIn(f'{percent}% × 2', soul['modified_dynamic_stats']['attack'])
            self.assertTrue(any(row['attribute'] == 'attack' for row in soul['base_effect_impacts']))

    def test_shinianzhu_cooldown_and_lingyun(self):
        tier = self.tier('石念珠', 2)
        self.assertEqual(tier['stats']['cooldown_seconds'], 8)
        self.assertEqual(tier['stats']['lingyun_capacity'], 4)
        self.assertIn('相邻每有1件水系', tier['dynamic_stats']['cooldown_seconds'])
        self.assertIn('当前灵蕴数量', tier['dynamic_stats']['multicast'])
        self.assertNotIn('multicast', tier['stats'])
        self.assertIn('加速1件物品2秒', tier['refinements']['加速']['modified_base_effects']['active'])
        self.assertTrue(any(r.get('condition_types') == ['水系'] and 'adjacent' in r.get('condition_positions', [])
                            for r in self.rules('石念珠', 2)))

    def test_baiyuhailuo_conditional_cooldown(self):
        tier = self.tier('白玉海螺', 2)
        self.assertEqual(tier['stats']['cooldown_seconds'], 5)
        self.assertIn('风系或大型物品', tier['dynamic_stats']['cooldown_seconds'])
        self.assertIn('50%', tier['dynamic_stats']['cooldown_seconds'])
        self.assertTrue(any('haste' in r.get('produces', []) and 'adjacent' in r.get('target_positions', [])
                            for r in self.rules('白玉海螺', 2)))

    def test_jujisha_reacts_to_ally_haste(self):
        rules = self.rules('巨齿鲨', 2)
        self.assertFalse(any('haste' in r.get('produces', []) for r in rules))
        self.assertTrue(any('haste_applied' in r.get('responds_to', []) and r.get('trigger_types') == ['伙伴']
                            and 'attack_growth' in r.get('produces', []) and '武器' in r.get('target_types', []) for r in rules))
        self.assertTrue(any('haste' in r.get('produces', []) for r in self.rules('巨齿鲨', 2, '加速')))

    def test_fengyuzhou_parameter_changes(self):
        tier = self.tier('凤羽卷轴', 1)
        self.assertNotIn('cooldown_seconds', tier['stats'])
        self.assertNotIn('active', tier['effects'])
        pearl = tier['refinements']['连珠']
        self.assertNotIn('multicast', pearl.get('modified_stats', {}))
        self.assertEqual(len(pearl['base_effect_changes']), 2)
        self.assertIn('相邻物品暴击率+20%', pearl['modified_base_effects']['passive'])
        self.assertIn('相邻物品冷却时间缩短10%', pearl['modified_base_effects']['passive'])
        self.assertFalse(pearl['added_operations'])
        self.assertTrue(any('critical_hit' in r.get('responds_to', []) and 'damage' in r.get('produces', [])
                            for r in self.rules('凤羽卷轴', 1, '武魂')))

    def test_wanjian_lingyun_and_non_multicast_enchant(self):
        tier = self.tier('万剑归宗', 3)
        self.assertEqual(tier['stats']['lingyun_capacity'], 2)
        self.assertIn('其他灵蕴物品使用时', tier['dynamic_stats']['multicast'])
        self.assertEqual(tier['refinements']['连珠']['modified_stats'], {'attack': 400})
        self.assertTrue(any('lingyun_equipped' in r.get('resource_dependencies', []) and 'battle_change' in r.get('growth', [])
                            for r in self.rules('万剑归宗', 3)))

    def test_fishing_rod_target_scaling_and_daily_generation(self):
        for level in range(1, 5):
            tier = self.tier('钓鱼竿', level)
            self.assertIn(f'减速{level}件敌方物品2秒', tier['effects']['active'])
            self.assertTrue(any('day_start' in r.get('responds_to', []) and 'card_generation' in r.get('produces', [])
                                for r in self.rules('钓鱼竿', level)))

    def test_hidden_card_and_conditional_multiplier(self):
        self.assertFalse(self.by_name['海啸']['atlas_visible'])
        self.assertIn('摧毁双方场上所有小型和中型物品', self.tier('海啸', 3)['effects']['active'])
        tier = self.tier('血月绝剑', 3)
        self.assertEqual(tier['stats']['attack'], 100)
        self.assertIn('唯一的武器', tier['dynamic_stats']['attack'])

    def test_directional_scope_and_explicit_lingyun_consumption(self):
        directions = {tuple(rule['target_positions']) for rule in self.rules('双鱼玉佩', self.by_name['双鱼玉佩']['minimum_tier'])
                      if 'target_positions' in rule}
        self.assertTrue({('left',), ('right',)} <= directions)
        rules = self.rules('雷剑', self.by_name['雷剑']['minimum_tier'])
        self.assertTrue(any('lingyun_consume' in r.get('produces', []) and 'lingyun_change' not in r.get('resource_provides', [])
                            for r in rules))

    def test_release_and_schema(self):
        report = validate_release(self.facts, self.index, self.schema, self.before)
        self.assertEqual((report['after']['cards'], report['after']['tiers'], report['after']['refinements']), (548, 1756, 20537))
        sword = report['sword_baseline']['after']
        self.assertEqual((sword['cards'], sword['tiers'], sword['refinements']), (131, 419, 5297))
        with self.assertRaises(InvalidData):
            schema_check('2', self.schema['$defs']['tierNumber'], self.schema)
        with self.assertRaises(InvalidData):
            check_math({'status': 'static', 'conditional': True, 'event': 'OnUse'}, 'bad rule')

    def test_all_sword_queries_use_current_multicast_formulas(self):
        parser = make_parser()
        effects = {'电鳐': '相邻的伙伴或风水奇术物品数量', '火鸾鸟': '相邻的伙伴或洞天福地物品数量',
                   '雷剑': '此物品当前灵蕴数量'}
        for name, text in effects.items():
            with self.subTest(card=name):
                args = ['card', name, '--tier', '低阶']
                card = run(parser.parse_args(args))['result']
                sword = run(parser.parse_args([*args, '--faction', '剑心']))['result']
                all_cards = run(parser.parse_args([*args, '--faction', 'all']))['result']
                self.assertEqual(card, sword)
                self.assertEqual(sword, all_cards)
                self.assertIn(text, card['config']['dynamic_stats']['multicast'])

    def test_invalid_index_reference_is_rejected(self):
        corrupted = dict(self.index)
        invalid = dict(self.index['entries'][0], tier=0)
        corrupted['entries'] = [invalid] + self.index['entries'][1:]
        with self.assertRaisesRegex(InvalidData, 'invalid semantic index key'):
            validate_release(self.facts, corrupted, self.schema)

    def test_query_summary_stats_and_comparison(self):
        parser = make_parser()
        result = run(parser.parse_args(['card', '120002']))['result']
        self.assertEqual(len(result['available_tiers']), 4)
        self.assertNotIn('config', result)
        result = run(parser.parse_args(['filter', '--type', '武器', '--tier', '低阶', '--cooldown-max', '2',
                                        '--stat', 'attack', 'ge', '8', '--visibility', 'visible']))['result']
        self.assertIn('青锋', {x['name'] for x in result['cards']})
        result = run(parser.parse_args(['compare', '青锋', '--tier', '低阶', '--tier', '神阶', '--refinement', '武魂']))['result']
        self.assertEqual(result['comparisons_to_first'][0]['static_diff']['attack'], {'before': 8, 'after': 64})
        self.assertEqual(result['rows'][0]['refinement_comparison']['static_diff']['attack']['after'], 16)

    def test_query_synergy_and_refinement_scope(self):
        parser = make_parser()
        received = run(parser.parse_args(['links', '--responds-to', 'haste_applied', '--trigger-type', '伙伴', '--visibility', 'visible']))['result']
        self.assertIn('巨齿鲨', {x['name'] for x in received['cards']})
        providers = run(parser.parse_args(['links', '--produces', 'haste', '--limit', '131']))['result']
        self.assertNotIn('巨齿鲨', {x['name'] for x in providers['cards']})
        candidates = run(parser.parse_args(['links', '--card', '石念珠', '--seed-tier', '中阶',
                                              '--produces', 'cooldown_reduction', '--side', 'ally', '--tier', '低阶']))['result']
        self.assertIn('凤羽卷轴', {x['name'] for x in candidates['cards']})
        changes = run(parser.parse_args(['links', '--modifies', 'haste', '--tier', '中阶', '--refinement', '加速']))['result']
        self.assertIn('石念珠', {x['name'] for x in changes['cards']})

    def test_cli_utf8_from_other_working_directory(self):
        ran = subprocess.run([sys.executable, str(ROOT / 'scripts/query.py'), 'card', '青锋', '--tier', '1'],
                             cwd=ROOT / 'tests', capture_output=True, encoding='utf-8', check=True)
        self.assertEqual(json.loads(ran.stdout)['result']['name'], '青锋')


if __name__ == '__main__':
    unittest.main()
