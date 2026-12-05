"""Local read-only queries. Run `python scripts/query.py --help`."""

import argparse
import json
import math
import operator
import sys
from pathlib import Path

from card_tables import SWORD_FACTION_ID
from kb_paths import ALL_CARDS, ALL_CARD_INDEX, ALL_SKILLS, HERO_CATALOG, LEGACY_SWORD_CARDS, LEGACY_SWORD_INDEX, ROOT, data_file

TIERS = {'低阶': 1, '中阶': 2, '高阶': 3, '神阶': 4}
KEY_STATS = ('cooldown_seconds', 'multicast', 'crit_chance_percent', 'lingyun_capacity',
             'attack', 'buy_price_gold', 'sell_value_gold')
COMPARISONS = {'eq': operator.eq, 'lt': operator.lt, 'le': operator.le,
               'gt': operator.gt, 'ge': operator.ge}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def tier_number(value):
    if value in TIERS:
        return TIERS[value]
    if value in ('1', '2', '3', '4'):
        return int(value)
    raise argparse.ArgumentTypeError('阶位须为 1–4 或低阶、中阶、高阶、神阶')


def limit_number(value):
    if value.isdecimal() and int(value) > 0:
        return int(value)
    raise argparse.ArgumentTypeError('limit 必须是正整数')


def identify(cards, token):
    matches = [card for card in cards if card['name'] == token or str(card['id']) == token]
    if len(matches) > 1:
        ids = '、'.join(str(card['id']) for card in matches)
        raise ValueError(f'卡名 {token!r} 对应多个客户端 ID（{ids}），请指定卡牌 ID 或道统。')
    if not matches:
        raise ValueError(f'找不到卡牌 {token!r}，请核对名称、卡牌 ID 或道统。')
    return matches[0]


def identity(card):
    keys = ('id', 'name', 'atlas_visible', 'size', 'slots', 'types', 'minimum_tier', 'faction_id')
    return {key: card[key] for key in keys if key in card}


def availability(tier):
    result = {}
    for stat in KEY_STATS:
        value = tier['stats'].get(stat)
        declared = stat in tier['component_stats']
        unresolved = any(rule['status'] == 'text_only' and rule['attribute'] == stat
                         for rule in tier.get('attribute_rules', []))
        if stat in tier.get('dynamic_stats', {}):
            status = 'dynamic_with_static_baseline' if value is not None else 'dynamic'
        elif unresolved:
            status = 'unresolved_rule_with_baseline' if value is not None else 'unresolved_rule'
        elif value is not None:
            status = 'explicit_zero' if value == 0 and declared else ('component' if declared else 'derived')
        elif stat == 'cooldown_seconds' and not declared:
            status = 'no_cooldown_component'
        else:
            status = 'unconfigured'
        result[stat] = {'status': status}
    return result


def tier_result(tier, refinement, detail):
    result = {key: tier[key] for key in ('tier', 'tier_name', 'stats', 'effects')}
    result['dynamic_stats'] = tier.get('dynamic_stats', {})
    statuses = availability(tier)
    result['attribute_status'] = statuses if detail else {k: v for k, v in statuses.items() if v['status'] != 'component'}
    if detail:
        result['component_stats'] = tier['component_stats']
        result['attribute_rules'] = tier.get('attribute_rules', [])
        result['available_refinements'] = list(tier['refinements'])
    if refinement:
        resolved = tier['refinements'].get(refinement)
        if resolved is None:
            raise ValueError(f"{tier['tier_name']}没有 {refinement!r} 的祭炼配置。")
        value = {'name': refinement, 'effect_text': resolved['effects'],
                 'added_operations': resolved['added_operations'],
                 'static_results': resolved.get('modified_stats', {}),
                 'dynamic_changes': resolved.get('modified_dynamic_stats', {}),
                 'changed_base_lines': resolved.get('base_effect_changes', []),
                 'affected_base_effects': resolved.get('base_effect_impacts', []),
                 'parameter_modifiers': resolved.get('effect_modifiers', [])}
        if detail:
            value['attribute_rules'] = resolved.get('attribute_rules', [])
        result['refinement'] = value
    return result


