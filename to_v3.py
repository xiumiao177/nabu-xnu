#!/usr/bin/env python3
"""Rewrite a v0 Android boot image as a v3 one, in place.

Aloha's Resources/Scripts/mkbootimg.py only implements header version 0, but the
nabu ABL ignores the kernel segment of a v0 image (it accepts it, prints
"Booting OKAY", then never transfers control). v3 is the format nabu actually
boots, so pack as v0 and convert here.

The layout is identical apart from the header: 4096-byte page alignment, no
kernel_addr / ramdisk_addr / tags_addr / page_size fields.

Usage: python3 to_v3.py <boot.img>
"""
import struct
import sys

PAGE = 4096


def pages(x):
    return (x + PAGE - 1) // PAGE * PAGE


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'out/raphael/boot/boot-raphael.img'
    b = open(path, 'rb').read()

    if b[:8] != b'ANDROID!':
        sys.exit('to_v3: not an Android boot image')
    if struct.unpack('<I', b[40:44])[0] == 3:
        print('to_v3: already v3, nothing to do')
        return

    ksize = struct.unpack('<I', b[8:12])[0]
    rsize = struct.unpack('<I', b[16:20])[0]
    if ksize == 0:
        sys.exit('to_v3: empty kernel')

    # v0: header occupies one page; kernel and ramdisk follow, page-aligned
    k = b[PAGE:PAGE + ksize]
    r_off = pages(2048) + pages(ksize)
    r = b[r_off:r_off + rsize]
    if rsize and len(r) != rsize:
        sys.exit(f'to_v3: truncated ramdisk ({len(r)} != {rsize})')

    hdr = bytearray(1580)
    hdr[0:8] = b'ANDROID!'
    struct.pack_into('<I', hdr, 8, ksize)      # kernel_size
    struct.pack_into('<I', hdr, 12, rsize)     # ramdisk_size
    struct.pack_into('<I', hdr, 16, 0)         # os_version
    struct.pack_into('<I', hdr, 20, 1580)      # header_size
    struct.pack_into('<I', hdr, 40, 3)         # header_version

    out = bytearray(hdr)
    out += b'\x00' * (pages(len(out)) - len(out))
    out += k
    out += b'\x00' * (pages(len(out)) - len(out))
    if rsize:
        out += r
        out += b'\x00' * (pages(len(out)) - len(out))

    open(path, 'wb').write(bytes(out))
    print(f'to_v3: {path}: kernel={ksize} ramdisk={rsize} -> {len(out)} bytes, header_version=3')


if __name__ == '__main__':
    main()
