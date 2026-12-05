"""Build the opening character roster from client hero and skill-profile tables."""

import argparse
from collections import Counter
from pathlib import Path

from card_effects import Exporter, TIER_NAMES, file_hash, unique_index, write_json
from card_tables import card, load_records
from kb_paths import HERO_CATALOG, ROOT
from monster_tables import skill


def fields(reader, specification):
    readers = {'i': reader.integer, 'b': reader.boolean, 's': reader.string,
               'I': lambda: reader.list(reader.integer), 'S': lambda: reader.list(reader.string)}
    return {name: readers[kind]() for name, kind in (token.split(':') for token in specification.split())}


def with_mode(reader, row):
    row.update(fields(reader, 'appearance_modes_raw:i ascension_order:i'))
    if reader.boolean():
        raise ValueError('发现尚未解析的角色模式覆盖配置。')
    return row


def profile_row(reader):
    profile = fields(reader, 'record_key:s id:i revision:i outfit_id:i enabled:b initial_tier:i max_tier:i '
                             'content_revision:s rule_keys:S detail_group_key:s')
    profile['followup_stages'] = reader.list(lambda: fields(reader, 'skill_id:i initial_tier:i max_tier:i'))
    return with_mode(reader, profile)


def rule_row(reader):
    return with_mode(reader, fields(reader, 'record_key:s id:i revision:i priority:i purpose:i event_type:i '
                                           'required_day:i required_level:i first_level_up_only:b grant_mode:i '
                                           'tier_mode:i tier_value:i qualification_group:s repeat_scope:i max_count:i '
                                           'decline_policy:i reward_group_id:i replacement_stage:i'))


def level_override(reader):
    row = fields(reader, 'id:i hero_tag:s level:i')
    row['health_delta_override'] = reader.integer() if reader.boolean() else None
    return row | fields(reader, 'event_key:s event_id:i mode:i priority:i enabled:b item_tags:I '
                                'check_area:i skip_when_owned:b mechanism_skill_ids:I')


def card_grants(exporter, definition, card_names):
    grants = []
    for buff_id in definition['buffs']:
        for rule in exporter.rules(buff_id):
            for kind, args in rule.actions:
                item = args.get('itemId')
                if kind != 'SpawnOrCreate' or not item or item['type'] != 'Constant':
                    continue
                card_id = item.get('params', item)['value']
                if args.get('targetOwner', {}).get('source') != {'root': 'OwnerPlayer', 'type': 'Root'}:
                    continue
                grants.append({'card_id': card_id, 'card_name': card_names[card_id], 'event': rule.event,
                               'count_expression': args.get('count'), 'tier_expression': args.get('tier'),
                               'conditions': [{'type': name, 'parameters': params} for name, params in rule.conditions],
                               'source_buff_id': buff_id})
    return grants


def build_outfit(row, profile, rules, skills, card_names, exporter):
    outfit_id = row['id']
    name_key = f'CLIENT_CFG_OUTFIT_NAME_{outfit_id}'
    desc_key = f'CLIENT_CFG_OUTFIT_DESCRIPTION_{outfit_id}'
    start = {'skill_id': row['skill_id'], 'initial_tier': profile['initial_tier'], 'max_tier': profile['max_tier']}
    stages = []
    for number, stage in enumerate([start, *profile['followup_stages']], 1):
        definition = skills[stage['skill_id']]
        stages.append(stage | {'stage': number, 'skill_name': exporter.languages[definition['name_key']],
                               'initial_tier_name': TIER_NAMES[stage['initial_tier']],
                               'rule_keys': [key for key in profile['rule_keys'] if (rules[key]['replacement_stage'] or 1) == number],
                               'card_grants': card_grants(exporter, definition, card_names)})
    return {'id': outfit_id, 'name_key': name_key, 'name': exporter.languages.get(name_key, row['name']),
            'description_key': desc_key, 'description': exporter.languages.get(desc_key, row['description']),
            'sort_order': row['sort_order'], 'tag_keys': row['tag_keys'],
            'tags': [exporter.languages.get(key, key) for key in row['tag_keys']],
            'icon': row['image'], 'battle_prefab': row['prefab'],
            'profile_key': profile['record_key'], 'content_revision': profile['content_revision'], 'skill_stages': stages}


