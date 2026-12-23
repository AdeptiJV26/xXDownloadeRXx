"""Soft glowing balls for the reactor. Tk ovals have jagged edges and snap to whole pixels; these small images have
smooth edges, a see-through halo and can sit a fraction of a pixel off, so slow and fast movement both look fluid."""
import base64
import math
import struct
import zlib

import tkinter as tk

SUB = 4                                  # sub-pixel positions per pixel, each way


def _png(size, rgba):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\x00" + bytes(rgba[y * size * 4:(y + 1) * size * 4]) for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def pixels(color, radius, halo, level, fx=0.0, fy=0.0):
    """(size, RGBA bytes) of a ball: white-hot centre, smooth edge, halo fading out. level 0..1 = how visible."""
    half = int(math.ceil(radius + halo)) + 1
    size = half * 2 + 1
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    out = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            d = math.hypot(x - half - fx, y - half - fy)
            body = max(0.0, min(1.0, radius + 0.5 - d))
            fade = max(0.0, 1.0 - max(0.0, d - radius) / halo)
            alpha = body + (1.0 - body) * 0.55 * fade * fade
            if alpha <= 0.0:
                continue
            white = body * max(0.0, 1.0 - d / (radius + 0.5)) * 0.9
            at = (y * size + x) * 4
            out[at:at + 3] = bytes(int(c + (255 - c) * white) for c in rgb)
            out[at + 3] = int(255 * alpha * level)
    return size, out


class Sprites:
    """Makes each ball image once, on first use, and keeps it."""

    def __init__(self, master):
        self.master, self.cache = master, {}

    def place(self, x, y, color, radius, halo, level):
        """(image, whole-pixel x, whole-pixel y) for a ball centred on the exact point x, y."""
        qx, qy = int(round(x * SUB)), int(round(y * SUB))
        ix, iy = qx // SUB, qy // SUB
        key = (color, round(radius * 4), round(halo * 2), max(1, round(level * 12)), qx % SUB, qy % SUB)
        image = self.cache.get(key)
        if image is None:
            if len(self.cache) > 6000:                          # theme / focus changes: start again
                self.cache.clear()
            size, data = pixels(color, key[1] / 4.0, key[2] / 2.0, key[3] / 12.0, key[4] / SUB, key[5] / SUB)
            image = self.cache[key] = tk.PhotoImage(master=self.master, format="png",
                                                    data=base64.b64encode(_png(size, data)).decode("ascii"))
        return image, ix, iy
