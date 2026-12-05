"""Search projections of client rules. Facts remain in the cards document."""

from effect_rules import COOLDOWN_ATTRIBUTES, expression, nested_objects


STATS = {'Haste': 'haste', 'Slow': 'slow', 'Frozen': 'freeze', 'Burn': 'burn', 'Poison': 'poison',
         'Shield': 'shield', 'Regen': 'regeneration', 'Destroy': 'destroy', 'Flying': 'flying',
         'Fly': 'flying', 'Heal': 'heal'}
ACTION_TAGS = {'DealDamage': 'damage', 'Heal': 'heal', 'RestoreHealthToMax': 'heal',
               'Charge': 'charge', 'Reload': 'lingyun_reload', 'Use': 'extra_use',
               'SpawnOrCreate': 'card_generation', 'Upgrade': 'upgrade', 'ModifyType': 'type_change',
               'ModifyTag': 'tag_change', 'ModifyStatImmunity': 'immunity',
               'ModifyStatResistance': 'resistance'}
ATTR_TAGS = {'Attack': 'attack_modifier', 'CritChance': 'crit_chance', 'CritDamage': 'crit_damage',
             'MultiCast': 'multicast', 'AmmoMax': 'lingyun_capacity', 'CurrentAmmo': 'lingyun_change',
             'Gold': 'economy', 'SellPrice': 'economy', 'BuyPrice': 'economy', 'Income': 'economy',
             'Experience': 'experience', 'MaxHp': 'max_health', 'HealValue': 'heal_modifier',
             'BurnApplyAmount': 'burn_modifier', 'PoisonApplyAmount': 'poison_modifier',
             'ShieldApplyAmount': 'shield_modifier', 'RegenApplyAmount': 'regeneration_modifier',
             'LifeSteal': 'lifesteal'}
EVENTS = {'OnUse': 'item_used', 'OnAttack': 'attack', 'OnDamageApplied': 'damage_applied',
          'OnFightStart': 'battle_start', 'OnFightEnd': 'battle_end', 'OnFightWin': 'battle_win',
          'OnDayStart': 'day_start', 'OnHourStart': 'hour_start', 'OnSell': 'sold', 'OnPurchase': 'purchased',
          'OnItemAcquired': 'item_acquired', 'OnHealthThreshold': 'health_threshold', 'OnBeforeDefeat': 'before_defeat',
          'OnReload': 'lingyun_reloaded', 'OnCarrierEffectResolved': 'own_effect_resolved',
          'OnStatApplied': 'stat_applied', 'OnStatApplyAttempted': 'stat_attempted'}
VOCABULARY = {
    'produces': sorted(set(STATS.values()) | set(ACTION_TAGS.values()) | set(ATTR_TAGS.values())
                       | {'cooldown_reduction', 'cooldown_increase', 'cooldown_modifier', 'attribute_growth', 'attack_growth', 'lingyun_consume'}),
    'responds_to': sorted(set(EVENTS.values()) | {'critical_hit'}
                          | {f'{tag}_{suffix}' for tag in STATS.values() for suffix in ('applied', 'attempted')}),
    'target_sides': ['ally', 'enemy', 'self'],
    'positions': ['adjacent', 'left', 'right'],
    'growth': ['battle_change', 'permanent_change'],
    'resource': ['lingyun_equipped', 'lingyun_current', 'lingyun_capacity', 'lingyun_reload', 'lingyun_consume', 'economy'],
}


def first_party_side(root):
    return {'Carrier': 'self', 'OwnerCards': 'ally', 'OwnerPlayer': 'ally',
            'OpponentCards': 'enemy', 'OpponentPlayer': 'enemy'}.get(root)


def selection(selector):
    """Flatten type hints for lookup. A Difference's exclusions are not positive matches."""
    if not selector:
        return set(), set(), set()
    source = selector.get('source', {})
    types = {v for f in selector.get('filters', []) if f.get('type') == 'Type' for v in f.get('values', [])}
    sides = {first_party_side(source.get('root'))} - {None}
    positions = set()
    if source.get('relation') in ('Adjacent', 'Directional') and source.get('anchor') == 'Carrier':
        sides.add('ally')
        if source['relation'] == 'Adjacent':
            positions.add('adjacent')
        direction = source.get('side', source.get('direction'))
        if direction in ('Left', 'Right'):
            positions.add(direction.lower())
    if source.get('type') == 'Combine':
        selectors = source.get('selectors', [])
        for child in (selectors[:1] if source.get('combine') == 'Difference' else selectors):
            t, s, p = selection(child)
            types.update(t)
            sides.update(s)
            positions.update(p)
    return types, sides, positions


