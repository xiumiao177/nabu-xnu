#!/usr/bin/env python3
"""Make ShengBootMemoryDxe wait for the graphics console before it runs.

Observed: with the halt wrapper in place the device stops reset-looping and sits
on a black screen - the driver is dispatched, but so early ([Depex] TRUE) that
gST->ConOut is not connected yet, so nothing it prints can be seen. Halting then
also keeps BDS from ever bringing the console up, which is why the panel stays
black forever.

Depending on gEfiGraphicsOutputProtocolGuid instead pushes the driver past GOP
installation, which is exactly the point where the panel can display text.

Usage: python3 infpatch.py [path-to-ShengBootMemoryDxe.inf]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.inf',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.inf',
]

OLD_DEPEX = '[Depex]\n  TRUE'
NEW_DEPEX = '[Depex]\n  gEfiGraphicsOutputProtocolGuid'

OLD_PROTO = '  gEfiBlockIoProtocolGuid                       ## PRODUCES'
NEW_PROTO = ('  gEfiBlockIoProtocolGuid                       ## CONSUMES\n'
             '  gEfiGraphicsOutputProtocolGuid                ## CONSUMES')


def pick():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('infpatch: ShengBootMemoryDxe.inf not found')

    src = open(path).read()
    if 'gEfiGraphicsOutputProtocolGuid' in src:
        print('infpatch: already depends on GOP')
        return

    if OLD_PROTO not in src:
        sys.exit('infpatch: [Protocols] anchor missing')
    src = src.replace(OLD_PROTO, NEW_PROTO, 1)

    if OLD_DEPEX not in src:
        sys.exit('infpatch: [Depex] anchor missing')
    src = src.replace(OLD_DEPEX, NEW_DEPEX, 1)

    open(path, 'w').write(src)
    print('infpatch: ShengBootMemoryDxe now waits for GOP before running')


if __name__ == '__main__':
    main()
