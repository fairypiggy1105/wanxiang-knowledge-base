import argparse
import io
import re
import shutil
import struct
from pathlib import Path


def c_string(stream):
    raw = bytearray()
    while (char := stream.read(1)) != b'\0':
        if not char:
            raise EOFError('unterminated string')
        raw.extend(char)
    return raw.decode('utf-8')


def read_struct(stream, layout):
    return struct.unpack(layout, stream.read(struct.calcsize(layout)))


def align(stream, multiple):
    stream.seek(-stream.tell() % multiple, 1)


def decompress(data, expected, kind):
    if kind == 0:
        if len(data) != expected:
            raise ValueError('invalid uncompressed block length')
        return data
    if kind not in (2, 3):
        raise ValueError(f'unsupported compression {kind}')

    output = bytearray()
    index = 0
    while index < len(data):
        token = data[index]
        index += 1
        literal_length = token >> 4
        if literal_length == 15:
            while True:
                extra = data[index]
                index += 1
                literal_length += extra
                if extra != 255:
                    break
        output.extend(data[index:index + literal_length])
        index += literal_length
        if index == len(data):
            break

        offset = int.from_bytes(data[index:index + 2], 'little')
        index += 2
        if not 0 < offset <= len(output):
            raise ValueError('invalid LZ4 offset')
        match_length = (token & 15) + 4
        if match_length == 19:
            while True:
                extra = data[index]
                index += 1
                match_length += extra
                if extra != 255:
                    break
        pattern = output[-offset:]
        full, tail = divmod(match_length, offset)
        output.extend(pattern * full + pattern[:tail])

    if len(output) != expected:
        raise ValueError(f'expected {expected} decompressed bytes, got {len(output)}')
    return bytes(output)


def bundle_files(bundle):
    stream = io.BytesIO(bundle)
    if c_string(stream) != 'UnityFS':
        raise ValueError('expected a UnityFS archive')
    version, = read_struct(stream, '>I')
    c_string(stream)
    c_string(stream)
    size, packed_index_size, index_size, flags = read_struct(stream, '>QIII')
    if version >= 7:
        align(stream, 16)
    if flags & 0x80:
        position = stream.tell()
        stream.seek(size - packed_index_size)
        packed_index = stream.read(packed_index_size)
        stream.seek(position)
    else:
        packed_index = stream.read(packed_index_size)
    if flags & 0x200:
        align(stream, 16)

    index = io.BytesIO(decompress(packed_index, index_size, flags & 0x3f))
    index.read(16)
    blocks, = read_struct(index, '>I')
    content = bytearray()
    for _ in range(blocks):
        block_size, packed_size, block_flags = read_struct(index, '>IIH')
        content.extend(decompress(stream.read(packed_size), block_size, block_flags & 0x3f))

    node_count, = read_struct(index, '>I')
    for _ in range(node_count):
        offset, length, _flags = read_struct(index, '>QQI')
        name = c_string(index)
        yield name, bytes(content[offset:offset + length])


def text_asset_candidates(content):
    for match in re.finditer(rb'\b(?:tb[a-zA-Z0-9_]+|buff_logic\.bin)\b', content):
        start, end = match.span()
        if start < 4 or struct.unpack_from('<I', content, start - 4)[0] != end - start:
            continue
        size_offset = (end + 3) & ~3
        length, = struct.unpack_from('<I', content, size_offset)
        data_start = size_offset + 4
        if 0 < length <= len(content) - data_start:
            yield match[0].decode(), content[data_start:data_start + length]


def selected_assets(path, required):
    found = {}
    for _, content in bundle_files(path.read_bytes()):
        for name, payload in text_asset_candidates(content):
            if name not in required:
                continue
            if name in found and found[name] != payload:
                raise ValueError(f'{path}: ambiguous asset {name}')
            found[name] = payload
    if set(found) != required:
        raise ValueError(f'{path}: missing assets {sorted(required - found.keys())}')
    return found


def main():
    parser = argparse.ArgumentParser(description='从本地客户端 UnityFS 包提取知识库所需的表')
    parser.add_argument('--config-bundle', type=Path, required=True)
    parser.add_argument('--effect-bundle', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--enums', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assets = selected_assets(args.config_bundle, {'tbcard', 'tbcomp', 'tbbufflogic', 'tblang'})
    assets.update(selected_assets(args.effect_bundle, {'buff_logic.bin'}))
    args.output.mkdir(parents=True, exist_ok=False)
    for name, content in assets.items():
        (args.output / f'{name}.bytes').write_bytes(content)
    shutil.copyfile(args.manifest, args.output / args.manifest.name)
    shutil.copyfile(args.enums, args.output / 'types.txt')
    print(f'{len(assets)} assets extracted')


if __name__ == '__main__':
    main()
