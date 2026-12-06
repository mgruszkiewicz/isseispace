#!/usr/bin/env python3
"""Strip privacy-sensitive metadata (GPS, camera info, ...) from images.

JPEG: drops EXIF/XMP (APP1) and IPTC (APP13) segments losslessly (no re-encoding).
      If the image had an EXIF orientation other than "normal", a minimal EXIF
      block holding only the orientation is written back, so it is not rotated.
PNG:  drops the eXIf chunk.

Usage:
  scripts/strip-image-metadata.py --all        # every image under assets/ and static/
  scripts/strip-image-metadata.py FILE...      # specific files (used by pre-commit)
  add --check to only report, without modifying anything
"""
import os, struct, sys

EXTS = ('.jpg', '.jpeg', '.png')
ROOTS = ('assets', 'static')


def exif_orientation(body):
    """body = APP1 payload starting with b'Exif\\0\\0'. Returns orientation or 1."""
    try:
        t = body[6:]
        e = '<' if t[:2] == b'II' else '>'
        off = struct.unpack(e + 'I', t[4:8])[0]
        n = struct.unpack(e + 'H', t[off:off + 2])[0]
        for k in range(n):
            ent = t[off + 2 + 12 * k: off + 14 + 12 * k]
            if struct.unpack(e + 'H', ent[:2])[0] == 0x0112:
                return struct.unpack(e + 'H', ent[8:10])[0]
    except Exception:
        pass
    return 1


def orientation_exif(o):
    tiff = b'MM\x00\x2a\x00\x00\x00\x08' + struct.pack('>H', 1) + \
        struct.pack('>HHIHH', 0x0112, 3, 1, o, 0) + b'\x00\x00\x00\x00'
    body = b'Exif\x00\x00' + tiff
    return b'\xff\xe1' + struct.pack('>H', len(body) + 2) + body


def clean_jpeg(d):
    if d[:2] != b'\xff\xd8':
        return d, []
    out = bytearray(d[:2]); i = 2; removed = []; orient = 1
    while i + 4 <= len(d) and d[i] == 0xFF:
        m = d[i + 1]
        if m == 0xDA:  # start of scan: rest is image data
            break
        L = struct.unpack('>H', d[i + 2:i + 4])[0]
        seg = d[i:i + 2 + L]
        if m == 0xE1:
            removed.append('EXIF/XMP')
            if seg[4:10] == b'Exif\x00\x00':
                orient = exif_orientation(seg[4:])
        elif m == 0xED:
            removed.append('IPTC')
        else:
            out += seg
        i += 2 + L
    if not removed:
        return d, []
    out += d[i:]
    if orient not in (0, 1):
        # put the orientation back right after the JFIF/APP0 header, if any
        pos = 2
        if out[2:4] == b'\xff\xe0':
            pos = 4 + struct.unpack('>H', bytes(out[4:6]))[0]
        out[pos:pos] = orientation_exif(orient)
    return bytes(out), removed


def clean_png(d):
    if d[:8] != b'\x89PNG\r\n\x1a\n':
        return d, []
    out = bytearray(d[:8]); i = 8; removed = []
    while i < len(d):
        L = struct.unpack('>I', d[i:i + 4])[0]
        t = d[i + 4:i + 8]
        chunk = d[i:i + 12 + L]
        if t == b'eXIf':
            removed.append('eXIf')
        else:
            out += chunk
        i += 12 + L
    return bytes(out), removed


def clean(path, check=False):
    d = open(path, 'rb').read()
    low = path.lower()
    new, removed = clean_jpeg(d) if low.endswith(('.jpg', '.jpeg')) else clean_png(d)
    if removed and not check:
        open(path, 'wb').write(new)
    return removed


def main(argv):
    check = '--check' in argv
    args = [a for a in argv if a != '--check']
    if '--all' in args:
        files = [os.path.join(r, f) for root in ROOTS if os.path.isdir(root)
                 for r, _, fs in os.walk(root) for f in fs]
    else:
        files = args
    files = [f for f in files if f.lower().endswith(EXTS) and os.path.isfile(f)]
    changed = []
    for f in files:
        removed = clean(f, check)
        if removed:
            changed.append(f)
            print(('would strip' if check else 'stripped') + f' {", ".join(removed)}: {f}')
    return 1 if (check and changed) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
