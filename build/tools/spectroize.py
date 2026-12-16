#!/usr/bin/env python3
"""Bring a classic stylesheet's lines onto the Spectro tokens (1.0.365): the same mechanical
changes the Spectro look made to acme's stylesheet - a colour of the classic palette becomes its
token (or a color-mix of it), a type size goes to the scale, a radius to 4/6/12/999, no capitals.
Used once to settle the merge of the Spectro look onto otp.css and to make hload.css's copy;
tools/ui_lint.py says what is left for a hand."""
import re
import sys

SIZES = [10, 12, 13, 16, 19, 22, 27, 32, 40, 48]
TOKENS = {                                   # the classic palette, by its RGB
    'ok': [(63, 185, 80)], 'warn': [(210, 153, 34)], 'crit': [(248, 81, 73), (255, 155, 147)],
    'info': [(88, 166, 255)], 'accent': [(76, 141, 255), (31, 111, 235), (56, 139, 253)],
    'violet': [(163, 113, 247), (178, 139, 249)], 'load': [(240, 136, 62)],
    'line': [(38, 44, 55), (58, 67, 84), (48, 54, 61)], 'tx-dim': [(139, 148, 163), (139, 148, 158), (138, 148, 166)],
    'tx': [(230, 233, 239), (201, 209, 217)], 'tx-mut': [(91, 100, 114), (130, 139, 155)],
    'bg': [(13, 17, 23)], 'panel': [(22, 27, 34)], 'panel2': [(28, 34, 43)],
}
BY_RGB = {rgb: k for k, v in TOKENS.items() for rgb in v}


def rgb_of_hex(h):
    h = h.lstrip('#')
    if len(h) in (3, 4):
        h = ''.join(c * 2 for c in h[:3]) + (h[3] * 2 if len(h) == 4 else '')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = int(h[6:8], 16) / 255 if len(h) == 8 else None
    return (r, g, b), a


def nearest(rgb):
    best = min(BY_RGB, key=lambda c: sum((x - y) ** 2 for x, y in zip(c, rgb)))
    return BY_RGB[best]


def colour(rgb, a):
    if rgb == (0, 0, 0):
        tok = 'shadow'
    elif rgb == (255, 255, 255):
        tok = 'tx' if a is not None else 'on-solid'
    else:
        tok = BY_RGB.get(rgb) or nearest(rgb)
    if a is None or a >= 0.995:
        return 'var(--%s)' % tok
    return 'color-mix(in oklch, var(--%s) %d%%, transparent)' % (tok, round(a * 100))


def size(px):
    """As the Spectro look took acme's: 11-12.5 to 12, 13-15 to 13, 17 to 16, 18 to 19, 26 to 27."""
    for top, to in ((10.5, 10), (12.75, 12), (15.5, 13), (17.5, 16), (20.5, 19), (24.5, 22),
                    (29.5, 27), (36, 32), (44, 40)):
        if px < top:
            return to
    return 48


def radius(px):
    if px == 0:
        return 0
    if px >= 50:
        return 999
    if px <= 5:
        return 4
    return 6 if px <= 10 else 12


def line(s):
    if 'ui-lint: keep' in s:
        return s
    s = re.sub(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)',
               lambda m: colour((int(m[1]), int(m[2]), int(m[3])), float(m[4]) if m[4] else None), s)
    s = re.sub(r'#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3,4}\b(?![\w-])',
               lambda m: colour(*rgb_of_hex(m[0])), s)
    s = re.sub(r'\b(color|background|border-color|fill|stroke)\s*:\s*white\b', r'\1:var(--on-solid)', s)
    s = re.sub(r'(font-size\s*:\s*)([\d.]+)px', lambda m: '%s%dpx' % (m[1], size(float(m[2]))), s)
    s = re.sub(r'(\bfont\s*:\s*(?:italic\s+)?(?:\d{3}\s+)?)([\d.]+)px',
               lambda m: '%s%dpx' % (m[1], size(float(m[2]))), s)
    s = re.sub(r'(border(?:-(?:top|bottom)-(?:left|right))?-radius\s*:\s*)([^;}!]+)',
               lambda m: m[1] + re.sub(r'(\d+(?:\.\d+)?)px',
                                       lambda n: '%dpx' % radius(float(n[1])), m[2]), s)
    s = re.sub(r'\s*text-transform\s*:\s*uppercase\s*;?', ';', s)
    s = s.replace(';;', ';').replace('{;', '{')
    s = re.sub(r'ui-monospace,\s*SFMono-Regular,\s*Menlo,\s*(?:Consolas,\s*)?monospace', 'var(--mono)', s)
    s = s.replace('-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif', 'var(--face)')
    s = s.replace('color-mix(in srgb,', 'color-mix(in oklch, ')
    return s


if __name__ == '__main__':
    sys.stdout.write(''.join(line(x) for x in sys.stdin.readlines()))