def card_result(cards, args):
    card = identify(cards, args.identifier)
    result = identity(card)
    if args.detail:
        result['keywords'] = card['keywords']
        result['effect_sources'] = card['effect_sources']
    if args.tier is None:
        result['available_tiers'] = [{k: t[k] for k in ('tier', 'tier_name')} for t in card['tiers']
                                     if args.refinement is None or args.refinement in t['refinements']]
        if args.refinement:
            result['requested_refinement'] = args.refinement
            if not result['available_tiers']:
                result['refinement_status'] = 'unavailable'
        return result
    tier = next((t for t in card['tiers'] if t['tier'] == args.tier), None)
    if tier is None:
        raise ValueError(f"{card['name']}可查询阶位为 {', '.join(t['tier_name'] for t in card['tiers'])}。")
    return result | {'config': tier_result(tier, args.refinement, args.detail)}


def matches_card(card, args):
    return (args.visibility == 'all' or card['atlas_visible'] == (args.visibility == 'visible'))


def matched_rules(rules, args):
    matches = []
    for rule in rules:
        if args.produces and args.produces not in rule.get('produces', []):
            continue
        if args.modifies and args.modifies not in rule.get('modifies_mechanisms', []):
            continue
        if args.responds_to and args.responds_to not in rule.get('responds_to', []):
            continue
        if args.provides and args.provides not in rule.get('resource_provides', []):
            continue
        if args.depends_on and args.depends_on not in rule.get('resource_dependencies', []):
            continue
        if args.trigger_type and args.trigger_type not in rule.get('trigger_types', []):
            continue
        if args.trigger_side and args.trigger_side not in rule.get('trigger_sides', []):
            continue
        if args.trigger_position and args.trigger_position not in rule.get('trigger_positions', []):
            continue
        if args.position and args.position not in rule.get('target_positions', []):
            continue
        if args.side and args.side not in rule.get('target_sides', []):
            continue
        reasons = []
        if args.target_type:
            target_types = rule.get('target_types', [])
            if args.target_type in target_types:
                reasons.append('客户端规则含指定目标类型')
            elif args.include_untyped_targets and not target_types and 'ally' in rule.get('target_sides', []):
                reasons.append('己方目标未限定此类型，实际适用性需看效果和目标条件')
            else:
                continue
        matches.append((rule, reasons))
    return matches


def selected_entries(index, card_id, tier, args):
    for entry in index.get((card_id, tier), []):
        name = entry['refinement']
        if args.refinement is not None:
            if name == args.refinement:
                yield entry
        elif name is None or args.include_refinements:
            yield entry


def stat_tests(args):
    tests = []
    for field, operation, value in args.stat:
        if operation not in COMPARISONS:
            raise ValueError('比较符须为 eq、lt、le、gt 或 ge。')
        n = float(value)
        if not math.isfinite(n):
            raise ValueError('比较值必须为有限数值。')
        tests.append((field, COMPARISONS[operation], n))
    for field, limit in [('cooldown_seconds', args.cooldown_max), ('buy_price_gold', args.price_max)]:
        if limit is not None:
            if not math.isfinite(limit):
                raise ValueError('比较值必须为有限数值。')
            tests.append((field, operator.le, limit))
    return tests


def rule_view(rule, detail, reasons):
    if detail:
        return rule | {'match_reasons': reasons}
    keys = ('origin', 'source_buff_id', 'produces', 'responds_to', 'target_types', 'trigger_types',
            'target_positions', 'resource_provides', 'resource_dependencies', 'sources', 'modifies', 'modifies_mechanisms')
    return {k: rule[k] for k in keys if k in rule} | {'match_reasons': reasons}


def summarize_matches(rows, limit):
    return {'matched_card_count': len(rows), 'returned_card_count': min(len(rows), limit),
            'truncated': len(rows) > limit, 'cards': rows[:limit]}


