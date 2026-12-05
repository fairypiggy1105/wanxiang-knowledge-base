"""Decode client card attributes and render effects from archived configuration."""

import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from buff_display import BuffDisplay
from card_tables import buff, component, enum_values, language, load_records
from effect_rules import COOLDOWN_ATTRIBUTES, SELF, expression, matching_value_filters, nested_objects, self_passive
from kb_paths import ROOT


TIER_NAMES = ('', '低阶', '中阶', '高阶', '神阶')
SIZES = {1: '小型', 2: '中型', 3: '大型'}
DISPLAY_NAMES = {4: 'active', 5: 'passive', 6: 'mission'}
ATTRIBUTE_NAMES = {'Cooldown': 'cooldown_seconds', 'AmmoMax': 'lingyun_capacity',
                   'MultiCast': 'multicast', 'Attack': 'attack', 'HealValue': 'heal',
                   'CritChance': 'crit_chance_percent', 'CritDamage': 'crit_damage_percent',
                   'LifeSteal': 'lifesteal', 'ShieldApplyAmount': 'shield',
                   'BurnApplyAmount': 'burn', 'PoisonApplyAmount': 'poison',
                   'RegenApplyAmount': 'regeneration', 'BuyPrice': 'buy_price_gold',
                   'SellPrice': 'sell_value_gold'}
TOKEN = re.compile(r'\{([^{}]+)\}')
TICKS_PER_SECOND = 30


def unique_index(rows, id_key):
    indexed = {row[id_key]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f'duplicate {id_key}')
    return indexed


def tier_value(values, offset):
    if not values:
        raise ValueError('empty tier values')
    return values[min(offset, len(values) - 1)]


def stat_number(attribute, number):
    return round(number / TICKS_PER_SECOND, 6) if attribute == 'Cooldown' else number


@dataclass(frozen=True)
class Formula:
    text: str


def calculate(kind, left, right):
    if not isinstance(left, Formula) and not isinstance(right, Formula):
        operations = {'Multiply': lambda: left * right, 'Add': lambda: left + right,
                      'Subtract': lambda: left - right, 'Divide': lambda: left / right}
        return operations[kind]()
    if kind == 'Multiply' and (left == 0 or right == 0):
        return 0
    if kind == 'Multiply' and isinstance(left, Formula) and isinstance(right, (int, float)) and 0 < right < 1:
        return Formula(f'{left.text}的{format_number(right * 100)}%')
    if kind == 'Add' and left == 0:
        return right
    if kind in ('Add', 'Subtract') and right == 0:
        return left
    if kind in ('Multiply', 'Divide') and right == 1:
        return left
    symbols = {'Multiply': ' × ', 'Add': ' + ', 'Subtract': ' − ', 'Divide': ' ÷ '}
    return Formula(f'({format_number(left)}{symbols[kind]}{format_number(right)})')


def evaluate(expression, parameters, attributes, tier_offset, describe_selector, extra_value=None):
    args = expression.get('params', expression)
    kind = expression['type']

    def value(child):
        return evaluate(child, parameters, attributes, tier_offset, describe_selector, extra_value)

    if kind == 'Constant':
        return args['value']
    if kind == 'LevelValue':
        assert args['indexMode'] == 'RelativeToCardMinLevel'
        return tier_value(args['values'], tier_offset)
    if kind == 'ValueRef':
        return value(parameters[args['ref']])
    if kind == 'Attribute' and args.get('source') == 'Carrier':
        if args['attribute'] == 'CurrentAmmo':
            return Formula('此物品当前灵蕴数量')
        return attributes[args['attribute']]
    if kind == 'Attribute' and args.get('attribute') == 'MaxHp':
        return Formula({'OwnerPlayer': '己方最大生命值', 'OpponentPlayer': '敌方最大生命值'}[args['source']])
    if kind == 'Count':
        return Formula(describe_selector(args['selector']))
    if kind == 'Ceil':
        operand = value(args['value'])
        return Formula(f'{operand.text}（向上取整）') if isinstance(operand, Formula) else math.ceil(operand)
    if kind in ('Multiply', 'Add', 'Subtract', 'Divide'):
        return calculate(kind, value(args['left']), value(args['right']))
    if extra_value is not None:
        return extra_value(kind, args, value)
    raise ValueError(f'conditional or unsupported value expression: {expression}')


