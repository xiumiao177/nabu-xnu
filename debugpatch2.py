#!/usr/bin/env python3
"""Make the payload-lookup outcome visible on the panel, without DebugLib.

DebugLib was routed to ConOut but produced nothing, most likely because
ShengBootMemoryDxe has `[Depex] TRUE` and therefore runs before the graphics
console exists. Instead of relying on DEBUG(), call gST->ConOut directly at the
points that matter and Stall afterwards so the text stays on screen long enough
to photograph.

This also stops the boot: after reporting, it parks in a Stall loop rather than
returning EFI_SUCCESS, so the firmware will NOT fall through to the Windows boot
manager. That makes the failure observable instead of silently landing in
Windows.

Usage: python3 debugpatch2.py [path-to-ShengBootMemoryDxe.c]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

HELPER = r'''
/**
  Print a short message on the panel console and keep it there.

  DEBUG() is unusable here: this driver's Depex is TRUE, so it runs early, and
  on this platform DebugLib is bound to a UART that has no physical pins. Talk
  to ConOut directly and Stall so the text can actually be read.
**/
STATIC
VOID
Show (
  IN CONST CHAR16  *Text
  )
{
  if ((gST != NULL) && (gST->ConOut != NULL) && (gST->ConOut->Mode != NULL)) {
    gST->ConOut->OutputString (gST->ConOut, (CHAR16 *)Text);
    gST->ConOut->OutputString (gST->ConOut, L"\r\n");
  }
}

'''

# 在 EntryPoint 里，所有查找失败之后、返回之前插入报告 + Stall
REPORT = r'''
  Show (L"UniXNU: payload lookup failed");
  Show (L"  no GUACESP payload found by any method");
  Show (L"  halting - firmware will not boot Windows");

  //
  // Park here so the message stays visible; returning EFI_SUCCESS would let
  // BDS continue and load the ESP's Windows boot manager.
  //
  for ( ; ; ) {
    gBS->Stall (5000000);
  }
'''

ANCHOR_RETURN = '''  DEBUG ((DEBUG_ERROR, "SHENGMEM: no payload FAT found in memory\\n"));
  return EFI_SUCCESS;'''

ANCHOR_HELPER = '''STATIC
BOOLEAN
PublishScan (
'''


def pick():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('debugpatch2: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if 'UniXNU: payload lookup failed' in src:
        print('debugpatch2: already patched')
        return

    if ANCHOR_HELPER not in src:
        sys.exit('debugpatch2: helper anchor missing')
    src = src.replace(ANCHOR_HELPER, HELPER + '\n' + ANCHOR_HELPER, 1)

    if ANCHOR_RETURN not in src:
        sys.exit('debugpatch2: return anchor missing')
    src = src.replace(ANCHOR_RETURN, ANCHOR_RETURN.replace('return EFI_SUCCESS;', REPORT), 1)

    open(path, 'w').write(src)
    print('debugpatch2: added ConOut reporting + halt to', path)


if __name__ == '__main__':
    main()
