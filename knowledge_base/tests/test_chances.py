import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from export_chances import CHANCE_FILE
from query import make_parser, read_json, run
from validate_chances import validate_chances


class ChanceCatalogTests(unittest.TestCase):
    def test_atlas_categories_and_mode_scope(self):
        document = read_json(ROOT / CHANCE_FILE)
        self.assertEqual(document['counts'], {'atlas': 135, 'regular_configs': 463, 'ascension_configs': 234})
        self.assertEqual([len(row['atlas_ids']) for row in document['entrance_groups']], [18, 34, 1, 70, 3, 9])
        report = validate_chances(ROOT, '2.10-27', True)
        self.assertEqual(report['atlas_and_followups'], 170)
        self.assertEqual(report['source_regeneration'], 'matched')

    def test_linked_choices_and_event_conditions(self):
        parser = make_parser()
        menu = run(parser.parse_args(['chance', '香食肆']))['result']['chances'][0]
        choices = menu['configured_pools'][0]['candidates']
        self.assertEqual([row['followup']['id'] for row in choices], [10481, 10482, 10483])
        self.assertEqual(menu['experience'], 1)
        event = run(parser.parse_args(['chance', '39440']))['result']['chances'][0]
        flow = event['flows'][0]
        self.assertEqual((event['name'], flow['max_per_run']), ('再次挑战', 1))
        self.assertEqual(flow['enter_condition_expression']['conditions'][0]['right'], 4)
        self.assertEqual(flow['stages'][0]['success_stage_id'], 2)
        matches = run(parser.parse_args(['chances', '--entrance', '祭炼']))['result']
        self.assertEqual(matches['matched_count'], 9)


if __name__ == '__main__':
    unittest.main()