def format_number(number):
    if isinstance(number, Formula):
        return number.text
    return format(number, '.8g') if isinstance(number, float) else str(number)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Exporter:
    include_nested_value_filters = False

    def __init__(self, source=ROOT / 'source/client'):
        self.source = Path(source)
        self.components = unique_index(load_records('tbcomp', component, self.source), 'id')
        self.buffs = unique_index(load_records('tbbufflogic', buff, self.source), 'id')
        self.languages = {key: cn for key, cn, *_ in load_records('tblang', language, self.source)}
        self.enums = enum_values((self.source / 'types.txt').read_text(encoding='utf-8-sig'))
        self.logic = BuffDisplay(self.source / 'buff_logic.bin.bytes')

    @cache
    def values(self, buff_id):
        return self.logic.values(buff_id)

    @cache
    def rules(self, buff_id):
        return self.logic.rules(buff_id)

    def resolve(self, expr, buff_id, attrs, offset, overrides=None):
        return evaluate(expr, self.values(buff_id) | (overrides or {}), attrs, offset,
                        self.describe_selector)

    def localized_types(self, type_ids):
        return [self.languages[f'BATTLE_CARD_TYPE_{type_id}'] for type_id in type_ids]

    def describe_selector(self, selector, exclude_self=False):
        source = selector['source']
        if source.get('type') == 'Combine' and source.get('combine') == 'Difference':
            primary, excluded = source['selectors']
            assert excluded['source']['root'] == 'Carrier'
            return self.describe_selector(primary, exclude_self=True)
        filters = selector.get('filters', [])
        assert all(entry['type'] == 'Type' and entry['typeMatch'] == 'Any' for entry in filters)
        names = '或'.join(name for entry in filters for name in self.localized_types(entry['values']))
        if source.get('root') == 'OwnerCards':
            position = '己方场上的其他' if exclude_self else '己方场上的'
        elif source.get('relation') == 'Adjacent':
            position = '相邻的'
        else:
            raise ValueError(f'unsupported count selector {selector}')
        return f'{position}{names}物品数量'

    def printed_enchant(self, enchant_id):
        key = self.enums['EEnchant'][enchant_id]
        name = self.languages[f'BATTLE_CARD_ENCHANT_{key}']
        return '灼烧' if key == 'Burn' else name

    def component_attributes(self, row, offset):
        attributes = {}
        for comp_id in row['components']:
            for attribute_id, values, key in self.components[comp_id]['attributes']:
                enum_name = self.enums['EAttributeType'].get(attribute_id, key)
                attributes[enum_name] = tier_value(values, offset)
        return attributes

    def attribute_snapshot(self, buff_ids, component_stats, offset, overrides=None, baseline_kind='component'):
        overrides = overrides or {}
        attributes = dict(component_stats)
        candidates = defaultdict(list)
        pending = []
        for buff_id in buff_ids:
            for rule in self.rules(buff_id):
                for action, args in rule.actions:
                    if action != 'ModifyAttribute':
                        continue
                    attr = args['attribute']
                    if self_passive(rule, args) and attr not in COOLDOWN_ATTRIBUTES:
                        candidates[attr].append((buff_id, rule, args))
                    elif args.get('targets') == SELF:
                        pending.append((buff_id, rule, args))
        records = []
        for attr, actions in candidates.items():
            for buff_id, rule, args in actions:
                row = self.modifier_record(attr, buff_id, rule, args)
                mode = args.get('mode')
                try:
                    value = self.resolve(expression(args), buff_id, attributes, offset, overrides.get(buff_id))
                    prior = attributes.get(attr)
                    if prior is None and (mode == 'Contribution' or (mode == 'Add' and self.zero_addition(attr, buff_id))):
                        prior = 0
                    if len(actions) > 1 and not self.can_stack_attribute(actions):
                        raise ValueError('同一属性有多条常驻规则，叠加次序待核实。')
                    if mode == 'Set':
                        result = value
                    elif prior is not None and mode in ('Add', 'Contribution', 'Multiply'):
                        result = calculate('Multiply' if mode == 'Multiply' else 'Add', prior, value)
                    else:
                        raise ValueError('缺少可验证的基础值或处理方式。')
                    attributes[attr] = result
                    row.update(status='dynamic' if isinstance(result, Formula) else 'static',
                               operand=format_number(value) if isinstance(value, Formula) else value)
                    if not isinstance(result, Formula):
                        if prior is not None:
                            row['input'] = prior
                            row['input_basis'] = baseline_kind if attr in component_stats else 'zero_contribution'
                        row['result'] = stat_number(attr, result)
                except (ValueError, KeyError, TypeError, AssertionError, ZeroDivisionError):
                    row.update(status='text_only', reason='缺少确认的基值、叠加次序或可独立求值的参数。')
                    attributes.pop(attr, None)
                records.append(row)
        for buff_id, rule, args in pending:
            attr = args['attribute']
            row = self.modifier_record(attr, buff_id, rule, args)
            if rule.event == 'Passive' or args.get('lifetime') in ('ThisFight', 'ThisCombat', 'Permanent'):
                row['status'] = 'dynamic'
            else:
                row.update(status='text_only', reason='触发时发生属性操作，生效范围内的最终值与持续方式待核实。')
            records.append(row)
        return attributes, records

    @staticmethod
    def can_stack_attribute(actions):
        return False

    def zero_addition(self, attribute, buff_id):
        # Missing CritChance components make no fixed percentage-point contribution.
        return attribute == 'CritChance'

    @staticmethod
    def modifier_record(attr, buff_id, rule, args):
        key = 'cooldown_seconds' if attr in COOLDOWN_ATTRIBUTES else ATTRIBUTE_NAMES.get(attr, attr)
        return {'attribute': key, 'client_attribute': attr, 'source_buff_id': buff_id, 'rule': rule.name,
                'event': rule.event, 'mode': args.get('mode', 'Unknown'), 'lifetime': args.get('lifetime'),
                'conditional': bool(rule.conditions)}

    def render_rows(self, buff_ids, attributes, offset, overrides=None):
        overrides = overrides or {}
        records = []
        for buff_id in buff_ids:
            for kind, key in self.buffs[buff_id]['displays']:
                if kind in DISPLAY_NAMES:
                    records.append((buff_id, DISPLAY_NAMES[kind], key,
                                    self.render_line(buff_id, self.languages[key], attributes, offset,
                                                     overrides.get(buff_id))))
        return records

    def render_line(self, buff_id, template, attributes, offset, override):
        def replace(match):
            token = match[1]
            if token.startswith('Etype='):
                return self.localized_types([int(token.split('=', 1)[1])])[0]
            if token.startswith('attr.'):
                name = token[5:]
                if name not in attributes:
                    return '〔数值待核实〕'
                value = attributes[name]
            elif token.startswith('buffValue.'):
                try:
                    value = self.resolve({'type': 'ValueRef', 'ref': token[10:]}, buff_id, attributes, offset, override)
                except (ValueError, KeyError, TypeError, AssertionError, ZeroDivisionError):
                    return '〔数值待核实〕'
                if template[match.end():].startswith('秒'):
                    value = calculate('Divide', value, TICKS_PER_SECOND)
                    if not isinstance(value, Formula) and any(x in template for x in ('延长', '缩短', '减少')):
                        value = abs(value)
            else:
                raise ValueError(f'unknown effect token {token} on {buff_id}')
            return f'（{value.text}）' if isinstance(value, Formula) else format_number(value)

        return TOKEN.sub(replace, template)

    @staticmethod
    def grouped(rows):
        result = {display: [] for display in DISPLAY_NAMES.values()}
        for _, group, _, value in rows:
            result[group].append(value)
        return {name: values for name, values in result.items() if values}

    @staticmethod
    def dynamics(attributes, changes, rows):
        groups = defaultdict(list)
        for attr, value in attributes.items():
            if isinstance(value, Formula):
                groups[ATTRIBUTE_NAMES.get(attr, attr)].append(value.text)
        for mod in changes:
            if mod['status'] == 'dynamic':
                if mod.get('operand') is not None and mod['event'] == 'Passive' and not mod['conditional']:
                    continue
                for buff_id, _, _, line in rows:
                    if mod['source_buff_id'] == buff_id and line not in groups[mod['attribute']]:
                        groups[mod['attribute']].append(line)
        return {attr: '；'.join(lines) for attr, lines in groups.items() if lines}

    @staticmethod
    def plain_stats(attributes):
        return {ATTRIBUTE_NAMES.get(key, key): stat_number(key, value)
                for key, value in attributes.items() if not isinstance(value, Formula)}

    @cache
    def added_operations(self, buff_id):
        direct = {'ApplyStat', 'Charge', 'DealDamage', 'Heal', 'Reload', 'Use', 'SpawnOrCreate', 'Upgrade',
                  'RestoreHealthToMax', 'ModifyType', 'ModifyTag', 'ModifyStatImmunity', 'ModifyStatResistance'}
        found = set()
        for rule in self.rules(buff_id):
            for action, args in rule.actions:
                if action in direct:
                    found.add(action)
                if action == 'ModifyAttribute' and args.get('targets') != SELF:
                    found.add('ModifyOtherAttribute')
                if action == 'ModifyAttribute' and args.get('targets') == SELF and rule.event != 'Passive':
                    found.add('ModifySelfOnEvent')
        return sorted(found)

    @cache
    def used_attributes(self, buff_id):
        used = set()
        for rule in self.rules(buff_id):
            for action, args in rule.actions:
                if action in ('ModifyAttribute', 'ModifyValue'):
                    continue
                value = self.values(buff_id).get(args.get('valueRef'), args.get('value'))
                if isinstance(value, dict):
                    value = value.get('params', value) | {'type': value.get('type')}
                for obj in nested_objects(value):
                    if obj.get('type') == 'Attribute':
                        attr = obj.get('params', obj)
                        if attr.get('source') == 'Carrier':
                            used.add(ATTRIBUTE_NAMES.get(attr['attribute'], attr['attribute']))
        return used

    def render_card(self, row):
        tiers = []
        for tier in range(row['tier'], len(TIER_NAMES)):
            offset = tier - row['tier']
            base = self.component_attributes(row, offset)
            attributes, attribute_rules = self.attribute_snapshot(row['buffs'], base, offset)
            records = self.render_rows(row['buffs'], attributes, offset)
            effects = self.grouped(records)
            dynamic = self.dynamics(attributes, attribute_rules, records)
            refinements = {}
            for enchant_id, buff_id in sorted(row['enchantments']):
                overrides, effect_modifiers = matching_value_filters(self, row['buffs'], buff_id, attributes, offset)
                # Resolve base parameter overrides before applying the refinement's stat changes.
                effective_base, effective_rules = self.attribute_snapshot(row['buffs'], base, offset, overrides)
                effective, refined_rules = self.attribute_snapshot([buff_id], effective_base, offset,
                                                                  baseline_kind='static_baseline')
                name = self.printed_enchant(enchant_id)
                added = self.render_rows([buff_id], effective, offset)
                details = {'effects': self.grouped(added), 'added_operations': self.added_operations(buff_id)}
                resolved_stats = {k: v for k, v in self.plain_stats(effective).items()
                                  if self.plain_stats(attributes).get(k) != v}
                changed_rows = self.render_rows(row['buffs'], effective, offset, overrides)
                after_dynamic = self.dynamics(effective, effective_rules + refined_rules, changed_rows + added)
                unknown = {r['attribute'] for r in effective_rules + refined_rules if r['status'] == 'text_only'}
                edited_stats = {k: v for k, v in resolved_stats.items() if k not in after_dynamic and k not in unknown}
                if edited_stats:
                    details['modified_stats'] = edited_stats
                edited_formulas = {k: v for k, v in after_dynamic.items() if dynamic.get(k) != v}
                for key in resolved_stats.keys() & after_dynamic.keys():
                    edited_formulas.setdefault(key, f'祭炼后静态基线为 {resolved_stats[key]}；{after_dynamic[key]}')
                if edited_formulas:
                    details['modified_dynamic_stats'] = edited_formulas
                read_keys = set(edited_formulas) | set(edited_stats)
                impacts = [{'source_buff_id': base_id, 'text_key': text_key, 'attribute': attr}
                           for (base_id, _, text_key, before), (_, _, _, after) in zip(records, changed_rows, strict=True)
                           if before == after for attr in sorted(read_keys & self.used_attributes(base_id))]
                if impacts:
                    details['base_effect_impacts'] = impacts
                if refined_rules:
                    details['attribute_rules'] = refined_rules
                if effect_modifiers:
                    details['effect_modifiers'] = effect_modifiers
                changed_effects = self.grouped(changed_rows)
                if changed_effects != effects:
                    details['modified_base_effects'] = changed_effects
                    details['base_effect_changes'] = [dict(source_buff_id=buff_id, text_key=text_key, group=group,
                                                           before=before, after=after)
                                                      for (buff_id, group, text_key, before), (_, _, _, after)
                                                      in zip(records, changed_rows, strict=True) if before != after]
                refinements[name] = details
            tier_entry = {'tier': tier, 'tier_name': TIER_NAMES[tier],
                          'component_stats': self.plain_stats(base), 'stats': self.plain_stats(attributes),
                          'effects': effects, 'refinements': refinements}
            if dynamic:
                tier_entry['dynamic_stats'] = dynamic
            if attribute_rules:
                tier_entry['attribute_rules'] = attribute_rules
            tiers.append(tier_entry)

        tag_names = self.enums['ETag']
        hidden_tag_names = {'None', 'Item', 'Common', 'TianGong', 'CangLan', 'WanBao', 'Bronze', 'Silver',
                            'Gold', 'Diamond', 'Legendary'}
        keywords = []
        for tag in row['tags']:
            name = tag_names.get(tag)
            label = self.languages.get(f'BATTLE_CARD_TAG_{name}')
            if label and name not in hidden_tag_names and label not in keywords:
                keywords.append(label)
        return {'id': row['id'], 'name': self.languages[row['name_key']],
                'faction_id': row['hero'], 'name_key': row['name_key'],
                'atlas_visible': row['show_in_atlas'], 'size': SIZES[row['size']],
                'slots': row['size'], 'types': self.localized_types(row['types']),
                'keywords': keywords, 'minimum_tier': row['tier'], 'tiers': tiers,
                'effect_sources': {'base': row['buffs'],
                                   'refinements': {self.printed_enchant(key): buff_id for key, buff_id in row['enchantments']}}}

    def card_facts(self, cards, game_version, source_date):
        unique_index(cards, 'id')
        rows = [self.render_card(row) for row in sorted(cards, key=lambda row: row['id'])]
        atlas_count = sum(row['atlas_visible'] for row in rows)
        document = {
            'schema_version': 2,
            'game': '万象奇局',
            'game_version': game_version,
            'source': 'MuMu 客户端本地资源中的卡表、组件表、文本表、效果规则。',
            'source_date': source_date,
            'source_hashes': {p.name: file_hash(p)
                              for p in sorted(self.source.iterdir()) if p.suffix in ('.bytes', '.txt')},
            'card_count': len(rows),
            'atlas_card_count': atlas_count,
            'fields': {
                'atlas_visible': '客户端图鉴是否展示此卡。',
                'types': '卡面类型，含规格。',
                'keywords': '用于查询的客户端关键词。',
                'component_stats': '当阶位明确写入客户端组件的基础值，保留显式 0。',
                'stats': '未祭炼的静态配置基线，包含可独立求值的常驻自身属性。',
                'effects': '已填入当前阶位数值的简体中文主动、被动或任务说明。',
                'refinements': '配置中对应此卡的祭炼效果及可计算的属性变化。',
                'modified_stats': '以未祭炼为基准，仅列出已确定变化且无已知动态依赖的祭炼后配置值。',
                'modified_base_effects': '祭炼后受数值变化影响的原卡效果。',
                'dynamic_stats': '由场上牌或玩家属性决定的数值。',
                'modified_dynamic_stats': '祭炼后发生变化的动态数值。',
                'slots': '卡牌占用格数。金币、秒、百分比已在相应字段名标注。',
            },
            'effect_templates': {str(key): [{'display': DISPLAY_NAMES.get(kind, 'other'), 'text_key': text,
                                               'text': self.languages.get(text, text)}
                                              for kind, text in self.buffs[key]['displays']]
                                 for key in sorted({key for row in cards
                                                    for key in row['buffs'] + [b for _, b in row['enchantments']]})},
            'cards': rows,
        }
        return document


def write_json(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


