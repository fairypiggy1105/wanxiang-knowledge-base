"""Client-side CMonster, CAscensionMonsterOverride and CSkill rows."""


def monster_card(reader):
    return {'card_id': reader.integer(), 'tier': reader.integer(), 'refinement_id': reader.integer()}


def monster_skill(reader):
    return {'skill_id': reader.integer(), 'tier': reader.integer()}


def monster(reader):
    row = {'id': reader.integer()}
    fields = (
        ('remark', reader.string), ('name_key', reader.string), ('quality', reader.integer),
        ('day', reader.integer), ('source_index', reader.integer),
        ('deck', lambda: reader.list(lambda: monster_card(reader))),
        ('skills', lambda: reader.list(lambda: monster_skill(reader))),
        ('max_hp', reader.integer), ('experience_marks', lambda: reader.list(reader.integer)),
        ('gold_marks', lambda: reader.list(reader.integer)),
        ('avatar', reader.integer), ('avatar_frame', reader.integer), ('emoji_group', reader.integer),
        ('board_skin', reader.integer), ('hero', reader.integer), ('carpet_path', reader.string),
        ('story_key', reader.string), ('atlas_visible', reader.boolean),
    )
    row.update((name, read()) for name, read in fields)
    row['appearance_modes_raw'] = reader.integer()
    row['ascension_order'] = reader.integer()
    row['ascension_override'] = ({name: read() for name, read in fields if reader.boolean()}
                                  if reader.boolean() else {})
    return row


def skill(reader):
    return {'id': reader.integer(), 'name_key': reader.string(), 'hero_ids': reader.list(reader.integer),
            'tags': reader.list(reader.integer), 'minimum_tier': reader.integer(),
            'description_key': reader.string(), 'icon': reader.string(), 'buffs': reader.list(reader.integer),
            'atlas_visible': reader.boolean()}
