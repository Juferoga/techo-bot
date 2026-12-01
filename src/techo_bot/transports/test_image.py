import struct
import zlib

SIZE = 64
SQUARE = 8
DARK = bytes((40, 80, 120))
LIGHT = bytes((220, 230, 240))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def generate_test_png() -> bytes:
    rows = b"".join(
        b"\x00" + b"".join(DARK if (x // SQUARE + y // SQUARE) % 2 else LIGHT for x in range(SIZE))
        for y in range(SIZE)
    )
    header = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(rows))
        + _chunk(b"IEND", b"")
    )
