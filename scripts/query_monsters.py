"""Read-only queries for PvE encounters and the skill catalog."""

from export_monsters import MONSTER_FILE, QUALITY_NAMES
from export_skills import CATALOG_FILE
from kb_paths import LEGACY_MONSTER_SKILLS, data_file


def add_parser(commands, tier_number, limit_number):
    def add_filters(cmd):
        cmd.add_argument('--day', type=int)
        cmd.add_argument('--mode', choices=['atlas', 'ascension'], default='atlas')
        cmd.add_argument('--visibility', choices=['visible', 'hidden', 'all'], default='visible')
        cmd.add_argument('--limit', type=limit_number, default=20)
        cmd.add_argument('--skill-effects', action='store_true')

    single = commands.add_parser('monster', help='按名字或 ID 查野怪详情')
    single.add_argument('identifier')
    add_filters(single)
    search = commands.add_parser('monsters', help='按天数、品阶、奖励或阵容查奇兽')
    add_filters(search)
    search.add_argument('--quality', choices=QUALITY_NAMES[1:])
    search.add_argument('--hp-max', type=int)
    search.add_argument('--min-gold', type=int)
    search.add_argument('--min-experience', type=int)
    search.add_argument('--card', action='append', default=[], help='阵容包含的卡名或 ID，可多次指定')
    search.add_argument('--skill', action='append', default=[], help='阵容包含的功法名或 ID')
    search.add_argument('--detail', action='store_true', help='在列表中展开卡组和功法')
    def add_skill_filters(cmd, visibility):
        cmd.add_argument('--faction', help='道统名称或客户端 ID，如剑心或 1002')
        cmd.add_argument('--tier', type=tier_number)
        cmd.add_argument('--visibility', choices=['visible', 'hidden', 'all'], default=visibility)
        cmd.add_argument('--limit', type=limit_number, default=10)

    powers = commands.add_parser('skill', help='按名称或 ID 查询功法效果')
    powers.add_argument('identifier')
    add_skill_filters(powers, 'all')
    catalog = commands.add_parser('skills', help='按道统、阶位和效果关键词筛选功法')
    add_skill_filters(catalog, 'visible')
    catalog.add_argument('--keyword', action='append', default=[], help='匹配名称或当前筛选阶位的效果，可多次指定')
    catalog.add_argument('--detail', action='store_true', help='在列表中展开各阶效果')


def contains_all(entries, tokens, id_key):
    keys = {value for entry in entries for value in (entry['name'], str(entry[id_key]))}
    return set(tokens) <= keys


def list_row(row, detail, skills):
    if detail:
        if skills:
            return row | {'skills': [entry | {'effects': skills[entry['skill_id'], entry['tier']]['effects']}
                                     for entry in row['skills']]}
        return row
    fields = ('id', 'name', 'day', 'config_set', 'quality_name', 'max_hp', 'rewards', 'atlas_visible')
    return {key: row[key] for key in fields} | {'cards_count': len(row['deck']), 'skills_count': len(row['skills'])}


def truncate(rows, limit):
    return {'matched_count': len(rows), 'returned_count': min(len(rows), limit), 'truncated': len(rows) > limit}


def read_skills(root, read_json):
    catalog = data_file(root, CATALOG_FILE)
    return read_json(catalog if catalog.is_file() else data_file(root, LEGACY_MONSTER_SKILLS))


def run_skill_query(args, data):
    faction = None
    if args.faction:
        faction = next((row['id'] for row in data.get('factions', [])
                        if args.faction in (str(row['id']), row['name'])), None)
        if faction is None:
            raise ValueError(f'查询数据中找不到道统 {args.faction!r}。')
    exact = args.command == 'skill'
    keywords = [] if exact else args.keyword
    detail = exact or args.detail
    matches = []
    for row in data['skills']:
        if ((exact and args.identifier not in (row['name'], str(row['id'])))
                or (faction is not None and faction not in row['faction_ids'])
                or (args.visibility != 'all' and row['atlas_visible'] != (args.visibility == 'visible'))):
            continue
        tiers = [tier for tier in row['tiers'] if args.tier is None or args.tier == tier['tier']]
        if not tiers:
            continue
        searchable = [row['name'], *(effect['text'] for tier in tiers for effect in tier['effects'])]
        if not all(any(word.casefold() in text.casefold() for text in searchable) for word in keywords):
            continue
        if detail:
            matches.append(row | {'tiers': tiers})
        else:
            fields = ('id', 'name', 'faction_ids', 'minimum_tier', 'minimum_tier_name', 'atlas_visible',
                      'atlas_price_gold')
            matches.append({key: row[key] for key in fields if key in row}
                           | {'tier_names': [tier['tier_name'] for tier in tiers]})
    return truncate(matches, args.limit) | {'scope': data['scope'], 'skills': matches[:args.limit]}


def run_encounter_query(args, read_json):
    if args.command in ('skill', 'skills'):
        data = read_skills(args.root, read_json)
        return data, run_skill_query(args, data)
    data = read_json(data_file(args.root, MONSTER_FILE))
    detail = args.command == 'monster' or args.detail or args.skill_effects
    related = {}
    if args.skill_effects:
        powers = read_skills(args.root, read_json)
        if powers['game_version'] != data['game_version']:
            raise ValueError('奇兽与功法的游戏版本不一致。')
        related = {(skill['id'], tier['tier']): tier for skill in powers['skills'] for tier in skill['tiers']}
    matches = []
    for row in data['monsters']:
        if row['config_set'] != args.mode or (args.day is not None and args.day != row['day']):
            continue
        if args.visibility != 'all' and row['atlas_visible'] != (args.visibility == 'visible'):
            continue
        if args.command == 'monster':
            if args.identifier not in (row['name'], str(row['id'])):
                continue
        elif ((args.quality and row['quality_name'] != args.quality)
              or (args.hp_max is not None and row['max_hp'] > args.hp_max)
              or (args.min_gold is not None and row['rewards']['gold'] < args.min_gold)
              or (args.min_experience is not None and row['rewards']['experience'] < args.min_experience)
              or not contains_all(row['deck'], args.card, 'card_id')
              or not contains_all(row['skills'], args.skill, 'skill_id')):
            continue
        matches.append(row)
    return data, truncate(matches, args.limit) | {
        'config_set': args.mode, 'monsters': [list_row(row, detail, related) for row in matches[:args.limit]]}
