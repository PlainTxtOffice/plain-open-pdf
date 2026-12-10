"""Writes the source pictures the JPEG 2000 test files were made from.

Each sample comes from `sample`, which `src/filter/jpx_tests.rs` repeats, so a
file that loses nothing can be checked against the formula. See README.md
for the commands that made the test files from these pictures.
"""


def sample(x, y, c):
    t = (x * 4 + y * 3 + c * 50) % 510
    v = t if t <= 255 else 510 - t
    if (x // 8 + y // 8) % 2 == 0:
        v = min(v + 30, 255)
    if (x * 7 + y * 13 + c) % 11 == 0:
        v ^= 0x15
    return v


def write(name, width, height, channels, deep=False):
    body = bytearray()
    for y in range(height):
        for x in range(width):
            for c in range(channels):
                v = sample(x, y, c)
                if deep:
                    v = v * 257 ^ (x * 31 + y * 17) & 0xFF
                    body += bytes([v >> 8, v & 255])
                else:
                    body.append(v)
    head = b"P5" if channels == 1 else b"P6"
    with open(name, "wb") as file:
        file.write(head + b"\n%d %d\n%d\n" % (width, height, 65535 if deep else 255))
        file.write(bytes(body))


write("gray-37x29.pgm", 37, 29, 1)
write("rgb-40x30.ppm", 40, 30, 3)
write("deep-40x30.pgm", 40, 30, 1, deep=True)
write("gray-1x1.pgm", 1, 1, 1)
