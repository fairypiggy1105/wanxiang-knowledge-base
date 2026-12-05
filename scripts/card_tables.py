import struct
from pathlib import Path


SWORD_FACTION_ID = 1002


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, length):
        start = self.pos
        self.pos += length
        if length < 0 or self.pos > len(self.data):
            raise ValueError(f'invalid length {length} at {start}')
        return self.data[start:self.pos]

    def uint(self):
        head = self.take(1)[0]
        if head < 0x80:
            return head
        if head < 0xc0:
            return ((head & 0x3f) << 8) | self.take(1)[0]
        if head < 0xe0:
            return ((head & 0x1f) << 16) | int.from_bytes(self.take(2), 'big')
        if head < 0xf0:
            return ((head & 0x0f) << 24) | int.from_bytes(self.take(3), 'big')
        return int.from_bytes(self.take(4), 'big')

    def integer(self):
        value = self.uint()
        return value - (1 << 32) if value >= 1 << 31 else value

    def string(self):
        return self.take(self.uint()).decode('utf-8')

    def boolean(self):
        value = self.take(1)[0]
        if value not in (0, 1):
            raise ValueError(f'invalid boolean {value} at {self.pos - 1}')
        return bool(value)

    def list(self, read):
        return [read() for _ in range(self.uint())]


def load_records(name, read, source):
    data = (Path(source) / f'{name}.bytes').read_bytes()
    reader = Reader(data)
    records = reader.list(lambda: read(reader))
    if reader.pos != len(data):
        raise ValueError(f'{name} parsed {reader.pos} of {len(data)} bytes')
    return records


def card(r):
    return dict(id=r.integer(), name_key=r.string(), hero=r.integer(),
                tags=r.list(r.integer), types=r.list(r.integer), size=r.integer(),
                tier=r.integer(), description_key=r.string(), icon=r.string(),
                components=r.list(r.integer), enchantments=r.list(lambda: (r.integer(), r.integer())),
                icon_path=r.string(), enchant_subject=r.string(), buffs=r.list(r.integer),
                hidden_tags=r.list(r.string), show_in_atlas=r.boolean())


def buff(r):
    return dict(id=r.integer(), name=r.string(), path=r.string(), status=r.string(),
                tags=r.list(r.integer), displays=r.list(lambda: (r.integer(), r.string())))


def component(r):
    return dict(id=r.integer(), component=r.integer(),
                attributes=r.list(lambda: (r.integer(), r.list(r.integer), r.string())))


def hero(r):
    return dict(id=r.integer(), name=r.string(), icon=r.string(), description=r.string(),
                alternate=r.integer(), portrait=r.string(), tag_group=r.string(), order=r.integer(),
                enabled=r.boolean(), skills=r.list(r.integer), color=r.string())


def language(r):
    return (r.string(), r.string(), r.string(), r.string(), r.string())


def enchant(r):
    return dict(id=r.integer(), enchant=r.integer(), enabled=r.boolean(), buff_id=r.integer(),
                condition=r.string(), name=r.string(), description=r.string())


def enum_values(text):
    enums = {}
    current = None
    for line in text.splitlines():
        if line.startswith('TYPE '):
            current = line.split('.')[-1]
        elif ' = ' in line and current:
            label, value = line.strip().split(' = ')
            if label != '__ID__':
                enums.setdefault(current, {})[int(value)] = label
    return enums


if __name__ == '__main__':
    from collections import Counter
    cards = load_records('tbcard', card)
    comps = {row['id']: row for row in load_records('tbcomp', component)}
    buffs = {row['id']: row for row in load_records('tbbufflogic', buff)}
    langs = {row[0]: row[1] for row in load_records('tblang', language)}
    print('cards', Counter((row['hero'], row['show_in_atlas']) for row in cards))
    for target in (120007, 120009, 120011):
        row = next(row for row in cards if row['id'] == target)
        print(langs[row['name_key']], row)
        print('components', [comps.get(key) for key in row['components']])
        for key in row['buffs']:
            related = buffs[key]
            print('buff', key, [(kind, langs.get(text, text)) for kind, text in related['displays']])
    for key, value in langs.items():
        if key.startswith('BATTLE_CARD_TYPE') or key.startswith('BATTLE_CARD_VOLUME') or 'FACTION' in key:
            if len(value) < 100:
                print(key, value)
