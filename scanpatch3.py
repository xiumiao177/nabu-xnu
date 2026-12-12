#!/usr/bin/env python3
"""Read the UniXNU payload straight out of the boot partition (fixed block math).

Replaces scanpatch2.py, whose ReadBlocks calls passed a byte count where the API
expects a BLOCK count. On a 512-byte-block device that turned the 4 KiB header
read into a 2 MiB write into a 4 KiB pool buffer, and the payload read into a
64-million-block (32 GiB) transfer - memory corruption and a reset loop, which
is exactly what the panel did once this code was finally compiled in.

What this version does differently:
  * BlockSize must be >= 512 and must divide 4096, so the header read is exact.
  * Header read asks for 4096 / BlockSize blocks - never a byte count.
  * RamdiskSize is bounds-checked (4 KiB .. 256 MiB) before use.
  * Lba + block count is checked against Media->LastBlock.
  * The payload buffer is allocated for the block-rounded size, so a ramdisk
    that is not a multiple of BlockSize cannot overflow by the tail.

Usage: python3 scanpatch3.py [path-to-ShengBootMemoryDxe.c]
"""
import os
import sys

CANDIDATES = [
    'base/uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
    'uefi/Platforms/AndromedaPkg/Driver/ShengBootMemoryDxe/ShengBootMemoryDxe.c',
]

INCLUDE_ADD = '#include <Protocol/BlockIo.h>\n'

FUNC = r'''
/**
  Read the UniXNU payload directly from the boot partition.

  The ABL on nabu drops the ramdisk segment of a v3 boot image, so nothing has
  placed the payload in RAM by the time we run. The bytes are still on the boot
  partition; pull them out ourselves over Block IO.

  ReadBlocks takes a BLOCK count, not a byte count - every call below divides by
  Media->BlockSize for that reason.
**/
STATIC
BOOLEAN
PublishFromBootPartition (
  VOID
  )
{
  EFI_STATUS             Status;
  EFI_HANDLE             *Handles;
  UINTN                  Count;
  UINTN                  Index;
  EFI_BLOCK_IO_PROTOCOL  *BlockIo;
  EFI_BLOCK_IO_MEDIA     *Media;
  UINT8                  *Sector;
  UINT32                 HeaderVersion;
  UINT32                 KernelSize;
  UINT32                 RamdiskSize;
  UINT32                 HeaderSize;
  UINT64                 RamdiskOffset;
  UINT64                 Lba;
  UINT64                 Blocks;
  UINT64                 BufferBytes;
  UINT64                 FatSize;
  VOID                   *Payload;
  UINTN                  PayloadPages;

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
    if (EFI_ERROR (gBS->HandleProtocol (Handles[Index], &gEfiBlockIoProtocolGuid, (VOID **)&BlockIo))) {
      continue;
    }

    if ((BlockIo == NULL) || (BlockIo->Media == NULL)) {
      continue;
    }

    Media = BlockIo->Media;
    if (!Media->MediaPresent || (Media->BlockSize < 512) || ((4096 % Media->BlockSize) != 0)) {
      continue;
    }

    //
    // LBA 0 of the boot partition holds the Android boot image header.
    // 4096 / BlockSize blocks == 4096 bytes, which covers v0 (2048) and v3 (1580).
    //
    Status = BlockIo->ReadBlocks (BlockIo, Media->MediaId, 0, 4096 / Media->BlockSize, Sector);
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

    if ((KernelSize == 0) || (KernelSize > 0x8000000) ||
        (RamdiskSize < 0x1000) || (RamdiskSize > 0x10000000)) {
      DEBUG ((
        DEBUG_ERROR,
        "SHENGMEM: implausible header on blk dev %d (k=0x%x r=0x%x)\n",
        (UINT32)Index, KernelSize, RamdiskSize
        ));
      continue;
    }

    RamdiskOffset = ALIGN_VALUE ((UINT64)HeaderSize, 4096) +
                    ALIGN_VALUE ((UINT64)KernelSize, 4096);
    Lba    = RamdiskOffset / Media->BlockSize;
    Blocks = ((UINT64)RamdiskSize + Media->BlockSize - 1) / Media->BlockSize;

    if ((Blocks == 0) || ((Lba + Blocks - 1) > Media->LastBlock)) {
      continue;
    }

    DEBUG ((
      DEBUG_ERROR,
      "SHENGMEM: boot image on blk dev %d: hv=%u bs=%u ksize=0x%x rsize=0x%x lba=0x%lx blocks=%lu\n",
      (UINT32)Index, HeaderVersion, (UINT32)Media->BlockSize,
      KernelSize, RamdiskSize, Lba, Blocks
      ));

    Status = BlockIo->ReadBlocks (BlockIo, Media->MediaId, Lba, 4096 / Media->BlockSize, Sector);
    if (EFI_ERROR (Status) || !IsPayloadFat ((CONST UINT8 *)Sector, &FatSize)) {
      continue;
    }

    //
    // Allocate the block-rounded size so a ramdisk that is not a multiple of
    // BlockSize cannot overflow the buffer on the last block.
    //
    BufferBytes  = Blocks * Media->BlockSize;
    PayloadPages = EFI_SIZE_TO_PAGES ((UINTN)BufferBytes);
    Payload      = AllocatePages (PayloadPages);
    if (Payload == NULL) {
      continue;
    }

    Status = BlockIo->ReadBlocks (BlockIo, Media->MediaId, Lba, Blocks, Payload);
    if (EFI_ERROR (Status)) {
      FreePages (Payload, PayloadPages);
      continue;
    }

    DEBUG ((
      DEBUG_ERROR,
      "SHENGMEM: payload read from boot partition at 0x%lx, 0x%lx bytes\n",
      (UINT64)(UINTN)Payload, BufferBytes
      ));

    PublishRange ((UINT64)(UINTN)Payload, (UINT64)(UINTN)Payload + BufferBytes);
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
        sys.exit('scanpatch3: ShengBootMemoryDxe.c not found')

    src = open(path).read()
    if 'PublishFromBootPartition' in src:
        print('scanpatch3: already patched')
        return

    if 'Protocol/BlockIo.h' not in src:
        i = src.find('#include')
        if i < 0:
            sys.exit('scanpatch3: no include block')
        if INC_ANCHOR in src:
            src = src.replace(INC_ANCHOR, INCLUDE_ADD + INC_ANCHOR, 1)
        else:
            src = src[:i] + INCLUDE_ADD + src[i:]

    if ANCHOR not in src:
        sys.exit('scanpatch3: PublishScan anchor missing')
    src = src.replace(ANCHOR, FUNC, 1)

    if OLD_CALL in src:
        src = src.replace(OLD_CALL, NEW_CALL, 1)
    elif 'if (PublishScan ()) {' in src:
        # upstream call site: no PublishScanPhysical in this build
        src = src.replace(
            'if (PublishScan ()) {',
            'if (PublishScan () || PublishFromBootPartition ()) {',
            1,
        )
    else:
        sys.exit('scanpatch3: PublishScan call anchor missing')

    open(path, 'w').write(src)
    print('scanpatch3: inserted PublishFromBootPartition with block-accurate reads into', path)


if __name__ == '__main__':
    main()