def has_semantic_terms(args):
    return any(getattr(args, key) for key in ('produces', 'modifies', 'responds_to', 'target_type', 'trigger_type',
                                            'provides', 'depends_on', 'position', 'side', 'trigger_side', 'trigger_position'))


def filter_cards(cards, index, args):
    tests = stat_tests(args)
    semantic = has_semantic_terms(args)
    found = []
    for card in cards:
        if (not matches_card(card, args) or not set(args.types) <= set(card['types'])
                or not set(args.keyword) <= set(card['keywords'])
                or (args.slots is not None and card['slots'] != args.slots)
                or (args.minimum_tier is not None and card['minimum_tier'] != args.minimum_tier)):
            continue
        hits = []
        for tier in card['tiers']:
            if args.tier is not None and tier['tier'] != args.tier:
                continue
            if args.has_refinement and args.has_refinement not in tier['refinements']:
                continue
            if any(key not in tier['stats'] or not compare(tier['stats'][key], n) for key, compare, n in tests):
                continue
            for entry in selected_entries(index, card['id'], tier['tier'], args):
                matches = matched_rules(entry['rules'], args) if semantic else []
                if semantic and not matches:
                    continue
                hit = {'tier': tier['tier'], 'tier_name': tier['tier_name'], 'refinement': entry['refinement']}
                if args.detail:
                    hit['config'] = tier_result(tier, entry['refinement'], True)
                elif tests:
                    hit['matched_static_stats'] = {key: tier['stats'][key] for key, _, _ in tests}
                if matches:
                    hit['matches'] = [rule_view(rule, args.detail, reasons) for rule, reasons in matches]
                hits.append(hit)
        if hits:
            found.append(identity(card) | {'hits': hits})
    return summarize_matches(found, args.limit) | {'numeric_scope': 'unrefined_static_baseline'}


def connection_reasons(seed, seed_rules, candidate, rule):
    produced = set(rule.get('produces', []))
    responses = set(rule.get('responds_to', []))
    targets = set(rule.get('target_types', []))
    types_match = not targets or bool(targets & set(seed['types']))
    ally = 'ally' in rule.get('target_sides', []) and types_match
    reasons = []
    for own in seed_rules:
        for tag in sorted(produced & {e.removesuffix('_applied') for e in own.get('responds_to', []) if e.endswith('_applied')}):
            trigger_types = set(own.get('trigger_types', []))
            shared_side = set(own.get('trigger_sides', [])) & set(rule.get('target_sides', []))
            if ((not own.get('trigger_sides') or shared_side)
                    and (not trigger_types or not targets or trigger_types & targets)):
                reasons.append(f"可触发目标卡的 {tag}_applied，核对目标类型与生效条件")
        for tag in sorted(set(own.get('produces', [])) & {e.removesuffix('_applied') for e in responses if e.endswith('_applied')}):
            reasons.append(f'候选卡响应目标卡可能产生的 {tag}_applied')
        match = set(candidate['types']) & set(own.get('condition_types', []))
        if match and 'ally' in own.get('condition_sides', []):
            position = '（满足相邻摆位时）' if 'adjacent' in own.get('condition_positions', []) else ''
            reasons.append(f"候选符合目标卡条件类型 {'、'.join(sorted(match))}{position}")
        if ally and 'lingyun_equipped' in own.get('resource_dependencies', []) and 'lingyun_reload' in produced:
            reasons.append('候选可提供灵蕴装填，核对目标和条件')
    if ally and 'cooldown_reduction' in produced:
        reasons.append('候选规则可缩短己方物品冷却，核对目标和位置')
    return list(dict.fromkeys(reasons))


