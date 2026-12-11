#!/usr/bin/env python3
"""UniXNU ADT step for nabu (Xiaomi Pad 5, SM8150-AC, 8 GB).

Unlike raphael, this does NOT re-derive the ADT from the D22AP base tree at
build time. The nabu ADT is generated once by the vendored generator
(tools/mkadt.py --board nabu --identity j317ap) from the real iPadOS 16.5
DeviceTree.j317ap.im4p, verified field by field, and committed as adt/nabu.adt.

That file already carries everything the UniXNU payload driver would otherwise
pass in (chip-id, owned-memory-size, root identity, DRAM window, timebase), so
the generic flags are accepted and ignored here.
"""
import argparse
import shutil
import sys
from pathlib import Path


def main():
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--output", required=True)
    # --dram-size / --owned-memory-size / --base-d22ap are passed by the payload
    # driver; the committed ADT already encodes them, so they are ignored.
    known, _unknown = p.parse_known_args()

    src = Path(__file__).resolve().parent.parent / "adt" / "nabu.adt"
    if not src.is_file():
        sys.exit(f"make-nabu-adt: missing {src}")
    shutil.copyfile(src, known.output)


if __name__ == "__main__":
    main()
