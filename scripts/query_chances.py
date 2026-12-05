"""Look up encyclopedia entries and expand their configured choices."""

from export_chances import CHANCE_FILE, ENTRANCE_GROUPS, FACTIONS
from kb_paths import data_file


def add_parser(commands, limit_number):
    def common(command):
        command.add_argument('--mode', choices=['regular', 'ascension'], default='regular')
        command.add_argument('--visibility', choices=['visible', 'hidden', 'all'])
        command.add_argument('--faction', choices=sorted(set(FACTIONS.values())))
        command.add_argument('--limit', type=limit_number, default=20)
        command.add_argument('--expand-pools', action='store_true', help='展开全部货品池候选')

    one = commands.add_parser('chance', help='按名称或 ID 查询机缘和选项')
    common(one)
    one.add_argument('identifier')
    many = commands.add_parser('chances', help='按类别、道统、经验和关键词筛选机缘')
    common(many)
    many.add_argument('--entrance', choices=[*map(str, ENTRANCE_GROUPS), *ENTRANCE_GROUPS.values()])
    many.add_argument('--keyword', action='append', default=[])
    many.add_argument('--min-experience', type=int)
    many.add_argument('--detail', action='store_true')


def summary(row):
    keys = ('id', 'name', 'description', 'quality_name', 'experience', 'entrance_group', 'faction_labels', 'atlas_visible')
    return {key: row[key] for key in keys}


class ChanceLookup:
    def __init__(self, table):
        self.chances = {row['id']: row for row in table['chances']}
        self.pools = {row['id']: row for row in table['goods_pools']}
        self.goods = {row['id']: row for row in table['goods']}
        self.flows = {row['id']: row for row in table['encounter_flows']}
        combat = table['supplemental_combat']
        self.templates = {row['id']: row for row in combat['query_template']}
        self.rules = {row['id']: row for row in combat['query_rule']}
        self.batch_policies = {row['id']: row for row in combat['query_batch_policy']}

    def goods_detail(self, goods_id):
        row = self.goods[goods_id]
        candidate = {key: row[key] for key in ('id', 'name', 'quality_name', 'type_code', 'related_id', 'price', 'show_price')}
        if row['type_code'] == 'Merchant' and row['related_id'] in self.chances:
            followup = self.chances[row['related_id']]
            candidate['followup'] = summary(followup) | {'goods_pool_ids': followup['goods_pool_ids'],
                                                       'flow_ids': followup['flow_ids']}
        if row['pve_monster_id']:
            candidate.update(monster_id=row['pve_monster_id'], day_condition=row['pve_day_condition'])
        if row['enchant']:
            candidate['enchant_code'] = row['enchant_code']
        return candidate

    def pool_detail(self, pool_id, expand):
        row = self.pools[pool_id]
        ids = row['goods_ids']
        result = {'id': pool_id, 'source_name': row['name'], 'candidate_count': len(ids), 'expanded': expand or len(ids) <= 12}
        if result['expanded']:
            result['candidates'] = [self.goods_detail(goods_id) for goods_id in ids]
        return result

    def detail(self, row, expand_pools):
        queries = []
        for slot in row['supplemental_query_slots']:
            template = self.templates[slot['query_template_id']]
            queries.append(slot | {'template': template, 'rule': self.rules.get(template['query_rule_id']),
                                   'batch_policy': self.batch_policies.get(template['batch_policy_id'])})
        return row | {
            'configured_pools': [self.pool_detail(pool, expand_pools) for pool in row['goods_pool_ids']],
            'pve_candidates': [self.goods_detail(goods_id) for goods_id in row['pve_event_pool']],
            'appended_goods': self.goods_detail(row['append_goods_id']) if row['append_goods_id'] else None,
            'flows': [self.flows[flow_id] for flow_id in row['flow_ids']],
            'supplemental_query_slots': queries,
        }


def run_chance_query(args, read_json):
    data = read_json(data_file(args.root, CHANCE_FILE))
    table = data['modes'][args.mode]
    exact = args.command == 'chance'
    visibility = args.visibility or ('visible' if args.mode == 'regular' else 'all')
    faction = args.faction
    rows = []
    for row in table['chances']:
        if visibility != 'all' and row['atlas_visible'] != (visibility == 'visible'):
            continue
        if faction not in (None, '全部道统') and 'ALL' not in row['heroes'] and faction not in row['faction_labels']:
            continue
        if exact:
            if args.identifier not in (row['name'], str(row['id'])):
                continue
        else:
            if args.entrance and args.entrance not in (row['entrance_group'], str(row['entrance_icon_type'])):
                continue
            if args.min_experience is not None and row['experience'] < args.min_experience:
                continue
            text = '\n'.join(row[key] for key in ('name', 'description', 'story')).casefold()
            if not all(word.casefold() in text for word in args.keyword):
                continue
        rows.append(row)
    detail = exact or args.detail or args.expand_pools
    lookup = ChanceLookup(table) if detail else None
    selected = rows[:args.limit]
    return data, {'mode': args.mode, 'visibility': visibility, 'matched_count': len(rows),
                  'returned_count': len(selected), 'truncated': len(selected) < len(rows),
                  'chances': [lookup.detail(row, args.expand_pools) if lookup else summary(row) for row in selected]}