def action_tag(exporter, buff_id, kind, args, offset):
    if kind == 'ApplyStat':
        return STATS.get(args.get('stat'))
    if kind == 'ModifyAttribute':
        attr = args.get('attribute')
        if attr == 'CurrentAmmo':
            try:
                amount = exporter.resolve(expression(args), buff_id, {}, offset)
            except (ValueError, KeyError, TypeError, AssertionError):
                return 'lingyun_change'
            if (args.get('mode') == 'Set' and amount == 0) or (args.get('mode') == 'Add' and type(amount) in (int, float) and amount < 0):
                return 'lingyun_consume'
        if attr in COOLDOWN_ATTRIBUTES:
            try:
                amount = exporter.resolve(expression(args), buff_id, {}, offset)
            except (ValueError, KeyError, TypeError, AssertionError):
                amount = None
            if type(amount) not in (int, float):
                ref = (expression(args) or {}).get('ref', '')
                value = exporter.values(buff_id).get(ref, {})
                if value.get('type') == 'Multiply':
                    sides = value.get('params', value)
                    for constant, count in ((sides.get('right', {}), sides.get('left', {})),
                                            (sides.get('left', {}), sides.get('right', {}))):
                        if constant.get('type') == 'Constant' and count.get('type') == 'Count':
                            amount = constant.get('params', constant).get('value')
            if type(amount) in (int, float) and amount != 0:
                return 'cooldown_reduction' if amount > 0 else 'cooldown_increase'
            return 'cooldown_modifier'
        return ATTR_TAGS.get(attr)
    return ACTION_TAGS.get(kind)


def rule_entry(exporter, buff_id, rule, offset, sources, origin, modifiers):
    def add_selection(selector, role):
        types, sides, positions = selection(selector)
        fields[f'{role}_types'].update(types)
        fields[f'{role}_sides'].update(sides)
        fields[f'{role}_positions'].update(positions)

    fields = {key: set() for key in ('produces', 'responds_to', 'conditions', 'growth', 'resource_dependencies',
                                      'resource_provides', 'target_types', 'target_sides', 'target_positions',
                                      'trigger_types', 'trigger_sides', 'trigger_positions', 'condition_types',
                                      'condition_sides', 'condition_positions', 'generated_types')}
    tags = fields['produces']
    issues = []
    if rule.event in EVENTS:
        fields['responds_to'].add(EVENTS[rule.event])
    for name, args in rule.conditions:
        fields['conditions'].add(name)
        for entry in (args, *nested_objects(args)):
            entity = entry.get('entity', '')
            if entity.startswith('Event.'):
                add_selection(entry.get('matcher'), 'trigger')
            if 'selector' in entry:
                add_selection(entry['selector'], 'condition')
            if entry.get('op') == 'Equal':
                pair = [x.get('params', x) for x in [entry.get('left', {}), entry.get('right', {})]]
                event_value = next((x for x in pair if 'field' in x), {})
                constant = next((x.get('value') for x in pair if 'value' in x), None)
                if event_value.get('field') == 'stat' and isinstance(constant, str) and constant in STATS:
                    suffix = 'attempted' if rule.event == 'OnStatApplyAttempted' else 'applied'
                    fields['responds_to'].add(f'{STATS[constant]}_{suffix}')
                if event_value.get('field') == 'isCrit' and constant is True:
                    fields['responds_to'].add('critical_hit')
    for kind, args in rule.actions:
        add_selection(args.get('targets'), 'target')
        expr = exporter.values(buff_id).get(args.get('valueRef'), args.get('value'))
        for obj in nested_objects(expr):
            if obj.get('attribute') == 'CurrentAmmo':
                fields['resource_dependencies'].add('lingyun_current')
            if 'selector' in obj:
                add_selection(obj['selector'], 'condition')
        if kind == 'ModifyValue':
            continue
        tag = action_tag(exporter, buff_id, kind, args, offset)
        if tag:
            tags.add(tag)
        else:
            issues.append(f'未映射操作 {kind}' + (f"/{args['stat']}" if 'stat' in args else ''))
        if tag in ('lingyun_reload', 'lingyun_capacity', 'economy'):
            fields['resource_provides'].add(tag)
        elif tag == 'lingyun_consume':
            fields['resource_dependencies'].add('lingyun_consume')
        if kind == 'ModifyAttribute' and rule.event != 'Passive':
            lifetime = args.get('lifetime')
            if lifetime in ('ThisFight', 'ThisCombat', 'Permanent'):
                fields['growth'].add('permanent_change' if lifetime == 'Permanent' else 'battle_change')
                if args.get('mode') == 'Add':
                    try:
                        amount = exporter.resolve(expression(args), buff_id, {}, offset)
                    except (ValueError, KeyError, TypeError, AssertionError):
                        amount = None
                    if type(amount) in (int, float) and amount > 0:
                        tags.add('attack_growth' if args.get('attribute') == 'Attack' else 'attribute_growth')
        if kind == 'SpawnOrCreate':
            for obj in nested_objects(args):
                if obj.get('type') == 'Type':
                    fields['generated_types'].update(obj.get('values', []))
    if 'lingyun_reload' in tags:
        fields['target_types'].discard(0)
    for obj in nested_objects([args for _, args in rule.conditions]):
        if obj.get('attribute') == 'AmmoMax' or 'Ammo' in obj.get('values', []):
            fields['resource_dependencies'].add('lingyun_equipped')
    result = {'origin': origin, 'source_buff_id': buff_id, 'rule': rule.name, 'event': rule.event,
              'basis': 'client_rule', 'sources': sources}
    if any('首次' in source['text'] for source in sources):
        result['text_hints'] = ['first_trigger']
    for key, values in fields.items():
        if values:
            if key.endswith('_types'):
                labels = [exporter.languages.get(f'BATTLE_CARD_TYPE_{v}') for v in sorted(values)]
                result[key] = [name for name in labels if name]
            else:
                result[key] = sorted(values)
    if modifiers:
        result['modifies'] = modifiers
        mechanisms = set()
        for m in modifiers:
            operation = m['operation']
            if operation == 'ApplyStat':
                tag = STATS.get(m.get('stat'))
            elif operation == 'ModifyAttribute':
                attr = m.get('attribute')
                tag = 'cooldown_modifier' if attr in COOLDOWN_ATTRIBUTES else ATTR_TAGS.get(attr)
            else:
                tag = ACTION_TAGS.get(operation)
            if tag:
                mechanisms.add(tag)
        if mechanisms:
            result['modifies_mechanisms'] = sorted(mechanisms)
    if issues:
        result['unmapped'] = sorted(set(issues))
    return result