def links(cards, index, args, reference_cards=None):
    if not args.card and not has_semantic_terms(args):
        raise ValueError('联动查询至少需要一个标签、目标条件或 --card。')
    seed = identify(reference_cards if reference_cards is not None else cards, args.card) if args.card else None
    seed_contexts = [entry for t in seed['tiers'] for entry in index[seed['id'], t['tier']]
                     if (args.seed_tier is None or t['tier'] == args.seed_tier) and entry['refinement'] == args.seed_refinement] if seed else []
    if seed and not seed_contexts:
        raise ValueError('目标卡不具备指定的阶位或祭炼。')
    rows = []
    for card in cards:
        if not matches_card(card, args) or (seed and seed['id'] == card['id']):
            continue
        hits = []
        for tier in card['tiers']:
            if args.tier is not None and tier['tier'] != args.tier:
                continue
            for entry in selected_entries(index, card['id'], tier['tier'], args):
                matches = []
                for rule, reasons in matched_rules(entry['rules'], args):
                    seed_hits = []
                    for context in seed_contexts:
                        reasons_for_tier = connection_reasons(seed, context['rules'], card, rule)
                        if reasons_for_tier:
                            seed_hits.append({'tier': context['tier'], 'refinement': context['refinement'],
                                              'reasons': reasons_for_tier})
                    if seed and not seed_hits:
                        continue
                    view = rule_view(rule, args.detail, reasons or ([] if seed else ['匹配指定语义条件']))
                    if seed_hits:
                        view['seed_matches'] = seed_hits
                    matches.append(view)
                if matches:
                    hits.append({'tier': tier['tier'], 'tier_name': tier['tier_name'],
                                 'refinement': entry['refinement'], 'matches': matches})
        if hits:
            rows.append(identity(card) | {'hits': hits})
    result = summarize_matches(rows, args.limit)
    if seed:
        result['seed'] = identity(seed)
    return result | {'match_kind': 'candidate', 'conditions_may_apply': True}


def diff(before, after):
    return {k: {'before': before.get(k), 'after': after.get(k)} for k in sorted(before.keys() | after.keys())
            if before.get(k) != after.get(k)}


def compare_cards(cards, args):
    selected = [identify(cards, name) for name in args.identifiers]
    expanded = []
    for card in selected:
        found = [t for t in card['tiers'] if not args.tier or t['tier'] in args.tier]
        for absent in sorted(set(args.tier) - {t['tier'] for t in found}):
            expanded.append(identity(card) | {'unavailable_tier': absent})
        for tier in found:
            row = identity(card) | {'config': tier_result(tier, args.refinement, args.detail)}
            if args.refinement:
                value = tier['refinements'][args.refinement]
                row['refinement_comparison'] = {
                    'static_diff': diff(tier['stats'], tier['stats'] | value.get('modified_stats', {})),
                    'dynamic_changes': value.get('modified_dynamic_stats', {}),
                    'modified_base_lines': value.get('base_effect_changes', []),
                    'refinement_description': value['effects'],
                    'added_operations': value['added_operations'],
                    'affected_base_effects': value.get('base_effect_impacts', []),
                    'parameter_modifiers': value.get('effect_modifiers', []),
                }
            expanded.append(row)
    total = len(expanded)
    expanded = expanded[:args.limit]
    configs = [r for r in expanded if 'config' in r]
    changes = []
    if configs:
        first = configs[0]
        for other in configs[1:]:
            a, b = first['config'], other['config']
            changes.append({'from': [first['name'], a['tier']], 'to': [other['name'], b['tier']],
                            'static_diff': diff(a['stats'], b['stats']),
                            'effect_diff': diff(a['effects'], b['effects']),
                            'dynamic_diff': diff(a['dynamic_stats'], b['dynamic_stats'])})
    return {'rows': expanded, 'total_rows': total, 'truncated': len(expanded) < total, 'comparisons_to_first': changes}


def common(parser, detail=True):
    parser.add_argument('--limit', type=limit_number, default=10)
    if detail:
        parser.add_argument('--detail', action='store_true')


