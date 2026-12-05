"""Validate atlas coverage, reachable choices and configured stage graphs."""

from export_chances import CHANCE_FILE, ENTRANCE_GROUPS, build, is_atlas_chance
from card_effects import unique_index
from kb_paths import data_file
from query import read_json


def validate_chances(root, game_version, verify_source):
    from validate import check, schema_check

    document = read_json(data_file(root, CHANCE_FILE))
    schema = read_json(root / 'schemas/chances.schema.json')
    schema_check(document, schema, schema)
    check(document['game_version'] == game_version, 'chance database game version mismatch')
    modes = document['modes']
    atlas = [row for row in modes['regular']['chances'] if row['atlas_visible']]
    check(atlas == [row for row in modes['regular']['chances'] if is_atlas_chance(row)], 'chance atlas eligibility mismatch')
    check(all(row['name'] and row['description'] and not row['description'].startswith('BATTLE_MERCHANT_') for row in atlas),
          'chance atlas missing local text')
    categories = unique_index(document['entrance_groups'], 'id')
    check(categories.keys() == ENTRANCE_GROUPS.keys(), 'chance atlas category list mismatch')
    for key, category in categories.items():
        check(category['atlas_ids'] == [row['id'] for row in atlas if row['entrance_icon_type'] == key], 'category index mismatch')
    check(document['counts'] == {'atlas': len(atlas), **{f'{mode}_configs': len(table['chances']) for mode, table in modes.items()}},
          'chance record count mismatch')
    report = document['counts'] | {'atlas_with_story': sum(bool(row['story']) for row in atlas)}
    for mode, table in modes.items():
        chance_rows = unique_index(table['chances'], 'id')
        goods = unique_index(table['goods'], 'id')
        pools = unique_index(table['goods_pools'], 'id')
        flows = unique_index(table['encounter_flows'], 'id')
        templates = unique_index(table['supplemental_combat']['query_template'], 'id')
        for row in pools.values():
            check(goods.keys() >= set(row['goods_ids']), 'chance pool refers to unknown goods')
        for row in chance_rows.values():
            check(pools.keys() >= set(row['goods_pool_ids']), 'chance refers to an unknown pool')
            check(goods.keys() >= set(row['pve_event_pool']), 'chance refers to unknown pve goods')
            check(not row['append_goods_id'] or row['append_goods_id'] in goods, 'chance append goods missing')
            check(all(flow_id in flows and flows[flow_id]['merchant_id'] == row['id'] for flow_id in row['flow_ids']),
                  'chance flow link mismatch')
            check(all(slot['query_template_id'] in templates for slot in row['supplemental_query_slots']), 'chance query template missing')
        for flow in flows.values():
            stages = unique_index(flow['stages'], 'stage_id')
            operations = unique_index(flow['operations'], 'id')
            check(flow['merchant_id'] in chance_rows and flow['start_stage_id'] in stages, 'missing chance flow start')
            for stage in stages.values():
                next_stages = [stage[k] for k in ('success_stage_id', 'failure_stage_id', 'cancel_stage_id')]
                check(all(n <= 0 or n in stages for n in next_stages), 'chance stage transition missing')
                op_ids = [stage['operation_id'], *stage['alternative_operation_ids']]
                check(all(k <= 0 or k in operations for k in op_ids), 'chance operation missing')
            for operation in operations.values():
                check(operation['definition_version'] == flow['version'], 'chance operation has the wrong definition version')
                for item in (*operation['slots'], *operation['actions']):
                    check(item['operation_id'] == operation['id'], 'chance operation child refers to a different operation')
        reachable = {row['id'] for row in atlas} if mode == 'regular' else set(chance_rows)
        visited = set()
        while reachable:
            key = reachable.pop()
            visited.add(key)
            row = chance_rows[key]
            option_ids = set(row['pve_event_pool']) | {g for pool_id in row['goods_pool_ids'] for g in pools[pool_id]['goods_ids']}
            if row['append_goods_id']:
                option_ids.add(row['append_goods_id'])
            for option_id in option_ids:
                option = goods[option_id]
                if option['type_code'] == 'Merchant':
                    followup = option['related_id']
                    check(followup in chance_rows, f'{key}: chance follow-up {followup} is missing')
                    if followup not in visited:
                        reachable.add(followup)
        report[f'{mode}_flows'] = len(flows)
        if mode == 'regular':
            report['atlas_and_followups'] = len(visited)
    if verify_source:
        check(document == build(root, game_version, document['source_date']), 'chance encyclopedia differs from archived tables')
        report['source_regeneration'] = 'matched'
    return report
