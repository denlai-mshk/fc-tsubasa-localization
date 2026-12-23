import struct
import zlib


def _number(value: int) -> bytes:
    data = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if not value:
            data.append(byte | 0x80)
            return bytes(data)
        data.append(byte)
        value -= 1


def create_patch(source: bytes, target: bytes, metadata: str) -> bytes:
    if len(source) != len(target):
        raise ValueError("this PoC patch writer only supports equal-sized ROMs")
    description = metadata.encode("utf-8")
    patch = bytearray(b"BPS1" + _number(len(source)) + _number(len(target)))
    patch.extend(_number(len(description)) + description)
    position = 0
    while position < len(target):
        start = position
        unchanged = source[position] == target[position]
        while position < len(target) and (source[position] == target[position]) == unchanged:
            position += 1
        patch.extend(_number(((position - start - 1) << 2) | (0 if unchanged else 1)))
        if not unchanged:
            patch.extend(target[start:position])
    patch.extend(struct.pack("<II", zlib.crc32(source), zlib.crc32(target)))
    patch.extend(struct.pack("<I", zlib.crc32(patch)))
    return bytes(patch)


def apply_patch(source: bytes, patch: bytes) -> bytes:
    if len(patch) < 19 or patch[:4] != b"BPS1":
        raise ValueError("invalid BPS header")
    source_crc, target_crc, patch_crc = struct.unpack("<III", patch[-12:])
    if zlib.crc32(patch[:-4]) != patch_crc:
        raise ValueError("BPS patch checksum mismatch")
    if zlib.crc32(source) != source_crc:
        raise ValueError("BPS source checksum mismatch")
    cursor = 4
    footer = len(patch) - 12

    def number() -> int:
        nonlocal cursor
        value, shift = 0, 1
        while cursor < footer:
            byte = patch[cursor]
            cursor += 1
            value += (byte & 0x7F) * shift
            if byte & 0x80:
                return value
            shift <<= 7
            value += shift
        raise ValueError("truncated BPS number")

    if number() != len(source):
        raise ValueError("BPS source size mismatch")
    size = number()
    metadata_size = number()
    cursor += metadata_size
    if cursor > footer:
        raise ValueError("truncated BPS metadata")
    result = bytearray()
    while cursor < footer and len(result) < size:
        command = number()
        length = (command >> 2) + 1
        if len(result) + length > size:
            raise ValueError("BPS command exceeds the target size")
        kind = command & 3
        if kind == 0:
            end = len(result) + length
            if end > len(source):
                raise ValueError("BPS source read exceeds the source size")
            result.extend(source[len(result):end])
        elif kind == 1:
            if cursor + length > footer:
                raise ValueError("truncated BPS target literal")
            result.extend(patch[cursor:cursor + length])
            cursor += length
        else:
            raise ValueError("this PoC verifier only accepts SourceRead/TargetRead BPS commands")
    if len(result) != size or cursor != footer or zlib.crc32(result) != target_crc:
        raise ValueError("BPS target size or checksum mismatch")
    return bytes(result)
