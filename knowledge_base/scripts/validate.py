"""Validate the release and optionally reproduce it from the local source snapshot."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
import re

from card_effects import SIZES, TIER_NAMES, TICKS_PER_SECOND, unique_index
from card_tables import SWORD_FACTION_ID
from kb_paths import ALL_CARDS, ALL_CARD_INDEX, ALL_SKILLS, CHANCE_ATLAS, HERO_CATALOG, MONSTER_ATLAS, ROOT, data_file
from query import read_json
from semantics import build_index


class InvalidData(ValueError):
    pass


def check(condition, message):
    if not condition:
        raise InvalidData(message)


def json_type(value, expected):
    if expected == 'number':
        return type(value) in (int, float) and math.isfinite(value)
    return type(value) is {'integer': int, 'object': dict, 'array': list, 'string': str,
                           'boolean': bool, 'null': type(None)}[expected]


def schema_check(value, schema, root, location='$'):
    """Evaluate the keywords used by the shipped Draft 2020-12 schema."""
    if '$ref' in schema:
        ref = schema['$ref']
        check(ref.startswith('#/$defs/'), f'{location}: unsupported schema reference {ref}')
        schema_check(value, root['$defs'][ref.split('/')[-1]], root, location)
        return
    expected = schema.get('type', [])
    if isinstance(expected, str):
        expected = [expected]
    check(not expected or any(json_type(value, name) for name in expected), f'{location}: type must be {expected}')
    if 'const' in schema:
        check(value == schema['const'] and type(value) is type(schema['const']), f'{location}: incorrect constant')
    if 'enum' in schema:
        check(value in schema['enum'], f'{location}: value outside enum')
    if type(value) in (int, float):
        check(math.isfinite(value) and schema.get('minimum', -math.inf) <= value <= schema.get('maximum', math.inf),
              f'{location}: invalid number range')
    if isinstance(value, str):
        check(len(value) >= schema.get('minLength', 0), f'{location}: empty string')
        check('pattern' not in schema or re.search(schema['pattern'], value), f'{location}: invalid text pattern')
    if isinstance(value, list):
        check(schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', math.inf), f'{location}: incorrect array length')
        for index, element in enumerate(value):
            if 'items' in schema:
                schema_check(element, schema['items'], root, f'{location}[{index}]')
    if isinstance(value, dict):
        properties = schema.get('properties', {})
        check(set(schema.get('required', [])) <= value.keys(), f'{location}: required keys absent')
        for key, element in value.items():
            loc = f'{location}.{key}'
            if 'propertyNames' in schema:
                schema_check(key, schema['propertyNames'], root, loc)
            rule = properties.get(key, schema.get('additionalProperties', True))
            check(rule is not False, f'{loc}: unexpected property')
            if rule is not True:
                schema_check(element, rule, root, loc)


def counts(document):
    tiers = [t for c in document['cards'] for t in c['tiers']]
    refs = [r for t in tiers for r in t['refinements'].values()]
    return {'cards': len(document['cards']), 'atlas_cards': sum(c['atlas_visible'] for c in document['cards']),
            'tiers': len(tiers), 'refinements': len(refs),
            'tiers_with_dynamic_stats': sum(bool(t.get('dynamic_stats')) for t in tiers),
            'refinements_with_modified_stats': sum(bool(r.get('modified_stats')) for r in refs),
            'refinements_with_modified_dynamic_stats': sum(bool(r.get('modified_dynamic_stats')) for r in refs),
            'refinements_with_changed_base_lines': sum(bool(r.get('base_effect_changes')) for r in refs),
            'refinements_with_affected_base_effects': sum(bool(r.get('base_effect_impacts')) for r in refs),
            'refinements_with_parameter_modifiers': sum(bool(r.get('effect_modifiers')) for r in refs),
            'unresolved_parameter_operations': sum(m['status'] == 'text_only' for r in refs for m in r.get('effect_modifiers', [])),
            'tier_text_only_attribute_rules': sum(r['status'] == 'text_only' for t in tiers for r in t.get('attribute_rules', [])),
            'refinement_text_only_attribute_rules': sum(a['status'] == 'text_only' for r in refs for a in r.get('attribute_rules', [])),
            'tiers_with_unresolved_effect_text': sum('〔数值待核实〕' in str(t['effects']) for t in tiers),
            'refinements_with_unresolved_effect_text': sum('〔数值待核实〕' in str(r['effects']) for r in refs)}


def check_math(rule, label):
    if rule['status'] == 'text_only':
        check(bool(rule.get('reason')), f'{label}: missing reason for coverage gap')
    if rule['status'] != 'static':
        check('result' not in rule, f'{label}: runtime rule incorrectly given a static value')
        return
    check(not rule['conditional'] and rule['event'] == 'Passive', f'{label}: static value has a trigger or condition')
    value = rule['operand']
    if rule['mode'] in ('Add', 'Contribution'):
        value += rule['input']
    elif rule['mode'] == 'Multiply':
        value *= rule['input']
    else:
        check(rule['mode'] == 'Set', f'{label}: static result could not be recalculated')
    if rule['client_attribute'] == 'Cooldown':
        value /= TICKS_PER_SECOND
    check(math.isclose(rule['result'], value, rel_tol=1e-8, abs_tol=1e-6), f'{label}: static result does not match operands')


def effect_line_counts(effects):
    return {k: len(v) for k, v in effects.items()}


def validate_release(facts, index, schema, baseline=None, exporter=None):
    schema_check(facts, schema, schema)
    cards = unique_index(facts['cards'], 'id')
    by_faction = unique_index(facts['factions'], 'id')
    totals = Counter(row['faction_id'] for row in cards.values())
    visible = Counter(row['faction_id'] for row in cards.values() if row['atlas_visible'])
    check(by_faction.keys() == totals.keys(), 'card catalog faction list mismatch')
    for key, group in by_faction.items():
        check((group['card_count'], group['atlas_flagged_count']) == (totals[key], visible[key]), 'card faction counts mismatch')
    check(facts['card_count'] == len(cards), 'card_count mismatch')
    check(facts['atlas_card_count'] == sum(c['atlas_visible'] for c in cards.values()), 'atlas_card_count mismatch')
    check(all(index[k] == facts[k] for k in ('schema_version', 'game_version')), 'index version mismatch')
    check(index['index_version'] == 1, 'unsupported semantic index version')
    expected = {}
    for key, card in cards.items():
        check(SIZES[card['slots']] == card['size'] and card['size'] in card['types'], f'{key}: size and slots differ')
        anchor = card['effect_sources']
        check(all(str(x) in facts['effect_templates'] for x in anchor['base'] + list(anchor['refinements'].values())),
              f'{key}: source template key missing')
        tiers = unique_index(card['tiers'], 'tier')
        check(set(tiers) == set(range(card['minimum_tier'], 5)), f'{key}: tier set does not match minimum_tier')
        for tier_id, tier in tiers.items():
            label = f'{key}/{tier_id}'
            check(tier['tier_name'] == TIER_NAMES[tier_id], f'{label}: tier name mismatch')
            check(set(tier['refinements']) == set(anchor['refinements']), f'{label}: refinement-source mismatch')
            expected[key, tier_id, None] = (set(anchor['base']), tier['effects'])
            for rule in tier.get('attribute_rules', []):
                check(rule['source_buff_id'] in anchor['base'], f'{label}: unknown base attribute rule source')
                check_math(rule, label)
            for name, refinement in tier['refinements'].items():
                refinement_label = f'{label}/{name}'
                buff_id = anchor['refinements'][name]
                expected[key, tier_id, name] = ({buff_id}, refinement['effects'])
                static = refinement.get('modified_stats', {})
                dynamic = refinement.get('modified_dynamic_stats', {})
                check(not (static.keys() & (dynamic.keys() | tier.get('dynamic_stats', {}).keys())),
                      f'{refinement_label}: dynamic attribute classified as a static final value')
                for rule in refinement.get('attribute_rules', []):
                    check(rule['source_buff_id'] == buff_id, f'{refinement_label}: wrong attribute rule source')
                    check_math(rule, refinement_label)
                for name, value in static.items():
                    options = [r for r in refinement.get('attribute_rules', []) if r['attribute'] == name and r['status'] == 'static']
                    check(not options or any(r['result'] == value for r in options), f'{refinement_label}: {name} disagrees with its rule')
                    check(tier['stats'].get(name) != value, f'{refinement_label}: unchanged value in modified_stats')
                for mod in refinement.get('effect_modifiers', []):
                    check(mod['source_buff_id'] == buff_id, f'{refinement_label}: wrong modifier source')
                    if mod['status'] == 'resolved_parameter':
                        check(mod['target_buff_id'] in anchor['base'], f'{refinement_label}: modifier reference missing')
                    else:
                        check(bool(mod.get('reason')), f'{refinement_label}: missing modifier coverage reason')
                rewritten = refinement.get('modified_base_effects', {})
                if rewritten:
                    check(effect_line_counts(rewritten) == effect_line_counts(tier['effects']), f'{refinement_label}: lost a base line')
                    actual = Counter((group, a, b) for group, lines in tier['effects'].items()
                                     for a, b in zip(lines, rewritten[group], strict=True) if a != b)
                    changes = Counter((r['group'], r['before'], r['after']) for r in refinement['base_effect_changes'])
                    check(actual == changes, f'{refinement_label}: changed base line audit mismatch')
    seen = set()
    for entry in index['entries']:
        key = (entry['card_id'], entry['tier'], entry['refinement'])
        check(key in expected and key not in seen, f'{key}: duplicate or invalid semantic index key')
        seen.add(key)
        allowed_ids, texts = expected[key]
        for rule in entry['rules']:
            if rule['basis'] == 'client_component':
                check(entry['refinement'] is None and not rule['sources'], f'{key}: invalid component origin')
                continue
            check(rule['basis'] == 'client_rule' and rule['source_buff_id'] in allowed_ids, f'{key}: invalid rule source')
            check((rule['origin'] == 'base') == (entry['refinement'] is None), f'{key}: mismatched effect origin')
            for col in ('produces', 'responds_to'):
                check(set(rule.get(col, [])) <= set(index['vocabulary'][col]), f'{key}: invalid {col} tag')
            for source in rule['sources']:
                template = facts['effect_templates'][str(rule['source_buff_id'])]
                check(any(t['text_key'] == source['text_key'] and t['display'] == source['group'] for t in template), f'{key}: invalid text key')
                group = texts.get(source['group'], [])
                check(0 <= source['line'] < len(group) and group[source['line']] == source['text'], f'{key}: invalid line reference')
    check(seen == set(expected), 'semantic index missing tier or refinement configurations')
    report = {'after': counts(facts), 'indexed_variants': len(seen),
              'semantic_rules': sum(len(e['rules']) for e in index['entries']),
              'semantic_rules_with_unmapped_actions': sum(bool(r.get('unmapped')) for e in index['entries'] for r in e['rules']),
              'variants_without_indexed_rules': sum(not e['rules'] for e in index['entries'])}
    if baseline and baseline['game_version'] == facts['game_version']:
        originals = unique_index(baseline['cards'], 'id')
        sword_cards = {key: card for key, card in cards.items() if card['faction_id'] == SWORD_FACTION_ID}
        check(sword_cards.keys() == originals.keys(), 'same-version sword card IDs changed')
        changes = {'base_effect_configs': 0, 'refinement_effect_configs': 0}
        for key, card in sword_cards.items():
            old = originals[key]
            check(all(old[k] == card[k] for k in ('name', 'atlas_visible', 'types', 'minimum_tier', 'keywords')), f'{key}: original card metadata changed')
            for before, after in zip(old['tiers'], card['tiers'], strict=True):
                check(before['tier'] == after['tier'] and before['refinements'].keys() == after['refinements'].keys(), f'{key}: original variant keys changed')
                check(effect_line_counts(before['effects']) == effect_line_counts(after['effects']), f'{key}: base effect text lines lost')
                changes['base_effect_configs'] += before['effects'] != after['effects']
                for r, old_row in before['refinements'].items():
                    current = after['refinements'][r]
                    check(effect_line_counts(current['effects']) == effect_line_counts(old_row['effects']), f'{key}/{r}: refinement effect text lines lost')
                    changes['refinement_effect_configs'] += current['effects'] != old_row['effects']
        before = counts(baseline)
        after = counts({'cards': list(sword_cards.values())})
        check(all(before[k] == after[k] for k in ('cards', 'atlas_cards', 'tiers', 'refinements')), 'same-version sword configuration count mismatch')
        report['sword_baseline'] = {'before': before, 'after': after, 'changed_text_configs': changes}
    if exporter:
        regenerated = exporter.export(facts['game_version'], facts['source_date'])
        check(regenerated == facts, 'facts differ from regeneration from original client resources')
        check(build_index(exporter, regenerated) == index, 'semantic index differs from source regeneration')
        report['source_regeneration'] = 'matched'
        report['client_rule_definitions_decoded'] = len(facts['effect_templates'])
    return report


def main():
    parser = argparse.ArgumentParser(description='校验卡牌、奇兽、功法及其客户端来源')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--verify-source', action='store_true')
    args = parser.parse_args()
    root = args.root
    facts = read_json(data_file(root, ALL_CARDS))
    index = read_json(root / ALL_CARD_INDEX)
    schema = read_json(root / 'schemas/cards.schema.json')
    baseline_path = root / 'source/baseline/剑心卡牌.v1.json'
    baseline = read_json(baseline_path) if baseline_path.exists() else None
    from export_cards import CatalogExporter
    source = CatalogExporter(root / 'source/client') if args.verify_source else None
    catalog_report = validate_release(facts, index, schema, baseline, source)
    catalog_report['factions'] = facts['factions']
    result = {'card_catalog': catalog_report}
    if data_file(root, MONSTER_ATLAS).is_file():
        from validate_monsters import validate_encounters
        result['monsters_and_skills'] = validate_encounters(root, facts, args.verify_source)
    if data_file(root, ALL_SKILLS).is_file():
        from validate_skills import validate_skills
        result['skill_catalog'] = validate_skills(root, facts['game_version'], args.verify_source)
    if data_file(root, CHANCE_ATLAS).is_file():
        from validate_chances import validate_chances
        result['chances'] = validate_chances(root, facts['game_version'], args.verify_source)
    hero_path = data_file(root, HERO_CATALOG)
    if hero_path.is_file():
        from export_heroes import validate_heroes
        skill_catalog = read_json(data_file(root, ALL_SKILLS))
        result['heroes'] = validate_heroes(root, read_json(hero_path), facts, skill_catalog, args.verify_source)
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
