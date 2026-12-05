"""Build a searchable card catalog from all entries in the client card table."""

import argparse
from collections import Counter
from pathlib import Path

from card_effects import TICKS_PER_SECOND, Exporter, Formula, evaluate, format_number, write_json
from card_tables import SWORD_FACTION_ID, card, load_records
from effect_rules import SELF
from kb_paths import ALL_CARDS as CATALOG_FILE, ALL_CARD_INDEX as INDEX_FILE, ROOT
from semantics import build_index


UNASSIGNED_ID = 0
COMMON_ID = 1000

CARD_ATTRIBUTE_NAMES = {'Attack': '攻击力', 'ShieldApplyAmount': '护罩值', 'HealValue': '治疗值',
                        'PoisonApplyAmount': '剧毒值', 'BurnApplyAmount': '灼烧值', 'SellPrice': '价值',
                        'RegenApplyAmount': '自愈值', 'Cooldown': '冷却时间'}
PLAYER_ATTRIBUTE_NAMES = {'CurrentHp': '当前生命值', 'Income': '当前收入', 'ShieldAmount': '当前护罩',
                          'Gold': '当前金币'}
PLAYER_STAT_NAMES = {'Burn': '灼烧值', 'Poison': '剧毒值', 'Shield': '护罩值'}
SIDES = {'OwnerPlayer': '己方', 'OpponentPlayer': '敌方'}
STAT_PROVIDER_TAGS = {'Attack': 'Damage', 'ShieldApplyAmount': 'Shield', 'HealValue': 'Heal',
                      'PoisonApplyAmount': 'Poison', 'BurnApplyAmount': 'Burn', 'RegenApplyAmount': 'Regen'}


