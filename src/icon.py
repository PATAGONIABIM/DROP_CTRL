"""Fuente pura del icono compartido: raster RGBA, DWORD BGRA e ICO en memoria."""

from __future__ import annotations

import struct

ICON_SIZE = 16

_BG = (20, 20, 20, 255)
_BORDER_ON = (250, 250, 250, 255)
_ACCENT_ON = (37, 211, 102, 255)
_INNER_ON = (242, 242, 238, 255)
_BORDER_OFF = (140, 140, 140, 255)
_ACCENT_OFF = (102, 102, 102, 255)
_INNER_OFF = (140, 140, 140, 255)


def badge_rgba(*, connected: bool) -> tuple[tuple[int, int, int, int], ...]:
    """Devuelve 256 tuplas (r, g, b, a) en orden row-major top-down."""
    border = _BORDER_ON if connected else _BORDER_OFF
    accent = _ACCENT_ON if connected else _ACCENT_OFF
    inner = _INNER_ON if connected else _INNER_OFF
    pixels: list[tuple[int, int, int, int]] = []
    for y in range(ICON_SIZE):
        for x in range(ICON_SIZE):
            value = _BG
            if x in (1, ICON_SIZE - 2) or y in (1, ICON_SIZE - 2):
                value = border
            elif 4 <= x <= 11 and 5 <= y <= 10:
                if x in (4, 5) or y in (5, 10):
                    value = inner
            if 10 <= x <= 13 and 10 <= y <= 13:
                value = accent
            pixels.append(value)
    return tuple(pixels)


def badge_bgra_dwords(*, connected: bool) -> tuple[int, ...]:
    """Empaqueta el raster como enteros 0xAARRGGBB para DIBSection top-down."""
    return tuple(
        (alpha << 24) | (red << 16) | (green << 8) | blue
        for red, green, blue, alpha in badge_rgba(connected=connected)
    )


def _build_ico(connected: bool) -> bytes:
    """Construye un ICO de una sola entrada 16x16x32bpp (1150 bytes) en memoria."""
    rgba = badge_rgba(connected=connected)
    xor = bytearray()
    for y in reversed(range(ICON_SIZE)):
        row_offset = y * ICON_SIZE
        for x in range(ICON_SIZE):
            red, green, blue, alpha = rgba[row_offset + x]
            xor.extend((blue, green, red, alpha))

    dib_header = struct.pack(
        "<IiiHHIIiiII",
        40,
        ICON_SIZE,
        ICON_SIZE * 2,
        1,
        32,
        0,
        ICON_SIZE * ICON_SIZE * 4,
        0,
        0,
        0,
        0,
    )
    image = dib_header + bytes(xor) + (b"\x00" * 64)
    return (
        struct.pack("<HHH", 0, 1, 1)
        + struct.pack(
            "<BBBBHHII",
            ICON_SIZE,
            ICON_SIZE,
            0,
            0,
            1,
            32,
            len(image),
            22,
        )
        + image
    )


_FAVICON_CACHE: dict[bool, bytes] = {
    False: _build_ico(False),
    True: _build_ico(True),
}


def favicon_ico_bytes(*, connected: bool) -> bytes:
    """Devuelve bytes ICO cacheados en memoria para el estado indicado."""
    return _FAVICON_CACHE[bool(connected)]
