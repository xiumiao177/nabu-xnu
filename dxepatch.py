#!/usr/bin/env python3
"""Add the complete UniXNU load chain to the xiaomi-nabu DXE configuration.

aloha-guacamole.patch adds four components to oneplus-guacamole's DXE.dsc.inc
and DXE.inc, but the identical change was never made for xiaomi-nabu. Without
them the nabu firmware contains no UniXNU loader at all: ShengBootMemoryDxe
finds nothing (it isn't there), UniXNU never runs, and BDS simply falls through
to the ESP's Windows boot manager.

The four components, matching guacamole exactly:

  AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.inf
  UniXNUPkg/Application/UniXNU/UniXNU.inf
  UniXNUPkg/Driver/UniXNUDxe/UniXNUDxe.inf
  DarwinBootPkg/Driver/DarwinBoot.inf

DXE.dsc.inc feeds [Components] (what gets built); DXE.inc feeds the FDF INF list
(what gets packed into the firmware volume). Both are required.

Usage: python3 dxepatch.py [--base base]
"""
import os
import sys

DEV = 'uefi/Platforms/SurfaceDuo1Pkg/Device/xiaomi-nabu'

COMPONENTS = [
    'AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.inf',
    'UniXNUPkg/Application/UniXNU/UniXNU.inf',
    'UniXNUPkg/Driver/UniXNUDxe/UniXNUDxe.inf',
    'DarwinBootPkg/Driver/DarwinBoot.inf',
]

HEADER_DSC = '\n#\n# UniXNU load chain (mirrors the guacamole device config)\n#\n'
HEADER_FDF = '\n#\n# UniXNU load chain\n#\n'


def patch_dsc(path):
    src = open(path).read()
    if 'ShengBootMemoryDxe' in src:
        print(f'  {path}: already patched')
        return
    add = HEADER_DSC + ''.join(f'{c}\n' for c in COMPONENTS)
    if not src.endswith('\n'):
        src += '\n'
    open(path, 'w').write(src + add)
    print(f'  {path}: +{len(COMPONENTS)} components')


def patch_fdf(path):
    src = open(path).read()
    if 'ShengBootMemoryDxe' in src:
        print(f'  {path}: already patched')
        return
    add = HEADER_FDF + ''.join(f'INF {c}\n' for c in COMPONENTS)
    if not src.endswith('\n'):
        src += '\n'
    open(path, 'w').write(src + add)
    print(f'  {path}: +{len(COMPONENTS)} INF entries')


def main():
    base = 'base'
    for i, a in enumerate(sys.argv):
        if a == '--base' and i + 1 < len(sys.argv):
            base = sys.argv[i + 1]

    dev = os.path.join(base, DEV)
    if not os.path.isdir(dev):
        sys.exit(f'dxepatch: {dev} not found')

    dsc = os.path.join(dev, 'DXE.dsc.inc')
    fdf = os.path.join(dev, 'DXE.inc')
    if not os.path.exists(dsc) or not os.path.exists(fdf):
        sys.exit('dxepatch: DXE.dsc.inc / DXE.inc missing')

    patch_dsc(dsc)
    patch_fdf(fdf)

    # 打印确认
    for f in (dsc, fdf):
        print(f'--- {os.path.basename(f)} tail ---')
        for line in open(f).read().splitlines()[-6:]:
            print('   ', line)


if __name__ == '__main__':
    main()