def search_options(parser):
    common(parser)
    parser.add_argument('--tier', type=tier_number)
    parser.add_argument('--visibility', choices=['all', 'visible', 'hidden'], default='all')
    parser.add_argument('--refinement')
    parser.add_argument('--include-refinements', action='store_true')
    parser.add_argument('--produces')
    parser.add_argument('--modifies')
    parser.add_argument('--responds-to')
    parser.add_argument('--target-type')
    parser.add_argument('--trigger-type')
    parser.add_argument('--trigger-side', choices=['ally', 'enemy', 'self'])
    parser.add_argument('--trigger-position', choices=['adjacent', 'left', 'right'])
    parser.add_argument('--provides')
    parser.add_argument('--depends-on')
    parser.add_argument('--position', choices=['adjacent', 'left', 'right'])
    parser.add_argument('--side', choices=['ally', 'enemy', 'self'])
    parser.add_argument('--include-untyped-targets', action='store_true')


def make_parser():
    parser = argparse.ArgumentParser(description='万象奇局知识库，输出 UTF-8 JSON')
    parser.add_argument('--root', type=Path, default=ROOT)
    cmds = parser.add_subparsers(dest='command', required=True)
    one = cmds.add_parser('card', help='精确查名称或 ID')
    one.add_argument('identifier')
    one.add_argument('--tier', type=tier_number)
    one.add_argument('--refinement')
    one.add_argument('--detail', action='store_true')
    filt = cmds.add_parser('filter', help='按类型、静态数值、关键词、语义筛选')
    search_options(filt)
    filt.add_argument('--type', dest='types', action='append', default=[])
    filt.add_argument('--slots', type=int, choices=[1, 2, 3])
    filt.add_argument('--minimum-tier', type=tier_number)
    filt.add_argument('--keyword', action='append', default=[])
    filt.add_argument('--has-refinement')
    filt.add_argument('--cooldown-max', type=float)
    filt.add_argument('--price-max', type=float)
    filt.add_argument('--stat', nargs=3, metavar=('FIELD', 'OP', 'NUMBER'), action='append', default=[])
    linked = cmds.add_parser('links', help='检索联动候选和来源')
    search_options(linked)
    linked.add_argument('--card')
    linked.add_argument('--seed-tier', type=tier_number)
    linked.add_argument('--seed-refinement')
    comparison = cmds.add_parser('compare', help='比较卡牌、阶位和祭炼')
    common(comparison)
    comparison.add_argument('identifiers', nargs='+')
    comparison.add_argument('--tier', type=tier_number, action='append', default=[])
    comparison.add_argument('--refinement')
    for cmd in (one, filt, linked, comparison):
        cmd.add_argument('--faction', help='卡牌所属道统名称或 ID，全部可填 all')
    from query_monsters import add_parser
    add_parser(cmds, tier_number, limit_number)
    from query_chances import add_parser as add_chance_parser
    add_chance_parser(cmds, limit_number)
    hero = cmds.add_parser('hero', help='按角色名、角色 ID 或形象 ID 查开局角色及专属功法')
    hero.add_argument('identifier')
    heroes = cmds.add_parser('heroes', help='列出开局角色')
    heroes.add_argument('--faction', help='道统名称或 ID')
    return parser


def card_data(args):
    path = data_file(args.root, ALL_CARDS)
    if not path.is_file():
        if args.faction not in (None, '剑心', str(SWORD_FACTION_ID)):
            raise ValueError('当前知识库没有安装全量卡牌目录。')
        legacy = read_json(data_file(args.root, LEGACY_SWORD_CARDS))
        return legacy, legacy['cards'], args.root / LEGACY_SWORD_INDEX

    facts = read_json(path)
    cards = facts['cards']
    selected = cards
    if args.faction is None:
        sword = [row for row in cards if row['faction_id'] == SWORD_FACTION_ID]
        identifiers = getattr(args, 'identifiers', [getattr(args, 'identifier', None)])
        known = {token for row in sword for token in (row['name'], str(row['id']))}
        if args.command not in ('card', 'compare') or all(token in known for token in identifiers):
            selected = sword
    elif args.faction not in ('all', '全部'):
        group = next((row for row in facts['factions'] if args.faction in (row['name'], str(row['id']))), None)
        if group is None:
            raise ValueError(f'查不到道统 {args.faction!r}。')
        selected = [row for row in cards if row['faction_id'] == group['id']]
    return facts, selected, args.root / ALL_CARD_INDEX


