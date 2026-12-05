import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from export_cards import CATALOG_FILE
from query import make_parser, read_json, run


class CardCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_json(ROOT / CATALOG_FILE)
        cls.parser = make_parser()

    def query(self, *args):
        return run(self.parser.parse_args(args))['result']

    def test_client_groups_and_existing_default_queries(self):
        self.assertEqual(self.catalog['card_count'], 548)
        self.assertEqual(self.catalog['atlas_card_count'], 430)
        self.assertEqual({row['name']: row['card_count'] for row in self.catalog['factions']},
                         {'无道统': 9, '通用': 128, '玄机': 151, '剑心': 131, '通宝': 129})
        self.assertEqual(self.query('filter')['matched_card_count'], 131)
        self.assertEqual(self.query('filter', '--faction', 'all')['matched_card_count'], 548)
        self.assertEqual(self.query('filter', '--faction', '玄机', '--visibility', 'visible')['matched_card_count'], 99)
        self.assertEqual(self.query('card', '玉兔', '--tier', '低阶')['id'], 110001)
        self.assertEqual(self.query('card', '药铺', '--faction', '通宝')['faction_id'], 1003)
        with self.assertRaisesRegex(ValueError, '100003'):
            self.query('card', '金樽', '--faction', '通用')

    def test_named_selectors_and_dynamic_card_effects(self):
        card = self.query('card', '瘟疫瓶', '--tier', '中阶')['config']
        self.assertIn('瘟疫瓶', card['dynamic_stats']['poison'])
        card = self.query('card', '虎牙刀', '--tier', '低阶')['config']
        self.assertIn('200', card['dynamic_stats']['attack'])
        self.assertIn('最大生命值', card['dynamic_stats']['attack'])
        card = self.query('card', '五息守灵', '--tier', '神阶', '--refinement', '金刚')['config']
        self.assertEqual(card['refinement']['effect_text']['active'], ['此物品使用时，获得100护罩'])
        candidates = self.query('links', '--card', '青锋', '--faction', '通宝')
        self.assertGreater(candidates['matched_card_count'], 0)
        self.assertTrue(all(row['faction_id'] == 1003 for row in candidates['cards']))


if __name__ == '__main__':
    unittest.main()
