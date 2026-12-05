"""Validate skill catalog completeness, faction membership and tier effects."""

from card_effects import TIER_NAMES, TOKEN, unique_index
from card_tables import SWORD_FACTION_ID
from export_skills import CATALOG_FILE, build, count_view
from kb_paths import data_file
from query import read_json


def validate_skills(root, game_version, verify_source):
    from validate import check, schema_check

    catalog = read_json(data_file(root, CATALOG_FILE))
    schema = read_json(root / 'schemas/skills.schema.json')
    schema_check(catalog, schema, schema)
    check(catalog['game_version'] == game_version, 'skill game version mismatch')
    check(catalog['counts'] == count_view(catalog['skills']), 'skill counts mismatch')
    rows = unique_index(catalog['skills'], 'id')
    factions = unique_index(catalog['factions'], 'id')
    check(factions.keys() == {faction for row in rows.values() for faction in row['faction_ids']}, 'missing faction')
    for faction_id, faction in factions.items():
        members = [row for row in rows.values() if faction_id in row['faction_ids']]
        check(faction['visible_skill_ids'] == [row['id'] for row in members if row['atlas_visible']], 'visible index mismatch')
        check(faction['hidden_skill_ids'] == [row['id'] for row in members if not row['atlas_visible']], 'hidden index mismatch')
    for row in rows.values():
        name, minimum = row['name'], row['minimum_tier']
        check(row['minimum_tier_name'] == TIER_NAMES[minimum], f'{name}: wrong minimum tier name')
        check([level['tier'] for level in row['tiers']] == list(range(minimum, len(TIER_NAMES))), f'{name}: missing base tiers')
        for tier in row['tiers']:
            check(tier['tier_name'] == TIER_NAMES[tier['tier']], f'{name}: wrong tier name')
            for effect in tier['effects']:
                check(not effect.get('unresolved_tokens') and not TOKEN.search(effect['text']), f'{name}: unresolved effect token')
                check('source_buff_id' not in effect or effect['source_buff_id'] in row['source_buff_ids'], f'{name}: invalid buff ID')
        for value in row.get('additional_tier_values', []):
            check(value['buff_id'] in row['source_buff_ids'], f'{name}: invalid additional-tier buff ID')
    sword = factions.get(SWORD_FACTION_ID, {'visible_skill_ids': [], 'hidden_skill_ids': []})
    report = {'catalog': catalog['counts'], 'sword_atlas': count_view([rows[key] for key in sword['visible_skill_ids']]),
              'sword_hidden_skills': len(sword['hidden_skill_ids']),
              'skills_with_additional_tier_values': sum('additional_tier_values' in row for row in rows.values())}
    if verify_source:
        regenerated = build(root, catalog['game_version'], catalog['source_date'])
        check(catalog == regenerated, 'skill catalog differs from the client tables')
        report['source_regeneration'] = 'matched'
    return report
