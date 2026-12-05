from collections import defaultdict

from card_effects import SIZES, TIER_NAMES, unique_index
from card_tables import SWORD_FACTION_ID
from export_monsters import MONSTER_FILE, QUALITY_NAMES, build
from kb_paths import ALL_SKILLS, data_file
from query import read_json


def validate_encounters(root, card_facts, verify_source):
    # Import here because the main validator also calls this function.
    from validate import check, schema_check

    atlas = read_json(data_file(root, MONSTER_FILE))
    powers = read_json(data_file(root, ALL_SKILLS))
    schema = read_json(root / 'schemas/monsters.schema.json')
    schema_check(atlas, schema, schema)
    check(atlas['game_version'] == powers['game_version'] == card_facts['game_version'], 'monster, card or skill game version mismatch')
    check(all(atlas['source_hashes'].get(key) == digest for key, digest in powers['source_hashes'].items()),
          'monster and skill snapshots differ')
    card_index = unique_index(card_facts['cards'], 'id')
    skill_index = unique_index(powers['skills'], 'id')
    skill_variants = {(power['id'], tier['tier']): tier for power in skill_index.values() for tier in power['tiers']}
    day_index = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(lambda: {'records': 0, 'atlas_flagged': 0})
    seen = set()
    used = set()
    for row in atlas['monsters']:
        mode, key = row['config_set'], row['id']
        label = f'{mode}/{key}'
        check((mode, key) not in seen, f'{label}: duplicate monster ID within source table')
        seen.add((mode, key))
        totals[mode]['records'] += 1
        totals[mode]['atlas_flagged'] += row['atlas_visible']
        if row['atlas_visible'] and row['day'] > 0:
            day_index[mode][str(row['day'])].append(key)
        check(QUALITY_NAMES[row['quality']] == row['quality_name'], f'{label}: quality name mismatch')
        for reward in ('gold', 'experience'):
            check(row['rewards'][reward] == len(row['reward_marks'][reward]), f'{label}: {reward} count mismatch')
        occupied = sum(card['slots'] for card in row['deck'])
        check(occupied == row['preview_occupied_slots'], f'{label}: deck volume mismatch')
        slot = (10 - occupied) // 2 + 1
        for order, card in enumerate(row['deck'], 1):
            check(card['order'] == order and card['preview_slot_start'] == slot, f'{label}: lineup display order mismatch')
            check(SIZES[card['slots']] == card['size'] and TIER_NAMES[card['tier']] == card['tier_name'], f'{label}: card size or tier mismatch')
            check((card['refinement_id'] == 0) == (card['refinement'] is None), f'{label}: refinement mismatch')
            known = card_index.get(card['card_id'])
            check(known is not None and known['faction_id'] == card['faction_id'], f'{label}: missing catalog card or wrong faction')
            check(card['sword_kb_reference'] == (known['faction_id'] == SWORD_FACTION_ID), f'{label}: wrong sword faction marker')
            tiers = {tier['tier']: tier for tier in known['tiers']}
            check(card['name'] == known['name'] and card['tier'] in tiers, f'{label}: mismatched catalog card')
            if card['refinement']:
                check(card['refinement'] in tiers[card['tier']]['refinements'], f'{label}: unknown catalog card refinement')
            slot += card['slots']
        for order, skill in enumerate(row['skills'], 1):
            key = skill['skill_id'], skill['tier']
            check(skill['order'] == order and key in skill_variants, f'{label}: malformed skill reference')
            check(skill_index[skill['skill_id']]['name'] == skill['name'] and skill_variants[key]['tier_name'] == skill['tier_name'],
                  f'{label}: wrong skill name or tier label')
            used.add(key)
    check(dict(totals) == atlas['counts'], 'monster count mismatch')
    check(dict(day_index) == atlas['day_index'], 'day index should contain every flagged record once in dataset order')
    validated = {'counts': atlas['counts'], 'atlas_days': sorted(int(i) for i in day_index['atlas']),
                 'deck_entries': sum(len(r['deck']) for r in atlas['monsters']),
                 'skill_references': sum(len(r['skills']) for r in atlas['monsters']),
                 'referenced_skills': len({skill_id for skill_id, _ in used}), 'referenced_skill_tiers': len(used),
                 'full_client_skill_table_count': len(skill_index),
                 'skill_lines_with_unresolved_tokens': sum(bool(row.get('unresolved_tokens')) for key in used for row in skill_variants[key]['effects'])}
    if verify_source:
        check(build(root, atlas['game_version'], atlas['source_date']) == atlas, 'monster output differs from client source regeneration')
        validated['source_regeneration'] = 'matched'
    return validated
