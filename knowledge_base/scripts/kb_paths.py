"""Relative paths for built knowledge-base data and query indexes."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = Path('data')
ALL_CARDS = DATA / 'cards/全量卡牌.json'
ALL_CARD_INDEX = Path('indexes/全量卡牌语义索引.json')
ALL_SKILLS = DATA / 'skills/功法图鉴.json'
MONSTER_ATLAS = DATA / 'monsters/奇兽图鉴.json'
CHANCE_ATLAS = DATA / 'chances/机缘图鉴.json'
HERO_CATALOG = DATA / 'heroes/角色图鉴.json'

# Read-only fallbacks for roots from before the full catalogs existed.
LEGACY_SWORD_CARDS = DATA / 'cards/剑心卡牌.json'
LEGACY_SWORD_INDEX = Path('indexes/剑心卡牌语义索引.json')
LEGACY_MONSTER_SKILLS = DATA / 'skills/奇兽功法.json'


def data_file(root, relative):
    """Resolve data in this layout or in a pre-migration knowledge-base root."""
    current = root / relative
    if not current.is_file():
        legacy = root / relative.relative_to(DATA)
        if legacy.is_file():
            return legacy
    return current
