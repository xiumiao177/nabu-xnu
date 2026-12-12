#!/usr/bin/env python3
"""Add a Block-IO lookup that reads the payload straight out of the boot partition.

Why this exists
---------------
On nabu the ABL only consumes the kernel segment of a v3 boot image. The ramdisk
segment - where Aloha puts the UniXNU payload - is never loaded, so neither the
/chosen initrd properties nor a walk of the UEFI memory map (and not even a full
physical DDR sweep) can find it.

The payload is still sitting in the boot partition though. At DXE time the UEFI
UFS + Block IO stack is up, so we can:

  1. enumerate every block device (handles with EFI_BLOCK_IO_PROTOCOL)
  2. read LBA 0 and look for the "ANDROID!" boot-image magic
  3. parse the header (v0 or v3 field layout) to get kernel size / header size
  4. ramdisk_offset = align(hdr, 4096) + align(kernel_size, 4096)
  5. read there and check for the GUACESP FAT signature
  6. copy it into fresh pages and hand the range to PublishRange()

Usage: python3 scanpatch2.py [path-to-ShengBootMemoryDxe.c]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

# 需要 Protocol/BlockIo.h —— 通过 .inf 的 [Protocols] 已存在，这里直接 include
INCLUDE_ADD = '#include <Protocol/BlockIo.h>\n'

FUNC = r'''
/**
  Read the UniXNU payload directly from the boot partition.

  The ABL on nabu drops the ramdisk segment of a v3 boot image, so nothing has
  placed the payload in RAM by the time we run. The bytes are still on the boot
  partition; pull them out ourselves over Block IO.
**/
STATIC
BOOLEAN
PublishFromBootPartition (
  VOID
  )
{
  EFI_STATUS                Status;
  EFI_HANDLE                *Handles;
  UINTN                     Count;
  UINTN                     Index;
  EFI_BLOCK_IO_PROTOCOL     *BlockIo;
  UINT8                     *Sector;
  UINT32                    HeaderVersion;
  UINT32                    KernelSize;
  UINT32                    RamdiskSize;
  UINT32                    HeaderSize;
  UINT64                    RamdiskOffset;
  UINT64                    Lba;
  UINT64                    FatSize;
  VOID                      *Payload;
  UINTN                     PayloadPages;

  Handles = NULL;
  Count   = 0;
  Status  = gBS->LocateHandleBuffer (
                   ByProtocol,
                   &gEfiBlockIoProtocolGuid,
                   NULL,
                   &Count,
                   &Handles
                   );
  if (EFI_ERROR (Status) || (Count == 0)) {
    DEBUG ((DEBUG_ERROR, "SHENGMEM: no block devices (%r)\n", Status));
    return FALSE;
  }

  Sector = AllocatePool (0x1000);
  if (Sector == NULL) {
    FreePool (Handles);
    return FALSE;
  }

  for (Index = 0; Index < Count; Index++) {
    Status = gBS->HandleProtocol (Handles[Index], &gEfiBlockIoProtocolGuid, (VOID **)&BlockIo);
    if (EFI_ERROR (Status) || (BlockIo->Media == NULL) || (BlockIo->Media->BlockSize == 0)) {
      continue;
    }

    Status = BlockIo->ReadBlocks (BlockIo, BlockIo->Media->MediaId, 0, 0x1000, Sector);
    if (EFI_ERROR (Status)) {
      continue;
    }

    if (CompareMem (Sector, "ANDROID!", 8) != 0) {
      continue;
    }

    HeaderVersion = *(UINT32 *)(Sector + 40);
    KernelSize    = *(UINT32 *)(Sector + 8);
    if (HeaderVersion == 0) {
      RamdiskSize = *(UINT32 *)(Sector + 16);
      HeaderSize  = 2048;
    } else {
      RamdiskSize = *(UINT32 *)(Sector + 12);
      HeaderSize  = *(UINT32 *)(Sector + 20);
      if ((HeaderSize < 1580) || (HeaderSize > 0x1000)) {
        HeaderSize = 1580;
      }
    }

    if ((KernelSize == 0) || (RamdiskSize == 0)) {
      continue;
    }

    RamdiskOffset = (UINT64)((HeaderSize + 0xFFF) & ~0xFFFU) +
                    (UINT64)((KernelSize + 0xFFF) & ~0xFFFU);
    Lba = RamdiskOffset / BlockIo->Media->BlockSize;

    DEBUG ((
      DEBUG_ERROR,
      "SHENGMEM: boot image on blk dev %d: hv=%u ksize=0x%x rsize=0x%x ramdisk lba=0x%lx\n",
      (UINT32)Index, HeaderVersion, KernelSize, RamdiskSize, Lba
      ));

    Status = BlockIo->ReadBlocks (BlockIo, BlockIo->Media->MediaId, Lba, 0x1000, Sector);
    if (EFI_ERROR (Status) || !IsPayloadFat ((CONST UINT8 *)Sector, &FatSize)) {
      continue;
    }

    PayloadPages = EFI_SIZE_TO_PAGES (RamdiskSize);
    Payload      = AllocatePages (PayloadPages);
    if (Payload == NULL) {
      continue;
    }

    Status = BlockIo->ReadBlocks (BlockIo, BlockIo->Media->MediaId, Lba, RamdiskSize, Payload);
    if (EFI_ERROR (Status)) {
      FreePages (Payload, PayloadPages);
      continue;
    }

    DEBUG ((
      DEBUG_ERROR,
      "SHENGMEM: payload read from boot partition at 0x%lx, 0x%x bytes\n",
      (UINT64)(UINTN)Payload, RamdiskSize
      ));

    PublishRange ((UINT64)(UINTN)Payload, (UINT64)(UINTN)Payload + RamdiskSize);
    FreePool (Sector);
    FreePool (Handles);
    return mPublished;
  }

  FreePool (Sector);
  FreePool (Handles);
  return FALSE;
}

STATIC
BOOLEAN
PublishScan (
'''

ANCHOR = 'STATIC\nBOOLEAN\nPublishScan (\n'
OLD_CALL = 'if (PublishScan () || PublishScanPhysical ()) {'
NEW_CALL = 'if (PublishScan () || PublishScanPhysical () || PublishFromBootPartition ()) {'
INC_ANCHOR = '#include <Library/BaseMemoryLib.h>\n'


def pick():
    for cand in CANDIDATES:
        if os.path.exists(cand):
            return cand
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else pick()
    if not path or not os.path.exists(path):
        sys.exit('scanpatch2: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if 'PublishFromBootPartition' in src:
        print('scanpatch2: already patched')
        return

    # include BlockIo protocol header（放在第一个 include 之前）
    if 'Protocol/BlockIo.h' not in src:
        i = src.find('#include')
        if i < 0:
            sys.exit('scanpatch2: no include block')
        if INC_ANCHOR in src:
            src = src.replace(INC_ANCHOR, INCLUDE_ADD + INC_ANCHOR, 1)
        else:
            src = src[:i] + INCLUDE_ADD + src[i:]

    if ANCHOR not in src:
        sys.exit('scanpatch2: PublishScan anchor missing')
    src = src.replace(ANCHOR, FUNC, 1)

    if OLD_CALL in src:
        src = src.replace(OLD_CALL, NEW_CALL, 1)
    else:
        # 第一次补丁可能没打（没有 PublishScanPhysical），退回到原始调用
        orig = 'if (PublishScan ()) {'
        if orig not in src:
            sys.exit('scanpatch2: call site missing')
        src = src.replace(orig, 'if (PublishScan () || PublishFromBootPartition ()) {', 1)

    open(path, 'w').write(src)
    print('scanpatch2: inserted PublishFromBootPartition into', path)


if __name__ == '__main__':
    main()
