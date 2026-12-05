import bisect
import struct
from dataclasses import dataclass
from pathlib import Path

from card_tables import Reader


class BuffReader(Reader):
    def __init__(self, data, strings):
        super().__init__(data)
        self.strings = strings

    def index(self):
        number = shift = 0
        for _ in range(5):
            byte = self.take(1)[0]
            number |= (byte & 0x7f) << shift
            if byte < 0x80:
                return number
            shift += 7
        raise ValueError('unterminated display index')

    def label(self):
        return self.strings[self.index()]

    def object(self):
        kind = self.take(1)[0]
        if kind <= 2:
            return (None, False, True)[kind]
        if kind == 3:
            return {}
        if kind == 4:
            return []
        if kind == 5:
            return struct.unpack('<i', self.take(4))[0]
        if kind == 6:
            return struct.unpack('<d', self.take(8))[0]
        if kind == 7:
            return self.label()
        if kind == 8:
            return {self.label(): self.object() for _ in range(self.index())}
        if kind == 9:
            return [self.object() for _ in range(self.index())]
        raise ValueError(f'unknown value encoding {kind} at {self.pos - 1}')

    def selector(self):
        name, kind, root, relation, combine = (self.label() for _ in range(5))
        source = {'type': kind, **(self.object() or {})}
        for key, value in (('root', root), ('relation', relation), ('combine', combine)):
            if value:
                source[key] = value
        selector = {'source': source}
        filters = []
        for _ in range(self.index()):
            filter_kind, mode = self.label(), self.label()
            args = {'type': filter_kind, **(self.object() or {})}
            if mode:
                args['mode'] = mode
            if filter_kind == 'Tag' and 'match' in args:
                args['tagMatch'] = args.pop('match')
            filters.append(args)
        if filters:
            selector['filters'] = filters
        has_sort = self.index()
        if has_sort == 1:
            selector['sort'] = {'type': self.label(), **(self.object() or {})}
        elif has_sort:
            raise ValueError(f'unsupported selector sort marker: {has_sort}')
        limit = self.object()
        if limit is not None:
            selector['limit'] = limit
        return name, selector


@dataclass(frozen=True)
class Rule:
    name: str
    event: str
    conditions: tuple
    actions: tuple


def expand_selector_refs(value, selectors):
    if isinstance(value, dict):
        return {key if key != 'selectorRef' else 'selector':
                expand_selector_refs(member, selectors) if key != 'selectorRef' else selectors[member]
                for key, member in value.items()}
    if isinstance(value, list):
        return [expand_selector_refs(member, selectors) for member in value]
    return value


class BuffDisplay:
    def __init__(self, path):
        self.raw = Path(path).read_bytes()
        (magic, version, definitions, _, strings, string_start, string_size,
         _, _, _, _, index_start, index_size, self.data_start, data_size) = struct.unpack_from('<15I', self.raw)
        assert magic == 1178881090 and version == 1 and index_size == definitions * 12
        table = BuffReader(self.raw[string_start:string_start + string_size], [])
        self.strings = [table.take(table.index()).decode('utf-8') for _ in range(strings)]
        assert table.pos == string_size
        self.entries = {key: (offset, preset) for key, offset, preset in
                        struct.iter_unpack('<IIi', self.raw[index_start:index_start + index_size])}
        self.offsets = sorted({offset for offset, _ in self.entries.values()} | {data_size})

    def segment(self, key):
        start, _preset = self.entries[key]
        end = self.offsets[bisect.bisect_right(self.offsets, start)]
        return self.raw[self.data_start + start:self.data_start + end]

    def value_section(self, key):
        reader = BuffReader(self.segment(key), self.strings)
        assert reader.label() == 'buff.logic.v1'
        header = reader.take(3)
        if header == b'\0\0\0':
            selectors = dict(reader.selector() for _ in range(reader.index()))
        else:
            # Older skill records retain their existing four-byte header layout.
            reader.take(1)
            selectors = {}
        values = {}
        for _ in range(reader.index()):
            name = reader.label()
            marker = reader.take(1)[0]
            if marker != 1:
                raise ValueError(f'{key} {name} unexpected marker {marker} at {reader.pos}')
            values[name] = {'type': reader.label(), **(reader.object() or {})}
            reader.object()
        return reader, values, selectors

    def values(self, key):
        _, values, selectors = self.value_section(key)
        return expand_selector_refs(values, selectors) if selectors else values

    def rules(self, key):
        reader, _, selectors = self.value_section(key)
        if reader.object() is not None:
            raise ValueError(f'{key}: nonempty definition header')
        rules = []
        for _ in range(reader.index()):
            name, _, _, event = reader.label(), reader.index(), reader.index(), reader.label()
            if not isinstance(reader.object(), dict):
                raise ValueError(f'{key}: unsupported event metadata')
            conditions = tuple((reader.label(), reader.object()) for _ in range(reader.index()))
            actions = tuple((reader.label(), reader.object()) for _ in range(reader.index()))
            if not all(isinstance(data, dict) for _, data in (*conditions, *actions)):
                raise ValueError(f'{key}: rule arguments have an unsupported form')
            if selectors:
                conditions = tuple((kind, expand_selector_refs(data, selectors)) for kind, data in conditions)
                actions = tuple((kind, expand_selector_refs(data, selectors)) for kind, data in actions)
            rules.append(Rule(name, event, conditions, actions))
        if reader.pos != len(reader.data):
            raise ValueError(f'{key}: {len(reader.data) - reader.pos} trailing rule bytes')
        return tuple(rules)