def source_rows(exporter, buff_ids, groups):
    group_offsets = {'active': 0, 'passive': 0, 'mission': 0}
    result = {}
    for buff_id in buff_ids:
        result[buff_id] = []
        for display, key in exporter.buffs[buff_id]['displays']:
            from card_effects import DISPLAY_NAMES
            group = DISPLAY_NAMES.get(display)
            if group:
                line = group_offsets[group]
                result[buff_id].append({'group': group, 'line': line, 'text_key': key, 'text': groups[group][line]})
                group_offsets[group] += 1
    return result


def build_index(exporter, facts):
    entries = []
    for card in facts['cards']:
        anchor = card['effect_sources']
        for tier in card['tiers']:
            offset = tier['tier'] - card['minimum_tier']
            key = {'card_id': card['id'], 'tier': tier['tier']}
            sources = source_rows(exporter, anchor['base'], tier['effects'])
            base = [rule_entry(exporter, b, rule, offset, sources[b], 'base', [])
                    for b in anchor['base'] for rule in exporter.rules(b)]
            if tier['component_stats'].get('lingyun_capacity', 0) > 0:
                base.append({'origin': 'base', 'basis': 'client_component', 'sources': [],
                             'resource_dependencies': ['lingyun_equipped'], 'resource_provides': ['lingyun_capacity']})
            entries.append(key | {'refinement': None, 'rules': base})
            for name, refinement in tier['refinements'].items():
                b = anchor['refinements'][name]
                sources = source_rows(exporter, [b], refinement['effects'])[b]
                modifiers = refinement.get('effect_modifiers', [])
                records = []
                for rule in exporter.rules(b):
                    updates = [m for m in modifiers if m['rule'] == rule.name]
                    bound = rule_entry(exporter, b, rule, offset, sources, 'refinement', updates)
                    if updates:
                        bound['origin'] = 'refinement_modifier'
                    records.append(bound)
                entries.append(key | {'refinement': name, 'rules': records})
    return {'index_version': 1, 'schema_version': facts['schema_version'], 'game_version': facts['game_version'],
            'vocabulary': VOCABULARY, 'entries': entries}
