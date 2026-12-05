"""Build the complete client skill catalog with faction and tier data."""

import argparse
from pathlib import Path

from card_effects import (DISPLAY_NAMES, TICKS_PER_SECOND, TIER_NAMES, TOKEN, Exporter, Formula, calculate,
                          file_hash, format_number, unique_index, write_json)
from card_tables import load_records
from effect_rules import expression
from kb_paths import ALL_SKILLS as CATALOG_FILE, ROOT
from monster_tables import skill


SOURCE_FILES = ('client/tblang.bytes', 'client/tbbufflogic.bytes', 'client/buff_logic.bin.bytes',
                'client/types.txt', 'monsters/tbskill.bytes')


def count_view(rows):
    return {'skills': len(rows), 'tiers': sum(len(row['tiers']) for row in rows)}


def extra_tier_values(exporter, row):
    """Keep explicit values above the four base tiers without inferring mode availability."""
    values = []
    for buff_id in row['buffs']:
        for field, expression in sorted(exporter.values(buff_id).items()):
            if expression.get('type') != 'LevelValue':
                continue
            level = expression.get('params', expression)
            if level.get('levelSource') != 'Carrier' or level.get('indexMode') != 'RelativeToCardMinLevel':
                continue
            for tier, value in enumerate(level['values'], row['minimum_tier']):
                if tier >= len(TIER_NAMES):
                    values.append({'buff_id': buff_id, 'value_key': field, 'tier': tier, 'value': value})
    return values


def project_skill_line(exporter, template, buff_id, offset, skill_buff_ids=()):
    bindings = {}
    unknown = []

    def fill(match):
        token = match[1]
        if token.startswith('Etype='):
            return exporter.localized_types([int(token.split('=', 1)[1])])[0]
        expr = None
        value_source = buff_id
        if token.startswith('buffValue.'):
            ref = token[10:]
            if value_source is None or ref not in exporter.values(value_source):
                candidates = [source for source in skill_buff_ids if ref in exporter.values(source)]
                value_source = candidates[0] if len(candidates) == 1 else None
            if value_source is not None:
                expr = {'type': 'ValueRef', 'ref': ref}
        elif buff_id is not None:
            # Legacy skill templates display an attribute token. Bind it only when the
            # corresponding ModifyAttribute operations reference one and the same expression.
            candidates = [expression(args) for rule in exporter.rules(buff_id) for action, args in rule.actions
                          if action == 'ModifyAttribute' and args.get('attribute') == token and expression(args)]
            if candidates and all(candidate == candidates[0] for candidate in candidates):
                expr = candidates[0]
                bindings[token] = expr.get('ref', expr['type'])
        if expr is None:
            unknown.append(token)
            return match[0]
        try:
            value = exporter.resolve(expr, value_source, {}, offset)
        except (KeyError, ValueError, TypeError, AssertionError, ZeroDivisionError):
            unknown.append(token)
            return match[0]
        if template[match.end():].startswith('秒'):
            value = calculate('Divide', value, TICKS_PER_SECOND)
            if not isinstance(value, Formula) and any(term in template for term in ('延长', '缩短', '减少')):
                value = abs(value)
        return f'（{value.text}）' if isinstance(value, Formula) else format_number(value)

    result = {'text': TOKEN.sub(fill, template), 'original_template': template}
    if bindings:
        result['legacy_token_bindings'] = bindings
    if unknown:
        result['unresolved_tokens'] = sorted(set(unknown))
    return result


def skill_config(exporter, row, tier):
    variants = []
    offset = tier - row['minimum_tier']
    for buff_id in row['buffs']:
        for display, key in exporter.buffs[buff_id]['displays']:
            if display in (4, 5):
                item = project_skill_line(exporter, exporter.languages[key], buff_id, offset, row['buffs'])
                variants.append(item | {'kind': DISPLAY_NAMES[display], 'text_key': key, 'source_buff_id': buff_id})
    if not variants and row['description_key']:
        key = row['description_key']
        item = project_skill_line(exporter, exporter.languages[key], None, offset, row['buffs'])
        variants.append(item | {'kind': 'description', 'text_key': key})
    return {'tier': tier, 'tier_name': TIER_NAMES[tier], 'effects': variants}


def build(root, version, source_date):
    source = root / 'source'
    exporter = Exporter(source / 'client')
    definitions = unique_index(load_records('tbskill', skill, source / 'monsters'), 'id')
    skills = []
    for skill_id, row in sorted(definitions.items()):
        minimum = row['minimum_tier']
        if not 1 <= minimum < len(TIER_NAMES):
            raise ValueError(f'功法 {skill_id} 的起始阶位不在已确认的基础阶位范围内。')
        record = {
            'id': skill_id, 'name': exporter.languages[row['name_key']], 'name_key': row['name_key'],
            'faction_ids': row['hero_ids'], 'atlas_visible': row['atlas_visible'],
            'minimum_tier': minimum, 'minimum_tier_name': TIER_NAMES[minimum],
            'atlas_price_gold': 5 << (minimum - 1), 'icon': row['icon'],
            'tags': [{'id': tag, 'code': exporter.enums['ETag'][tag]} for tag in row['tags']],
            'description_key': row['description_key'],
            'description_template': exporter.languages[row['description_key']],
            'source_buff_ids': row['buffs'],
            'tiers': [skill_config(exporter, row, tier) for tier in range(minimum, len(TIER_NAMES))],
        }
        extra = extra_tier_values(exporter, row)
        if extra:
            record['additional_tier_values'] = extra
        skills.append(record)
    factions = []
    for faction_id in sorted({faction for row in skills for faction in row['faction_ids']}):
        members = [row for row in skills if faction_id in row['faction_ids']]
        name_key = f'CLIENT_FACTION_NAME_{faction_id}'
        factions.append({'id': faction_id, 'name': exporter.languages.get(name_key),
                         'visible_skill_ids': [row['id'] for row in members if row['atlas_visible']],
                         'hidden_skill_ids': [row['id'] for row in members if not row['atlas_visible']]})
    return {'schema_version': 1, 'game': '万象奇局', 'game_version': version, 'source_date': source_date,
            'scope': 'client_skill_table', 'counts': count_view(skills), 'factions': factions,
            'source_hashes': {name: file_hash(source / name) for name in SOURCE_FILES}, 'skills': skills}


def main():
    parser = argparse.ArgumentParser(description='生成全量功法图鉴')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--version', default='2.10-27')
    parser.add_argument('--source-date', default='2026-12-04')
    args = parser.parse_args()
    catalog = build(args.root, args.version, args.source_date)
    destination = args.output or args.root
    write_json(destination / CATALOG_FILE, catalog)
    print(f"skills={catalog['counts']['skills']} tiers={catalog['counts']['tiers']}")


if __name__ == '__main__':
    main()
