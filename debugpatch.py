#!/usr/bin/env python3
"""Route EDK2 DEBUG() output to the graphical console instead of UART.

The Aloha platform binds DebugUartLib (CranePkg/Library/DebugUartLib) and the
default DebugLib resolves to the UART-serialised one, so every DEBUG() in the
firmware goes out a physical UART pin that nabu does not expose. The device then
looks completely silent even though the firmware runs fine.

Overriding DebugLib with UefiDebugLibConOut makes DEBUG() write to the GOP
framebuffer - the same console Windows uses - so the diagnostics become visible
on the panel.

Usage: python3 debugpatch.py [path-to-SurfaceDuo1NoSb.dsc]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/SurfaceDuo1Pkg/SurfaceDuo1NoSb.dsc',
    'uefi/Platforms/SurfaceDuo1Pkg/SurfaceDuo1NoSb.dsc',
]

LINE = '  DebugLib|MdePkg/Library/UefiDebugLibConOut/UefiDebugLibConOut.inf\n'
ANCHOR = '[LibraryClasses.common]\n'


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if not path:
        for c in CANDIDATES:
            if os.path.exists(c):
                path = c
                break
    if not path or not os.path.exists(path):
        sys.exit('debugpatch: SurfaceDuo1NoSb.dsc not found')

    src = open(path).read()
    if 'UefiDebugLibConOut' in src:
        print('debugpatch: already routed to ConOut')
        return
    if ANCHOR not in src:
        sys.exit('debugpatch: [LibraryClasses.common] anchor missing')

    src = src.replace(ANCHOR, ANCHOR + LINE, 1)

    # 提高 DEBUG 打印级别，确保 DEBUG_ERROR 之外的信息也能出来
    pcd_anchor = '[PcdsFixedAtBuild.common]\n'
    if pcd_anchor in src and 'PcdDebugPrintErrorLevel' not in src:
        src = src.replace(
            pcd_anchor,
            pcd_anchor + '  gEfiMdePkgTokenSpaceGuid.PcdDebugPrintErrorLevel|0x8000004F\n',
            1,
        )

    open(path, 'w').write(src)
    print('debugpatch: DebugLib -> UefiDebugLibConOut in', path)


if __name__ == '__main__':
    main()
