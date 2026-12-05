"""Client merchant, goods, and encounter rows used by the chance encyclopedia."""

from card_tables import load_records


MERCHANT_FIELDS = (
    ('name_key', 's'), ('description_key', 's'), ('merchant_types', 'I'), ('goods_types', 'I'),
    ('exit_type', 'i'), ('can_exit', 'b'), ('quality', 'i'), ('heroes', 'S'), ('can_refresh', 'b'),
    ('refresh_price', 'i'), ('refresh_count', 'i'), ('refresh_growth_type', 'i'), ('refresh_growth_value', 'i'),
    ('goods_pool_ids', 'I'), ('goods_count', 'i'), ('force_goods_quality', 'i'), ('day_quality_controlled', 'b'),
    ('allow_duplicate_goods', 'b'), ('purchase_limit', 'i'), ('discount', 'i'), ('has_goods_price', 'b'),
    ('immediate_grant', 'b'), ('entry_bonus_effects', 'I'), ('experience', 'i'), ('option_source', 'i'),
    ('pve_event_pool', 'I'), ('filter_by_hero', 'b'), ('tag_filter_all', 'S'), ('tag_filter_any', 'S'),
    ('tag_filter_exclude', 'S'), ('condition_tags', 'S'), ('append_goods_id', 'i'), ('icon_path', 's'),
    ('not_before', 'i'), ('carpet_path', 's'), ('preserve_goods_pool_order', 'b'), ('novice_only', 'b'),
    ('story_key', 's'), ('entrance_icon_type', 'i'), ('show_in_atlas', 'b'),
)

GOODS_FIELDS = (
    ('name_key', 's'), ('goods_type', 'i'), ('quality', 'i'), ('related_id', 'i'), ('tags', 'S'),
    ('price', 'i'), ('show_price', 'b'), ('buff_ids', 'I'), ('pve_quality', 'i'), ('pve_monster_id', 'i'),
    ('pve_day_condition', 's'), ('enchant', 'i'),
)

TABLE_FIELDS = {
    'merchant_pool': MERCHANT_FIELDS,
    'goods': GOODS_FIELDS,
    'goodspool': (('name', 's'), ('goods_ids', 'I'), ('goods_names', 'S')),
    'merchant_hour_schedule': (('day', 'i'), ('hour', 'i'), ('merchant_id', 'i'), ('candidate_kind', 'i'),
                               ('enabled', 'b'), ('comment', 's')),
    'encounter_definition': (('version', 's'), ('merchant_id', 'i'), ('enabled', 'b'), ('start_stage_id', 'i'),
                             ('enter_condition', 's'), ('max_per_run', 'i')),
    'encounter_stage': (('definition_id', 'i'), ('definition_version', 's'), ('stage_id', 'i'), ('enter_condition', 's'),
                        ('operation_id', 'i'), ('success_stage_id', 'i'), ('failure_stage_id', 'i'),
                        ('cancel_stage_id', 'i'), ('action_type', 's'), ('action_ref', 'i'),
                        ('alternative_operation_ids', 'I')),
    'encounter_operation': (('definition_id', 'i'), ('definition_version', 's'), ('price', 'i'),
                            ('uses_per_encounter', 'i'), ('confirm_text_key', 's'), ('allow_cancel', 'b')),
    'encounter_slot': (('operation_id', 'i'), ('slot_key', 's'), ('sort_order', 'i'), ('target_kind', 's'),
                       ('min_count', 'i'), ('max_count', 'i'), ('container_mask', 'i'), ('condition', 's'),
                       ('depends_on_slot', 's'), ('distinct_group', 's')),
    'encounter_action': (('operation_id', 'i'), ('sort_order', 'i'), ('action_type', 's'), ('selector', 's'),
                         ('value', 's'), ('query_template_id', 'i'), ('result_key', 's'), ('on_empty', 's')),
}

