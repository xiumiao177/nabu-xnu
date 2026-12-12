#!/usr/bin/env python3
"""Instrument every exit path of ShengBootMemoryDxe so the panel tells us which one ran.

Previous attempt only halted on the failure path, and the device still booted
Windows - so either the driver never ran, or it took the success path (Block IO
found the payload, but the handoff to UniXNU failed afterwards). Both look
identical from the outside.

This version prints a marker at entry and at each of the five possible outcomes,
Stalls briefly so the line is readable, then lets the boot continue. Because it
never halts, a working payload still boots; but the panel now shows exactly
which branch was taken.

Usage: python3 debugpatch3.py [path-to-ShengBootMemoryDxe.c]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

HELPER = r'''
STATIC
VOID
Show (
  IN CONST CHAR16  *Text
  )
{
  if ((gST != NULL) && (gST->ConOut != NULL) && (gST->ConOut->Mode != NULL)) {
    gST->ConOut->OutputString (gST->ConOut, (CHAR16 *)Text);
    gST->ConOut->OutputString (gST->ConOut, L"\r\n");
    gBS->Stall (1500000);
  }
}

STATIC
BOOLEAN
PublishScan (
'''

ENTRY_MARK = r'''  Show (L"[UniXNU] ShengBootMemoryDxe entered");
  ZeroMem ((VOID *)(UINTN)BOOT_STATUS, sizeof (SHENG_STATUS));'''

# 各出口的标记
MARK_DTB_OK = r'''    if (PublishInitrd ((VOID *)(UINTN)Dtb)) {
      Show (L"[UniXNU] payload found via DTB /chosen");
      BOOT_STATUS->Initrd = 1;'''

MARK_SCAN_OK = r'''  if (PublishScan () || PublishFromBootPartition ()) {
    Show (L"[UniXNU] payload found via memory/BlockIO scan");
    BOOT_STATUS->Scan = 1;'''

MARK_FAIL = r'''  Show (L"[UniXNU] payload NOT found (all methods failed)");
  DEBUG ((DEBUG_ERROR, "SHENGMEM: no payload FAT found in memory\n"));'''


def pick():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('debugpatch3: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if '[UniXNU] ShengBootMemoryDxe entered' in src:
        print('debugpatch3: already instrumented')
        return

    # 1) 辅助函数（放在 PublishScan 定义前）
    anchor_helper = 'STATIC\nBOOLEAN\nPublishScan (\n'
    if anchor_helper not in src:
        sys.exit('debugpatch3: helper anchor missing')
    src = src.replace(anchor_helper, HELPER, 1)

    # 2) 入口标记
    anchor_entry = '  ZeroMem ((VOID *)(UINTN)BOOT_STATUS, sizeof (SHENG_STATUS));'
    if anchor_entry not in src:
        sys.exit('debugpatch3: entry anchor missing')
    src = src.replace(anchor_entry, ENTRY_MARK, 1)

    # 3) DTB 成功
    anchor_dtb = '    if (PublishInitrd ((VOID *)(UINTN)Dtb)) {\n      BOOT_STATUS->Initrd = 1;'
    if anchor_dtb in src:
        src = src.replace(anchor_dtb, MARK_DTB_OK, 1)

    # 4) 扫描/BlockIO 成功
    anchor_scan = '  if (PublishScan () || PublishFromBootPartition ()) {\n    BOOT_STATUS->Scan = 1;'
    if anchor_scan not in src:
        anchor_scan = '  if (PublishScan () || PublishFromBootPartition ()) {\n    BOOT_STATUS->Scan = 1;'
    if anchor_scan in src:
        src = src.replace(anchor_scan, MARK_SCAN_OK, 1)

    # 5) 全部失败
    anchor_fail = '  DEBUG ((DEBUG_ERROR, "SHENGMEM: no payload FAT found in memory\\n"));'
    if anchor_fail in src:
        src = src.replace(anchor_fail, MARK_FAIL, 1)

    open(path, 'w').write(src)
    print('debugpatch3: instrumented all exit paths in', path)


if __name__ == '__main__':
    main()
