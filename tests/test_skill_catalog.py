import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from export_skills import CATALOG_FILE
from query import make_parser, read_json, run
from validate_skills import validate_skills


class SkillCatalogTests(unittest.TestCase):
    def test_sword_atlas_uses_membership_and_visibility(self):
        catalog = read_json(ROOT / CATALOG_FILE)
        expected = [row for row in catalog['skills'] if 1002 in row['faction_ids'] and row['atlas_visible']]
        args = make_parser().parse_args(['skills', '--faction', '剑心', '--detail', '--limit', '100'])
        self.assertEqual(run(args)['result']['skills'], expected)
        self.assertEqual(sum(row['faction_ids'] == [1002] for row in expected), 9)
        report = validate_skills(ROOT, '2.10-27', True)
        self.assertEqual(report['catalog'], {'skills': 288, 'tiers': 749})
        self.assertEqual(report['sword_atlas'], {'skills': 76, 'tiers': 218})
        self.assertEqual(report['sword_hidden_skills'], 11)
        self.assertEqual(report['source_regeneration'], 'matched')

    def test_query_matches_description_with_values_from_two_buffs(self):
        parser = make_parser()
        query = lambda *args: run(parser.parse_args(args))['result']
        exact = query('skill', '烈性火', '--faction', '剑心', '--tier', '神阶')
        tiers = exact['skills'][0]['tiers']
        self.assertEqual(len(tiers), 1)
        self.assertEqual(tiers[0]['effects'][0]['text'], '灼烧时，获得9自愈且己方武器攻击力+9')
        listing = query('skills', '--faction', '1002', '--keyword', '获得9自愈', '--tier', '神阶')
        self.assertIn('烈性火', [row['name'] for row in listing['skills']])
        self.assertEqual(query('skills', '--faction', '剑心')['matched_count'], 76)
        self.assertEqual(query('skills', '--faction', '剑心', '--visibility', 'all')['matched_count'], 87)
        same_name = query('skill', '预热', '--faction', '剑心')
        self.assertEqual([row['id'] for row in same_name['skills']], [3199004, 3199950])


if __name__ == '__main__':
    unittest.main()