UNLOCK_ITEMS = (('chance_type', 's'), ('chance_id', 'i'), ('unlock_stage_id', 'i'), ('enabled', 'b'), ('comment', 's'))
UNLOCK_STAGES = (('stage_name', 's'), ('complete_match_count', 'i'), ('is_full_unlock', 'b'), ('enabled', 'b'), ('comment', 's'))
ASCENSION_ENTRY = (('name_key', 's'), ('description_key', 's'), ('icon_path', 's'), ('quality', 'i'))

COMBAT_FIELDS = {
    'merchant_query': (('merchant_id', 'i'), ('sort_order', 'i'), ('instance_key', 's'), ('query_template_id', 'i'),
                       ('enabled', 'b'), ('comment', 's')),
    'query_template': (('name', 's'), ('enabled', 'b'), ('result_type', 'i'), ('result_ids', 'I'),
                       ('query_rule_id', 'i'), ('batch_policy_id', 'i'), ('fallback_query_id', 'i'), ('comment', 's')),
    'query_rule': (('name', 's'), ('select_mode', 'i'), ('filter_by_hero', 'b'), ('tag_filter_all', 'S'),
                   ('tag_filter_any', 'S'), ('tag_filter_exclude', 'S'), ('quality_policy', 'i'), ('fixed_quality', 'i'),
                   ('comment', 's'), ('grant_enchant', 'i')),
    'query_batch_policy': (('name', 's'), ('duplicate_mode', 'i'), ('exhausted_policy', 'i'),
                           ('exclude_previous_refresh', 'b'), ('comment', 's')),
    'querytemplatetag': (('query_template_id', 'i'), ('tag', 's'), ('enabled', 'b'), ('comment', 's')),
    'queryresultweight': (('scope_tag', 's'), ('result_type', 'i'), ('result_id', 'i'), ('weight', 'i'),
                          ('enabled', 'b'), ('comment', 's')),
    'merchant_candidate_pool': (('merchant_ids', 'I'), ('merchant_weights', 'I')),
    'merchant_candidate_modifier': (('enabled', 'b'), ('priority', 'i'), ('day', 'i'), ('hour', 'i'), ('candidate_kind', 'i'),
                                   ('merchant_id', 'i'), ('hero_id', 'i'), ('operation', 'i'), ('weight_multiplier_permille', 'i'),
                                   ('comment', 's'), ('condition', 's'), ('target_candidate_kind', 'i'),
                                   ('target_merchant_ids', 'I'), ('target_pool_id', 'i'), ('replacement_pool_id', 'i'),
                                   ('condition_comment', 's')),
    'merchant_encounter_rule': (('enabled', 'b'), ('priority', 'i'), ('day', 'i'), ('hour', 'i'), ('candidate_kind', 'i'),
                               ('merchant_id', 'i'), ('fallback_policy', 's'), ('comment', 's')),
}


def read_fields(reader, fields, is_override=False):
    readers = {'i': reader.integer, 's': reader.string, 'b': reader.boolean,
               'I': lambda: reader.list(reader.integer), 'S': lambda: reader.list(reader.string)}
    return {key: readers[kind]() for key, kind in fields if not is_override or reader.boolean()}


def parse_row(reader, fields, modes):
    row = {'id': reader.integer()} | read_fields(reader, fields)
    if modes:
        row.update(appearance_modes_raw=reader.integer(), ascension_order=reader.integer())
        row['ascension_override'] = read_fields(reader, fields, is_override=True) if reader.boolean() else {}
    return row


def load_table(source, name, fields, modes=False):
    return load_records(name, lambda reader: parse_row(reader, fields, modes), source)


def mode_table(source, family, ascension=False):
    prefix = 'tb_ascension_' if ascension else 'tb' if family == 'goodspool' else 'tb_'
    return load_table(source, prefix + family, TABLE_FIELDS[family], modes=True)


def combat_table(source, family, ascension=False):
    compact_names = ('querytemplatetag', 'querymodifier', 'queryresultweight')
    prefix = 'tb_ascension_' if ascension else 'tb' if family in compact_names else 'tb_'
    return load_table(source, prefix + family, COMBAT_FIELDS[family], modes=True)
