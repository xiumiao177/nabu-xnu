#!/usr/bin/env python3
"""Halt at the very start of ShengBootMemoryDxe and report on the panel.

Context: after the four UniXNU components were finally added to the nabu DXE
config (ShengBootMemoryDxe / UniXNU / UniXNUDxe / DarwinBoot), the device
stopped booting Windows and instead reset-loops at the first screen. That is a
new symptom and it means the new code is being executed - but a reset loop
erases the panel every cycle, so nothing can be read.

This patch makes the driver sit still at entry so the reset loop can be split
into exactly two cases:

  * text appears and the device stops rebooting -> entry is reached, ConOut
    works, and whatever killed the device runs after entry (our lookup code,
    UniXNU, DarwinBoot or XNU itself).
  * still reset-looping -> entry never runs, or the firmware dies before it;
    then the problem is the component list / firmware, not the payload code.

The watchdog is disabled first, otherwise the DXE core would reset the device
after five minutes of spinning.

Usage: python3 debugpatch4.py [path-to-ShengBootMemoryDxe.c]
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
ShowHex64 (
  IN UINT64  Value
  )
{
  CHAR16  Buffer[19];
  UINTN   Index;

  Buffer[0] = L'0';
  Buffer[1] = L'x';
  for (Index = 0; Index < 16; Index++) {
    Buffer[2 + Index] = (CHAR16)"0123456789abcdef"[(Value >> ((15 - Index) * 4)) & 0xF];
  }

  Buffer[18] = 0;
  if ((gST != NULL) && (gST->ConOut != NULL)) {
    gST->ConOut->OutputString (gST->ConOut, Buffer);
  }
}

'''

# 插在 EntryPoint 的局部变量声明之后、任何实际工作之前
HALT = r'''  {
    UINT64      DtbPointer;
    EFI_STATUS  WatchdogStatus;

    WatchdogStatus = gBS->SetWatchdogTimer (0, 0, 0, NULL);
    (void)WatchdogStatus;

    if ((gST != NULL) && (gST->ConOut != NULL)) {
      gST->ConOut->OutputString (gST->ConOut, L"\r\n[UniXNU] stage A - driver entry reached\r\n");
      DtbPointer = *(UINT64 *)(UINTN)BOOT_DTB_POINTER;
      gST->ConOut->OutputString (gST->ConOut, L"  boot dtb pointer = ");
      ShowHex64 (DtbPointer);
      gST->ConOut->OutputString (gST->ConOut, L"\r\n  halted here on purpose\r\n");
    }

    for ( ; ; ) {
      gBS->Stall (1000000);
    }
  }

'''

ANCHOR_HELPER = 'EFI_STATUS\nEFIAPI\nShengBootMemoryDxeEntry (\n'
ANCHOR_HALT = '  UINT64  Dtb;\n'


def pick():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('debugpatch4: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if '[UniXNU] stage A' in src:
        print('debugpatch4: already applied')
        return

    if ANCHOR_HELPER not in src:
        sys.exit('debugpatch4: entry helper anchor missing')
    src = src.replace(ANCHOR_HELPER, HELPER + ANCHOR_HELPER, 1)

    if src.count(ANCHOR_HALT) != 1:
        sys.exit('debugpatch4: halt anchor not unique (%d)' % src.count(ANCHOR_HALT))
    src = src.replace(ANCHOR_HALT, ANCHOR_HALT + HALT, 1)

    open(path, 'w').write(src)
    print('debugpatch4: halt installed at entry in', path)


if __name__ == '__main__':
    main()