class CatalogExporter(Exporter):
    include_nested_value_filters = True

    def __init__(self, source=ROOT / 'source/client'):
        super().__init__(source)
        self.cards = load_records('tbcard', card, self.source)
        self.names = {row['id']: self.languages[row['name_key']] for row in self.cards}

    def resolve(self, expr, buff_id, attrs, offset, overrides=None):
        return evaluate(expr, self.values(buff_id) | (overrides or {}), attrs, offset,
                        self.describe_selector, self.extra_value)

    @staticmethod
    def can_stack_attribute(actions):
        return all(args.get('mode') in ('Add', 'Contribution') for _, _, args in actions)

    def zero_addition(self, attribute, buff_id):
        if super().zero_addition(attribute, buff_id):
            return True
        tag = STAT_PROVIDER_TAGS.get(attribute)
        if tag is None:
            return False
        rules = self.rules(buff_id)
        # A provider adds its own effect tag and reads the new attribute when used.
        # With no component, its configured contribution is the only static input.
        grants_tag = any(kind == 'ModifyTag' and args.get('targets') == SELF and args.get('mode') == 'Add'
                         and tag in args.get('tags', []) for rule in rules if rule.event == 'Passive' and not rule.conditions
                         for kind, args in rule.actions)
        if not grants_tag:
            return False
        for rule in rules:
            if rule.event != 'OnUse':
                continue
            for kind, args in rule.actions:
                value = args.get('value', {})
                if kind not in ('ApplyStat', 'DealDamage', 'Heal') or not isinstance(value, dict):
                    continue
                params = value.get('params', value)
                if value.get('type') == 'Attribute' and params.get('source') == 'Carrier' and params.get('attribute') == attribute:
                    return True
        return False

    def extra_value(self, kind, args, value):
        if kind == 'StatValue':
            return Formula(SIDES[args['source']] + PLAYER_STAT_NAMES[args['stat']])
        if kind == 'Attribute' and args['source'] in SIDES:
            return Formula(SIDES[args['source']] + PLAYER_ATTRIBUTE_NAMES[args['attribute']])
        if kind in ('Max', 'Min'):
            operands = [value(args[key]) for key in ('left', 'right')]
            if all(isinstance(x, (int, float)) for x in operands):
                return (max if kind == 'Max' else min)(operands)
            left, right = map(format_number, operands)
            return Formula(f'{left}与{right}中的{"较大值" if kind == "Max" else "较小值"}')
        if kind == 'CounterValue' and args['scope'] == 'Game':
            if args['counterType'] == 'GoldGained':
                return Formula('本次游历累计获得的金币')
            if args['counterType'] == 'PurchasedCardCount' and args.get('filters') == [{'field': 'type', 'values': ['Weapon']}]:
                return Formula('本次游历中购买过的武器数量')
        if kind == 'UniqueTypeCount':
            return Formula(f'{self.selector_label(args["selector"])}的不同类型数')
        if kind == 'SumAttribute':
            selector = args['selector']
            attr = args['attribute']
            label = self.selector_label(selector)
            attribute = CARD_ATTRIBUTE_NAMES[attr]
            sort = selector.get('sort', {})
            if sort.get('attribute') == attr and 'limit' in selector and value(selector['limit']) == 1:
                order = {'AttributeAsc': '最低', 'AttributeDesc': '最高'}[sort['type']]
                return Formula(f'{label}中的{order}{attribute}')
            if 'limit' not in selector:
                return Formula(f'{label}的{attribute}总和')
        raise ValueError(f'unsupported catalog value {kind}: {args}')

    def describe_selector(self, selector, exclude_self=False):
        return f'{self.selector_label(selector, exclude_self)}数量'

    def selector_label(self, selector, exclude_self=False):
        source = selector['source']
        if source['type'] == 'Combine':
            left, right = source['selectors']
            if right['source'].get('root') == 'Carrier':
                if source['combine'] == 'Difference':
                    return self.selector_label(left, exclude_self=True)
                if source['combine'] == 'Union':
                    return self.selector_label(left) + '与此物品（按并集计）'
            if (source['combine'] == 'Union' and {left['source'].get('location'), right['source'].get('location')}
                    == {'Board', 'Storage'} and left.get('filters') == right.get('filters')
                    and left['source'].get('root') == right['source'].get('root') == 'OwnerCards'):
                return '己方场上及宝匣的' + self.selector_items(left)
            raise ValueError(f'unsupported selector combination: {source}')
        if source.get('root') == 'OwnerCards':
            location = {'Storage': '宝匣', 'Board': '场上', None: '场上及宝匣' if source.get('allowCrossLocation') else '场上'}
            prefix = '己方' + location[source.get('location')] + '的'
        elif source.get('relation') == 'Adjacent' and source.get('anchor') == 'Carrier':
            prefix = {None: '相邻的', 'Both': '相邻的', 'Left': '左侧相邻的', 'Right': '右侧相邻的'}[source.get('side')]
        else:
            raise ValueError(f'unsupported selector source: {source}')
        return prefix + ('其他' if exclude_self else '') + self.selector_items(selector)

    def selector_items(self, selector):
        labels = []
        for entry in selector.get('filters', []):
            kind = entry['type']
            if kind == 'Type' and entry['typeMatch'] == 'Any':
                labels.append('或'.join(self.localized_types(entry['values'])))
            elif kind == 'CardId' and entry['match'] == 'Any':
                labels.append('或'.join(self.names[key] for key in entry['values']))
            elif kind == 'Attribute' and entry.get('mode') == 'Include' and entry['op'] == 'Greater':
                expression = entry['value']
                if expression['type'] != 'Constant':
                    raise ValueError(f'unsupported selector threshold: {expression}')
                limit = expression.get('params', expression)['value']
                if entry['attribute'] == 'Cooldown':
                    limit = f'{format_number(limit / TICKS_PER_SECOND)}秒'
                labels.append(f'{CARD_ATTRIBUTE_NAMES[entry["attribute"]]}超过{limit}的')
            elif kind == 'Tag' and entry.get('tagMatch') == 'Any':
                labels.append('或'.join(self.languages[f'BATTLE_CARD_TAG_{tag}'] for tag in entry['values']))
            else:
                raise ValueError(f'unsupported selector filter: {entry}')
        return ''.join(labels) + '物品'

    def export(self, game_version, source_date):
        facts = self.card_facts(self.cards, game_version, source_date)
        group_totals = Counter(row['hero'] for row in self.cards)
        group_visible = Counter(row['hero'] for row in self.cards if row['show_in_atlas'])
        groups = []
        for key in sorted(group_totals):
            name = {UNASSIGNED_ID: '无道统', COMMON_ID: '通用'}.get(key)
            if name is None:
                name = self.languages[f'CLIENT_FACTION_NAME_{key}']
            groups.append({'id': key, 'name': name, 'card_count': group_totals[key],
                           'atlas_flagged_count': group_visible[key]})
            if key == SWORD_FACTION_ID:
                groups[-1]['sect'] = '太一门'
        facts['scope'] = 'client_card_table'
        facts['factions'] = groups
        return facts


def build(source, version, date):
    exporter = CatalogExporter(source)
    facts = exporter.export(version, date)
    return facts, build_index(exporter, facts)


def main():
    parser = argparse.ArgumentParser(description='从版本化客户端资源生成全量卡牌事实和语义索引')
    parser.add_argument('--source', type=Path, default=ROOT / 'source/client')
    parser.add_argument('--output', type=Path, default=ROOT)
    parser.add_argument('--version', default='2.10-27')
    parser.add_argument('--source-date', default='2026-12-04')
    args = parser.parse_args()
    facts, index = build(args.source, args.version, args.source_date)
    write_json(args.output / CATALOG_FILE, facts)
    write_json(args.output / INDEX_FILE, index)
    print(f"cards={facts['card_count']} atlas_flags={facts['atlas_card_count']} index={len(index['entries'])}")


if __name__ == '__main__':
    main()
