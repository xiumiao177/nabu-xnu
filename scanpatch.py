#!/usr/bin/env python3
"""Insert a physical-DDR scan fallback into ShengBootMemoryDxe.

Why: on nabu the ABL builds no /chosen linux,initrd-* properties for a v3 boot
image, and the ramdisk region it does load is not described in the UEFI memory
map, so both existing lookups (DTB property, memory-descriptor walk) miss the
payload and the firmware falls through to the ESP's Windows boot manager.

SM8150 maps DDR 0x80000000..0x280000000 contiguously, so walking that window
page-by-page always finds a payload that the bootloader loaded, wherever it put
it.

Usage: python3 scanpatch.py <path-to-ShengBootMemoryDxe.c>
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

FUNC = '''STATIC
BOOLEAN
PublishScanPhysical (
  VOID
  )
{
  UINT64  Address;
  UINT64  FatSize;

  //
  // nabu: a v3 boot image gives /chosen no initrd properties, and the region
  // the ABL loads the ramdisk into is outside every memory descriptor the DXE
  // core knows about. Walk physical DDR instead of the memory map.
  //
  for (Address = 0x80000000ULL; Address < 0x280000000ULL; Address += EFI_PAGE_SIZE) {
    if (IsPayloadFat ((CONST UINT8 *)(UINTN)Address, &FatSize)) {
      DEBUG ((DEBUG_ERROR, "SHENGMEM: physical FAT at 0x%lx size 0x%lx\\n", Address, FatSize));
      PublishRange (Address, Address + FatSize);
      break;
    }
  }

  return mPublished;
}

STATIC
BOOLEAN
PublishScan (
'''

ANCHOR = 'STATIC\nBOOLEAN\nPublishScan (\n'
OLD_CALL = 'if (PublishScan ()) {'
NEW_CALL = 'if (PublishScan () || PublishScanPhysical ()) {'


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if not path:
        for cand in CANDIDATES:
            if os.path.exists(cand):
                path = cand
                break
    if not path or not os.path.exists(path):
        sys.exit('scanpatch: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if 'PublishScanPhysical' in src:
        print('scanpatch: already patched')
        return

    if ANCHOR not in src:
        sys.exit('scanpatch: PublishScan anchor missing')
    src = src.replace(ANCHOR, FUNC, 1)

    if OLD_CALL not in src:
        sys.exit('scanpatch: call site missing')
    src = src.replace(OLD_CALL, NEW_CALL, 1)

    open(path, 'w').write(src)
    print('scanpatch: inserted PublishScanPhysical into', path)


if __name__ == '__main__':
    main()
