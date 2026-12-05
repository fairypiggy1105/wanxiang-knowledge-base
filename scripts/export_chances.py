"""Build the chance encyclopedia and link its local gameplay configuration."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from card_effects import TIER_NAMES, file_hash, unique_index, write_json
from card_tables import enum_values, language, load_records
from chance_tables import (ASCENSION_ENTRY, COMBAT_FIELDS, TABLE_FIELDS, UNLOCK_ITEMS, UNLOCK_STAGES,
                           combat_table, load_table, mode_table)
from kb_paths import CHANCE_ATLAS as CHANCE_FILE, ROOT


ENTRANCE_GROUPS = {1: '功法', 2: '物品', 3: '祭炼物品奖励', 4: '事件与奖励', 5: '进阶', 6: '祭炼'}
FACTIONS = {'ALL': '全部道统', 'TianGong': '玄机', 'CangLan': '剑心', 'WanBao': '通宝', 'Common': '通用'}
QUALITY_NAMES = (*TIER_NAMES, '道阶')


def is_atlas_chance(row):
    return (not 1710000 <= row['id'] < 1800000 and row['show_in_atlas'] and not row['novice_only']
            and 8 not in row['merchant_types'] and row['entrance_icon_type'] in ENTRANCE_GROUPS)


def localized(value, translations):
    if not value:
        return ''
    text = translations.get(value, value)
    return re.sub(r'\{tier=(\d+)\}', lambda match: translations[f'UI_LEVEL_{match[1]}'], text)


def enum_entry(enums, group, value):
    return {'id': value, 'code': enums[group].get(value)}


def display_quality(value):
    return QUALITY_NAMES[value] if 0 < value < len(QUALITY_NAMES) else None


def group_by(rows, key):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)
    return grouped


def with_conditions(row, *keys):
    result = row.copy()
    for key in keys:
        text = row[key].strip()
        if text.startswith(('{', '[')):
            try:
                result[f'{key}_expression'] = json.loads(text)
            except json.JSONDecodeError:
                # The client also stores its own non-JSON condition syntax.
                continue
    return result


def build_flows(tables, translations):
    slots = group_by(tables['encounter_slot'], 'operation_id')
    actions = group_by(tables['encounter_action'], 'operation_id')
    operations = group_by(tables['encounter_operation'], 'definition_id')
    stages = group_by(tables['encounter_stage'], 'definition_id')
    for definition in tables['encounter_definition']:
        key = definition['id']
        yield with_conditions(definition, 'enter_condition') | {
            'stages': [with_conditions(r, 'enter_condition') for r in sorted(stages[key], key=lambda r: r['stage_id'])],
            'operations': [operation | {
                'confirm_text': localized(operation['confirm_text_key'], translations),
                'slots': [with_conditions(r, 'condition') for r in sorted(slots[operation['id']], key=lambda r: r['sort_order'])],
                'actions': [with_conditions(r, 'value', 'selector')
                            for r in sorted(actions[operation['id']], key=lambda r: r['sort_order'])],
            } for operation in sorted(operations[key], key=lambda r: r['id'])],
        }


def build_mode(source, translations, enums, ascension):
    tables = {key: mode_table(source, key, ascension) for key in TABLE_FIELDS}
    combat = {key: combat_table(source / 'combat', key, ascension) for key in COMBAT_FIELDS}
    schedules = group_by(tables['merchant_hour_schedule'], 'merchant_id')
    flows = list(build_flows(tables, translations))
    by_merchant = group_by(flows, 'merchant_id')
    query_slots = group_by(combat['merchant_query'], 'merchant_id')
    chances = []
    for row in tables['merchant_pool']:
        merchant_id = row['id']
        chances.append(row | {
            'name': localized(row['name_key'], translations), 'description': localized(row['description_key'], translations),
            'story': localized(row['story_key'], translations), 'quality_name': display_quality(row['quality']),
            'atlas_visible': not ascension and is_atlas_chance(row),
            'entrance_group': ENTRANCE_GROUPS.get(row['entrance_icon_type']),
            'faction_labels': [FACTIONS.get(tag, tag) for tag in row['heroes']],
            'goods_type_codes': [enum_entry(enums, 'EMerchantGoodsType', x) for x in row['goods_types']],
            'merchant_type_codes': [enum_entry(enums, 'EMerchantType', x) for x in row['merchant_types']],
            'entry_effects': [enum_entry(enums, 'EMerchantEntryBonusEffect', x) for x in row['entry_bonus_effects']],
            'option_source_code': enum_entry(enums, 'EMerchantOptionSource', row['option_source'])['code'],
            'fixed_schedule': sorted(schedules[merchant_id], key=lambda x: (x['day'], x['hour'])),
            'flow_ids': [flow['id'] for flow in by_merchant[merchant_id]],
            'supplemental_query_slots': sorted(query_slots[merchant_id], key=lambda x: (x['sort_order'], x['id'])),
        })
    goods = []
    for row in tables['goods']:
        goods.append(row | {'name': localized(row['name_key'], translations),
                            'type_code': enum_entry(enums, 'EMerchantGoodsType', row['goods_type'])['code'],
                            'quality_name': display_quality(row['quality']),
                            'enchant_code': enum_entry(enums, 'EEnchant', row['enchant'])['code']})
    return {'chances': chances, 'goods_pools': tables['goodspool'], 'goods': goods, 'encounter_flows': flows,
            'supplemental_combat': {key: rows for key, rows in combat.items() if key != 'merchant_query'}}


def build(root, version, source_date):
    client = root / 'source/client'
    source = root / 'source/chances'
    translations = {key: cn for key, cn, *_ in load_records('tblang', language, client)}
    enums = enum_values((client / 'types.txt').read_text(encoding='utf-8-sig'))
    # The source also includes the dedicated merchant enums from the same assembly.
    enums.update(enum_values((source / 'merchant_enums.txt').read_text(encoding='utf-8-sig')))
    modes = {mode: build_mode(source, translations, enums, ascension=(mode == 'ascension'))
             for mode in ('regular', 'ascension')}
    atlas = [row for row in modes['regular']['chances'] if row['atlas_visible']]
    categories = [{'id': key, 'name': label, 'atlas_ids': [r['id'] for r in atlas if r['entrance_icon_type'] == key]}
                  for key, label in ENTRANCE_GROUPS.items()]
    ascension_entries = [row | {'name': localized(row['name_key'], translations),
                                'description': localized(row['description_key'], translations)}
                         for row in load_table(source, 'tb_ascension_encounter', ASCENSION_ENTRY)]
    source_files = [client / 'tblang.bytes', client / 'types.txt', *sorted(p for p in source.rglob('*') if p.is_file())]
    return {'schema_version': 1, 'game': '万象奇局', 'game_version': version, 'source_date': source_date,
            'counts': {'atlas': len(atlas), 'regular_configs': len(modes['regular']['chances']),
                       'ascension_configs': len(modes['ascension']['chances'])},
            'source_hashes': {path.relative_to(root / 'source').as_posix(): file_hash(path) for path in source_files},
            'entrance_groups': categories, 'unlock_stages': load_table(source, 'tb_chance_unlock_stage', UNLOCK_STAGES),
            'unlock_items': load_table(source, 'tb_chance_unlock_item', UNLOCK_ITEMS),
            'ascension_entries': ascension_entries, 'modes': modes}


def main():
    parser = argparse.ArgumentParser(description='生成全量机缘图鉴与关联的客户端配置')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--version', default='2.10-27')
    parser.add_argument('--source-date', default='2026-12-04')
    args = parser.parse_args()
    dataset = build(args.root, args.version, args.source_date)
    write_json((args.output or args.root) / CHANCE_FILE, dataset)
    print(dataset['counts'])


if __name__ == '__main__':
    main()
