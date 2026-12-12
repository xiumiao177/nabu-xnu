#!/usr/bin/env python3
"""Freeze the firmware at a controllable point so the panel can be read.

The device reset-loops after booting the image, and a loop wipes the panel every
cycle - so nothing printed by our code survives long enough to read. Guessing
further is wasted effort; this makes the device stop instead of reset.

Structure: the real entry body is renamed to ShengBootMemoryInternal, and a new
ShengBootMemoryDxeEntry wrapper runs first:

    disable watchdog
    print "[UniXNU] entered ..."        <- proves the driver is dispatched
    NABU_HALT ();                       <- stops the reset loop here
    call the real body
    print the outcome flags
    NABU_HALT ();

Move the first NABU_HALT() one statement lower to advance the bisection: with it
before the call, "device stops looping" means the driver entry executes and the
crash is downstream; "still looping" means entry is never reached.

Usage: python3 debugpatch5.py [path-to-ShengBootMemoryDxe.c]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

HELPER = r'''
#define NABU_HALT()  do { for ( ; ; ) { gBS->Stall (1000000); } } while (0)

STATIC
VOID
ShowText (
  IN CHAR16  *Text
  )
{
  if ((gST != NULL) && (gST->ConOut != NULL)) {
    gST->ConOut->OutputString (gST->ConOut, Text);
  }
}

STATIC
VOID
ShowFlag (
  IN CHAR16  *Label,
  IN UINT32        Value
  )
{
  CHAR16  Digit[2];

  Digit[0] = (Value != 0) ? L'1' : L'0';
  Digit[1] = 0;
  ShowText (Label);
  ShowText (Digit);
}

'''

WRAPPER = r'''
EFI_STATUS
EFIAPI
ShengBootMemoryDxeEntry (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS  Status;
  EFI_STATUS  WatchdogStatus;

  //
  // The DXE core resets the machine if a driver spins for five minutes; the
  // whole point here is to sit still and let the panel be read.
  //
  WatchdogStatus = gBS->SetWatchdogTimer (0, 0, 0, NULL);
  (void)WatchdogStatus;

  ShowText (L"\r\n[UniXNU] stage A - driver entry reached\r\n");
  ShowFlag (L"  boot_magic=", (UINT32)(BOOT_STATUS->Magic == SHENG_STATUS_MAGIC));
  ShowText (L"\r\n  halted before the lookup\r\n");

  NABU_HALT ();

  Status = ShengBootMemoryInternal (ImageHandle, SystemTable);

  ShowText (L"\r\n[UniXNU] stage B - lookup returned\r\n");
  ShowFlag (L"  dtb=", (UINT32)BOOT_STATUS->DtbValid);
  ShowFlag (L" initrd=", (UINT32)BOOT_STATUS->Initrd);
  ShowFlag (L" scan=", (UINT32)BOOT_STATUS->Scan);
  ShowFlag (L" published=", (UINT32)(mPublished ? 1 : 0));
  ShowText (L"\r\n  halted after the lookup\r\n");

  NABU_HALT ();

  return Status;
}
'''

ANCHOR_ENTRY = (
    'EFI_STATUS\n'
    'EFIAPI\n'
    'ShengBootMemoryDxeEntry (\n'
    '  IN EFI_HANDLE        ImageHandle,\n'
    '  IN EFI_SYSTEM_TABLE  *SystemTable\n'
    '  )\n'
    '{\n'
)


def pick():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('debugpatch5: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if 'ShengBootMemoryInternal' in src:
        print('debugpatch5: already applied')
        return

    if src.count(ANCHOR_ENTRY) != 1:
        sys.exit('debugpatch5: entry anchor not unique (%d)' % src.count(ANCHOR_ENTRY))

    # 1) 原函数改名为 internal
    src = src.replace(ANCHOR_ENTRY, ANCHOR_ENTRY.replace('ShengBootMemoryDxeEntry', 'ShengBootMemoryInternal'), 1)

    # 2) 辅助宏与打印函数放在 internal 之前
    src = src.replace(ANCHOR_ENTRY.replace('ShengBootMemoryDxeEntry', 'ShengBootMemoryInternal'),
                      HELPER + ANCHOR_ENTRY.replace('ShengBootMemoryDxeEntry', 'ShengBootMemoryInternal'), 1)

    # 3) 新的 EntryPoint 追加到文件末尾（internal 是最后一个函数）
    if not src.endswith('}\n'):
        src = src.rstrip() + '\n'
    src = src + WRAPPER

    open(path, 'w').write(src)
    print('debugpatch5: wrapper installed, halt placed before the lookup in', path)


if __name__ == '__main__':
    main()
