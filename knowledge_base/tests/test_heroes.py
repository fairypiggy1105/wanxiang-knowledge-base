import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from export_heroes import validate_heroes
from kb_paths import ALL_CARDS, ALL_SKILLS, HERO_CATALOG
from query import make_parser, read_json, run


class HeroCatalogTests(unittest.TestCase):
    def test_roster_and_source_rebuild(self):
        catalog = read_json(ROOT / HERO_CATALOG)
        cards = read_json(ROOT / ALL_CARDS)
        powers = read_json(ROOT / ALL_SKILLS)
        report = validate_heroes(ROOT, catalog, cards, powers, True)
        self.assertEqual(report['characters_by_faction'], {'玄机': 4, '剑心': 3, '通宝': 4})
        self.assertEqual(report['skill_stages'], 33)
        self.assertEqual(report['source_regeneration'], 'matched')

    def test_faction_and_stage_queries(self):
        parser = make_parser()
        result = run(parser.parse_args(['heroes', '--faction', '剑心']))['result']
        self.assertEqual({row['name'] for row in result['heroes']}, {'灵芝', '亭长老', '姜澄'})
        hero = run(parser.parse_args(['hero', '12003']))['result']['heroes'][0]
        self.assertEqual((hero['name'], hero['initial_hp']), ('姜澄', 350))
        stages = hero['outfits'][0]['skill_stages']
        self.assertEqual([stage['skill_name'] for stage in stages], ['复仇之剑', '澄心之剑', '沧澜之剑'])
        self.assertEqual(stages[0]['event_rules'][0]['required_day'], 1)
        self.assertEqual([stage['event_rules'][0]['required_level'] for stage in stages[1:]], [7, 11])
        self.assertEqual(stages[0]['card_grants'][0]['card_id'], 990020)
        self.assertIn('道阶', stages[0]['effects'][0]['text'])


if __name__ == '__main__':
    unittest.main()