def build(root, game_version, source_date):
    source = root / 'source/heroes'
    client = root / 'source/client'
    exporter = Exporter(client)

    def table(name, specification):
        return load_records(name, lambda reader: fields(reader, specification), source)

    groups = unique_index(table('tbhero', 'id:i source_name:s icon:s source_description:s initial_hp:i portrait:s '
                                          'hero_tag:s sort_order:i enabled:b default_outfits:I faction_record_id:i color:s'), 'id')
    factions = unique_index(table('tb_hero_faction', 'id:i name:s sort_order:i enabled:b'), 'id')
    characters = table('tb_hero_character', 'id:i faction_id:i outfit_ids:I')
    outfits = table('tb_outfit', 'id:i faction_id:i category_id:i category_name:s category_type:s category_sort:i '
                                'category_enabled:b batch:b name:s image:s description:s effect:s audio:s sort_order:i '
                                'extra:s prefab:s skill_id:i tag_keys:S')
    selectable = {row['id']: row for row in outfits if row['category_type'] == 'HERO_SKIN' and row['category_enabled']
                  and groups[row['faction_id']]['enabled'] and factions[groups[row['faction_id']]['faction_record_id']]['enabled']}
    profiles = unique_index([row for row in load_records('tb_hero_skill_profile', profile_row, source) if row['enabled']], 'outfit_id')
    rules = unique_index(load_records('tb_hero_skill_event_rule', rule_row, source), 'record_key')
    skills = unique_index(load_records('tbskill', skill, root / 'source/monsters'), 'id')
    card_names = {row['id']: exporter.languages[row['name_key']] for row in load_records('tbcard', card, client)}
    roster = []
    for row in characters:
        ids = [outfit_id for outfit_id in row['outfit_ids'] if outfit_id in selectable]
        if not ids:
            continue
        group = groups[row['faction_id']]
        variants = [build_outfit(selectable[outfit_id], profiles[outfit_id], rules, skills, card_names, exporter) for outfit_id in ids]
        roster.append({'id': row['id'], 'name': variants[0]['name'], 'faction_id': group['id'],
                       'faction': exporter.languages[f"CLIENT_FACTION_NAME_{group['id']}"],
                       'initial_hp': group['initial_hp'], 'outfits': variants})
    if {outfit['id'] for hero in roster for outfit in hero['outfits']} != selectable.keys():
        raise ValueError('角色表和备战界面的启用形象不一致。')
    roster.sort(key=lambda row: (groups[row['faction_id']]['sort_order'], row['outfits'][0]['sort_order'], row['id']))
    faction_rows = []
    overrides = load_records('tbherolevelupoverride', level_override, source)
    for key in sorted({row['faction_id'] for row in roster}):
        group = groups[key]
        faction_rows.append({'id': key, 'name': exporter.languages[f'CLIENT_FACTION_NAME_{key}'],
                             'source_name': group['source_name'], 'hero_tag': group['hero_tag'],
                             'default_outfit_ids': group['default_outfits'],
                             'levelup_overrides': [row for row in overrides if row['hero_tag'] == group['hero_tag']]})
    source_files = [*sorted(source.glob('*.bytes')), root / 'source/monsters/tbskill.bytes',
                    *(client / name for name in ('tbcard.bytes', 'tbcomp.bytes', 'tbbufflogic.bytes', 'tblang.bytes',
                                                 'types.txt', 'buff_logic.bin.bytes'))]
    return {'schema_version': 1, 'game': '万象奇局', 'game_version': game_version, 'source_date': source_date,
            'counts': {'characters': len(roster), 'outfits': len(selectable),
                       'skill_stages': sum(len(outfit['skill_stages']) for row in roster for outfit in row['outfits'])},
            'factions': faction_rows, 'characters': roster, 'event_rules': list(rules.values()),
            'source_hashes': {path.relative_to(root / 'source').as_posix(): file_hash(path) for path in source_files}}


def validate_heroes(root, catalog, card_facts, skills, verify_source):
    from validate import check

    check(catalog['game_version'] == card_facts['game_version'] == skills['game_version'], 'hero catalog version mismatch')
    check(catalog['schema_version'] == 1, 'unsupported hero catalog schema')
    characters = unique_index(catalog['characters'], 'id')
    factions = unique_index(catalog['factions'], 'id')
    card_factions = unique_index(card_facts['factions'], 'id')
    rules = unique_index(catalog['event_rules'], 'record_key')
    powers = unique_index(skills['skills'], 'id')
    cards = unique_index(card_facts['cards'], 'id')
    selected_outfits = [x for row in characters.values() for x in row['outfits']]
    unique_index(selected_outfits, 'id')
    stages = 0
    for row in characters.values():
        faction_id = row['faction_id']
        check(row['faction'] == factions[faction_id]['name'] == card_factions[faction_id]['name'], 'hero faction mismatch')
        for outfit in row['outfits']:
            check(bool(outfit['skill_stages']), 'character has no primary skill')
            for stage in outfit['skill_stages']:
                power = powers[stage['skill_id']]
                check(stage['skill_name'] == power['name'], 'hero skill name mismatch')
                tiers = {tier['tier'] for tier in power['tiers']}
                check(stage['initial_tier'] <= stage['max_tier'] and set(range(stage['initial_tier'], stage['max_tier'] + 1)) <= tiers,
                      'hero skill tier missing')
                check(bool(stage['rule_keys']) and all((rules[key]['replacement_stage'] or 1) == stage['stage']
                                                       for key in stage['rule_keys']), 'hero skill event rule mismatch')
                for grant in stage['card_grants']:
                    check(cards[grant['card_id']]['name'] == grant['card_name'], 'hero card grant reference mismatch')
                stages += 1
    report = {'characters': len(characters), 'outfits': len(selected_outfits), 'skill_stages': stages}
    check(catalog['counts'] == report, 'hero catalog counts mismatch')
    report['characters_by_faction'] = dict(Counter(row['faction'] for row in characters.values()))
    if verify_source:
        check(catalog == build(root, catalog['game_version'], catalog['source_date']), 'hero catalog differs from archived tables')
        report['source_regeneration'] = 'matched'
    return report


def main():
    parser = argparse.ArgumentParser(description='生成开局角色图鉴')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--version', default='2.10-27')
    parser.add_argument('--source-date', default='2026-12-04')
    args = parser.parse_args()
    result = build(args.root, args.version, args.source_date)
    write_json((args.output or args.root) / HERO_CATALOG, result)
    print(result['counts'])


if __name__ == '__main__':
    main()
