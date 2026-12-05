from collections import defaultdict


SELF = {'source': {'root': 'Carrier', 'type': 'Root'}}
COOLDOWN_ATTRIBUTES = {'FlatCooldownReduction', 'PercentCooldownReduction'}


def nested_objects(value):
    if isinstance(value, dict):
        yield value
        for member in value.values():
            yield from nested_objects(member)
    elif isinstance(value, (tuple, list)):
        for member in value:
            yield from nested_objects(member)


def self_passive(rule, args):
    return (rule.event == 'Passive' and not rule.conditions
            and args.get('targets') == SELF and args.get('lifetime') in (None, 'WhileBuffExists'))


def expression(args):
    if 'valueRef' in args:
        return {'type': 'ValueRef', 'ref': args['valueRef']}
    return args.get('value')


def uses_value(data, name):
    return data.get('valueRef') == name or any(
        obj.get('type') == 'ValueRef' and obj.get('params', obj).get('ref') == name
        for obj in nested_objects(data))


def matching_value_filters(exporter, base_ids, enchant_id, attributes, offset):
    """Resolve only an existing named parameter used by the matched operation."""
    changed = defaultdict(dict)
    evidence = []
    for rule in exporter.rules(enchant_id):
        for action, args in rule.actions:
            if action != 'ModifyValue':
                continue
            filters = args.get('valueFilter', {})
            name = filters.get('valueKey')
            targets = []
            for buff_id in base_ids:
                values = exporter.values(buff_id)
                if (filters.get('sourceBuffId', buff_id) != buff_id or name not in values
                        or filters.get('valueKind', values[name]['type']) != values[name]['type']):
                    continue
                rules = exporter.rules(buff_id)
                operation = filters.get('operation')
                candidates = [action for rule in rules for kind, action in rule.actions if kind == operation]
                if exporter.include_nested_value_filters and operation is None and filters.get('sourceBuffId') == buff_id:
                    candidates = [args for rule in rules for _, args in (*rule.conditions, *rule.actions)]
                if any(all(action.get(key) == filters[key] for key in ('stat', 'attribute') if key in filters)
                       and (uses_value(action, name) if exporter.include_nested_value_filters else action.get('valueRef') == name)
                       for action in candidates):
                    targets.append(buff_id)
            source = {'source_buff_id': enchant_id, 'rule': rule.name, 'event': rule.event,
                      'operation': filters.get('operation'), 'mode': args.get('mode')}
            for key in ('stat', 'attribute'):
                if key in filters:
                    source[key] = filters[key]
            if 'valueKey' in filters:
                source['parameter'] = filters['valueKey']
            if 'sourceBuffId' in filters:
                source['target_buff_id'] = filters['sourceBuffId']
            if len(targets) == 1 and self_passive(rule, args) and args.get('mode') == 'Multiply':
                buff_id = targets[0]
                try:
                    factor = exporter.resolve(expression(args), enchant_id, attributes, offset)
                    original = exporter.resolve(exporter.values(buff_id)[name], buff_id, attributes, offset)
                except (ValueError, KeyError, TypeError, AssertionError, ZeroDivisionError):
                    factor = original = None
                if type(factor) in (int, float) and type(original) in (int, float) and name not in changed[buff_id]:
                    changed[buff_id][name] = {'type': 'Constant', 'value': factor * original}
                    source.update(target_buff_id=buff_id, factor=factor, status='resolved_parameter')
                    evidence.append(source)
                    continue
            source.update(status='text_only', reason='未能把效果修正唯一定位到一个可独立计算的参数，或生效依赖事件。')
            evidence.append(source)
    return dict(changed), evidence
