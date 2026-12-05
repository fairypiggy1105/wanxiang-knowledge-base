"""Build the PvE atlas with card and skill references."""

import argparse
from collections import defaultdict
from pathlib import Path

from card_effects import SIZES, TIER_NAMES, Exporter, file_hash, unique_index, write_json
from card_tables import SWORD_FACTION_ID, card, load_records
from kb_paths import MONSTER_ATLAS as MONSTER_FILE, ROOT
from monster_tables import monster, skill


MONSTER_TABLES = {'atlas': 'tb_Mosnter', 'ascension': 'tb_ascension_Mosnter'}
QUALITY_NAMES = (*TIER_NAMES, '道阶')


def component_assets(exporter, monster_source):
    return {f'client/{name}': file_hash(exporter.source / name)
            for name in ('tbcard.bytes', 'tblang.bytes', 'tbbufflogic.bytes', 'buff_logic.bin.bytes', 'types.txt')} | {
        f'monsters/{name}.bytes': file_hash(monster_source / f'{name}.bytes')
        for name in (*MONSTER_TABLES.values(), 'tbskill')
    }


def build(root, version, source_date):
    client_source, monster_source = root / 'source/client', root / 'source/monsters'
    exporter = Exporter(client_source)
    all_cards = unique_index(load_records('tbcard', card, client_source), 'id')
    all_skills = unique_index(load_records('tbskill', skill, monster_source), 'id')
    source_tables = {key: load_records(table, monster, monster_source) for key, table in MONSTER_TABLES.items()}
    source_meta = component_assets(exporter, monster_source)
    monsters = []
    for config_set, source in source_tables.items():
        for row in sorted(source, key=lambda record: (record['day'], record['quality'], record['source_index'])):
            if row['ascension_override']:
                raise ValueError('遇到需要确认合并规则的奇兽模式覆盖配置。')
            lineup = []
            for order, entry in enumerate(row['deck'], start=1):
                definition = all_cards[entry['card_id']]
                tier = entry['tier']
                if not definition['tier'] <= tier <= 4:
                    raise ValueError(f"非法的卡牌阶位 {row['id']}: {entry}")
                refinement = entry['refinement_id']
                if refinement and refinement not in dict(definition['enchantments']):
                    raise ValueError(f"卡牌没有配置该祭炼 {row['id']}: {entry}")
                name = exporter.printed_enchant(refinement) if refinement else None
                lineup.append(entry | {'order': order, 'name': exporter.languages[definition['name_key']],
                                       'tier_name': TIER_NAMES[tier], 'refinement': name,
                                       'slots': definition['size'], 'size': SIZES[definition['size']],
                                       'types': exporter.localized_types(definition['types']),
                                       'faction_id': definition['hero'], 'sword_kb_reference': definition['hero'] == SWORD_FACTION_ID})
            powers = []
            for order, entry in enumerate(row['skills'], start=1):
                definition = all_skills[entry['skill_id']]
                if not definition['minimum_tier'] <= entry['tier'] <= 4:
                    raise ValueError(f"非法的功法阶位 {row['id']}: {entry}")
                powers.append(entry | {'order': order, 'name': exporter.languages[definition['name_key']],
                                       'tier_name': TIER_NAMES[entry['tier']]})
            occupied = sum(entry['slots'] for entry in lineup)
            if occupied > 10:
                raise ValueError(f"奇兽 {row['id']} 的配置超过当前图鉴布局可用的 10 格。")
            # MonsterDetailPanel centers packed cards using integer division in the 10-slot view.
            slot = (10 - occupied) // 2 + 1 if occupied else 1
            for entry in lineup:
                entry['preview_slot_start'] = slot
                slot += entry['slots']
            record = {key: row[key] for key in ('id', 'day', 'source_index', 'quality', 'max_hp', 'atlas_visible',
                                               'name_key', 'appearance_modes_raw')}
            record.update(name=exporter.languages[row['name_key']], quality_name=QUALITY_NAMES[row['quality']],
                          config_set=config_set, deck=lineup, skills=powers, preview_occupied_slots=occupied,
                          rewards={key: len(row[f'{key}_marks']) for key in ('gold', 'experience')},
                          reward_marks={key: row[f'{key}_marks'] for key in ('gold', 'experience')})
            if row['story_key']:
                record['story'] = exporter.languages[row['story_key']]
                record['story_key'] = row['story_key']
            monsters.append(record)
    days = defaultdict(lambda: defaultdict(list))
    for entry in monsters:
        if entry['atlas_visible'] and entry['day'] > 0:
            days[entry['config_set']][str(entry['day'])].append(entry['id'])
    metadata = {'schema_version': 1, 'game': '万象奇局', 'game_version': version, 'source_date': source_date}
    totals = {mode: {'records': len(records), 'atlas_flagged': sum(row['atlas_visible'] for row in records)}
              for mode, records in source_tables.items()}
    return metadata | dict(monsters=monsters, day_index={mode: dict(groups) for mode, groups in days.items()},
                           counts=totals, source_hashes=source_meta)


def main():
    parser = argparse.ArgumentParser(description='生成奇兽图鉴及卡牌、功法引用')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--version', default='2.10-27')
    parser.add_argument('--source-date', default='2026-12-04')
    args = parser.parse_args()
    monsters = build(args.root, args.version, args.source_date)
    destination = args.output or args.root
    write_json(destination / MONSTER_FILE, monsters)
    print(f"monsters={len(monsters['monsters'])}")


if __name__ == '__main__':
    main()
