#!/usr/bin/env python3
"""Produce the filtered oplus-framework.jar for the OplusLauncher shim.

Input: the donor oplus-framework.jar (PLK110, SHA-256 checked below).
Output: oplus-framework.jar with the 73 classes listed in
oplus-framework-filter.txt removed from classes.dex.

This script verifies the input and the filter list. It does NOT rewrite the
dex itself: the donor dex has a non-standard map (data item types
0x2000-0x2006 where the standard is 0x1004-0x100a), which breaks the usual
dex tooling, so binary rewriting here is unsafe. On the build server:

1. Run this script with --check-only to confirm the input and the list.
2. Normalize the dex with a baksmali/smali round-trip (re-emits a standard
   dex), then remove the listed classes with a dex editor (e.g. dexlib2),
   then repack the jar as oplus-framework.jar next to Android.bp.
3. Re-run this script with --verify <filtered.jar> to confirm every listed
   class is gone from both dex files and nothing else changed in the list.

Usage:
    filter_oplus_framework.py --check-only <donor-oplus-framework.jar>
    filter_oplus_framework.py --verify <filtered-oplus-framework.jar>
"""

import hashlib
import struct
import sys
import zipfile

DONOR_SHA256 = "ffa7dd2362dbfd2ff285c1e783053161be34b2519c1c3c46306a629deb161368"
NONSTANDARD_TYPES = set(range(0x2000, 0x2007))
FILTER_LIST = "oplus-framework-filter.txt"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dex_map_types(dex):
    (map_off,) = struct.unpack_from("<I", dex, 0x34)
    (count,) = struct.unpack_from("<I", dex, map_off)
    types = []
    for i in range(count):
        (t,) = struct.unpack_from("<H", dex, map_off + 4 + i * 12)
        types.append(t)
    return types


def load_filter_list():
    entries = []
    with open(FILTER_LIST) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            dex_name, descriptor = line.split(" ", 1)
            entries.append((dex_name, descriptor))
    return entries


def check_jar(path, expect_donor_sha):
    if expect_donor_sha:
        digest = sha256(path)
        if digest != DONOR_SHA256:
            print("ERROR: input jar SHA-256 mismatch")
            print("  got:      " + digest)
            print("  expected: " + DONOR_SHA256)
            return False
        print("input jar SHA-256 matches the donor")
    z = zipfile.ZipFile(path)
    names = z.namelist()
    for dex_name in ("classes.dex", "classes2.dex"):
        if dex_name not in names:
            print("ERROR: %s missing from jar" % dex_name)
            return False
    entries = load_filter_list()
    print("filter list: %d classes" % len(entries))
    ok = True
    for dex_name, descriptor in entries:
        dex = z.read(dex_name)
        if descriptor.encode() not in dex:
            print("ERROR: %s not found in %s" % (descriptor, dex_name))
            ok = False
    if not ok:
        return False
    print("all listed classes present in their dex")
    for dex_name in ("classes.dex", "classes2.dex"):
        dex = z.read(dex_name)
        types = dex_map_types(dex)
        bad = sorted(set(types) & NONSTANDARD_TYPES)
        if bad:
            print("REFUSING: %s has a non-standard dex map (types %s)"
                  % (dex_name, ", ".join("0x%04x" % t for t in bad)))
            print("Normalize the dex first (baksmali/smali round-trip), "
                  "then remove the listed classes and repack.")
            return False
    print("dex maps are standard")
    return True


def verify_filtered(path):
    z = zipfile.ZipFile(path)
    entries = load_filter_list()
    missing = []
    for dex_name, descriptor in entries:
        dex = z.read(dex_name)
        if descriptor.encode() in dex:
            missing.append((dex_name, descriptor))
    if missing:
        print("ERROR: %d listed classes still present:" % len(missing))
        for dex_name, descriptor in missing:
            print("  %s %s" % (dex_name, descriptor))
        return False
    print("OK: all %d listed classes are gone from the filtered jar"
          % len(entries))
    return True


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("--check-only", "--verify"):
        print(__doc__)
        return 2
    if sys.argv[1] == "--check-only":
        return 0 if check_jar(sys.argv[2], True) else 1
    return 0 if verify_filtered(sys.argv[2]) else 1


if __name__ == "__main__":
    sys.exit(main())