def hero_data(args):
    catalog = read_json(data_file(args.root, HERO_CATALOG))
    rows = catalog['characters']
    if args.command == 'heroes':
        if args.faction:
            faction = next((row['id'] for row in catalog['factions'] if args.faction in (row['name'], str(row['id']))), None)
            if faction is None:
                raise ValueError(f'查不到道统 {args.faction!r}。')
            rows = [row for row in rows if row['faction_id'] == faction]
        keys = ('id', 'name', 'faction_id', 'faction', 'initial_hp')
        summaries = []
        for row in rows:
            summary = {key: row[key] for key in keys}
            summary['skill_names'] = [stage['skill_name'] for stage in row['outfits'][0]['skill_stages']]
            summaries.append(summary)
        return catalog, summaries

    matches = [row for row in rows if args.identifier in (row['name'], str(row['id'])) or any(
        args.identifier in (outfit['name'], str(outfit['id'])) for outfit in row['outfits'])]
    if not matches:
        return catalog, []
    skill_facts = read_json(data_file(args.root, ALL_SKILLS))
    if catalog['game_version'] != skill_facts['game_version']:
        raise ValueError('角色数据与功法全集的游戏版本不一致。')
    effects = {(skill['id'], tier['tier']): tier['effects'] for skill in skill_facts['skills'] for tier in skill['tiers']}
    rules = {rule['record_key']: rule for rule in catalog['event_rules']}
    factions = {row['id']: row for row in catalog['factions']}
    details = []
    for row in matches:
        outfits = []
        for outfit in row['outfits']:
            stages = [stage | {'effects': effects[stage['skill_id'], stage['initial_tier']],
                               'event_rules': [rules[key] for key in stage['rule_keys']]}
                      for stage in outfit['skill_stages']]
            outfits.append(outfit | {'skill_stages': stages})
        details.append(row | {'outfits': outfits, 'levelup_overrides': factions[row['faction_id']]['levelup_overrides']})
    return catalog, details


def run(args):
    if args.command in ('hero', 'heroes'):
        catalog, rows = hero_data(args)
        data = {key: catalog[key] for key in ('game_version', 'schema_version')}
        return data | {'query': args.command, 'result': {'matched_count': len(rows), 'heroes': rows}}
    if args.command in ('chance', 'chances'):
        from query_chances import run_chance_query
        data, result = run_chance_query(args, read_json)
        return {key: data[key] for key in ('game_version', 'schema_version')} | {'query': args.command, 'result': result}
    if args.command in ('monster', 'monsters', 'skill', 'skills'):
        from query_monsters import run_encounter_query
        data, result = run_encounter_query(args, read_json)
        return {key: data[key] for key in ('game_version', 'schema_version')} | {'query': args.command, 'result': result}
    facts, cards, index_file = card_data(args)
    if args.command == 'card':
        result = card_result(cards, args)
    elif args.command == 'compare':
        result = compare_cards(cards, args)
    else:
        from collections import defaultdict

        source = read_json(index_file)
        if any(source[k] != facts[k] for k in ('game_version', 'schema_version')):
            raise ValueError('语义索引与事实数据版本不一致。')
        for key, vocabulary in (('produces', 'produces'), ('responds_to', 'responds_to'), ('modifies', 'produces'),
                                ('depends_on', 'resource'), ('provides', 'resource')):
            tag = getattr(args, key)
            if tag and tag not in source['vocabulary'][vocabulary]:
                raise ValueError(f'未知语义标签 {tag!r}，请查看索引词汇表。')
        index = defaultdict(list)
        for row in source['entries']:
            index[row['card_id'], row['tier']].append(row)
        reference_cards = cards if args.faction in (None, '剑心', str(SWORD_FACTION_ID)) else facts['cards']
        result = (filter_cards(cards, index, args) if args.command == 'filter'
                  else links(cards, index, args, reference_cards=reference_cards))
    return {key: facts[key] for key in ('game_version', 'schema_version')} | {'query': args.command, 'result': result}


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    args = make_parser().parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        sys.exit(2)
