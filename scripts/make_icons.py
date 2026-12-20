"""Draw the 米缸 app icons as PNGs with only the standard library."""
import math
import struct
import sys
import zlib
from pathlib import Path

BG = (196, 90, 44)       # 瓦缸色
JAR = (250, 243, 230)    # 米白
RICE = (255, 255, 255)
LINE = (120, 52, 24)


def png(path: Path, size: int, pixels) -> None:
    raw = b"".join(b"\x00" + bytes(c for px in row for c in px) for row in pixels)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def draw(size: int):
    s = size / 100  # design on a 100x100 grid, content inside the 80% maskable safe zone
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            u, v = x / s, y / s
            c = BG
            # jar body: ellipse-ish pot
            if ((u - 50) / 26) ** 2 + ((v - 60) / 22) ** 2 <= 1:
                c = JAR
            # jar neck
            if 34 <= u <= 66 and 34 <= v <= 44:
                c = JAR
            # rim
            if 30 <= u <= 70 and 30 <= v <= 35:
                c = LINE
            # rice dome peeking above rim
            if ((u - 50) / 18) ** 2 + ((v - 30) / 8) ** 2 <= 1 and v < 30:
                c = RICE
            # band on the jar
            if abs(v - 58) <= 1.4 and ((u - 50) / 26) ** 2 + ((v - 60) / 22) ** 2 <= 1:
                c = LINE
            row.append(c)
        rows.append(row)
    return rows


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "app/static/icons")
    for n in (180, 192, 512):
        png(out / f"icon-{n}.png", n, draw(n))
        print("wrote", out / f"icon-{n}.png")
