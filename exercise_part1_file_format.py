"""
Exercise — Part 1: File Format
================================
Build a DuckDB file parser from scratch.

You will implement functions that read and decode a real .duckdb file,
covering headers, meta block pointers, meta block chains, and catalog entries.

Instructions:
  1. Replace every `None  # TODO` with the correct expression.
  2. Run this file: python exercise_part1_file_format.py
  3. Each section prints PASS/FAIL. Aim for all PASS.

Hint: all constants and formulas come from the Part 1 article.
"""

import struct
import os
import duckdb

# ─────────────────────────────────────────────────────────────
# Setup: create a test database with known content
# ─────────────────────────────────────────────────────────────

DB_PATH = "exercise_part1.duckdb"

def setup_database():
    """Create a small database so we have a real file to parse."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    con = duckdb.connect(DB_PATH)
    con.execute("CREATE TABLE users (id INTEGER, name VARCHAR, active BOOLEAN)")
    con.execute("INSERT INTO users VALUES (1, 'Alice', true), (2, 'Bob', false), (3, 'Charlie', true)")
    con.execute("CREATE TABLE orders (order_id INTEGER, user_id INTEGER, amount DOUBLE)")
    con.execute("INSERT INTO orders VALUES (100, 1, 9.99), (101, 2, 24.50)")
    con.execute("CREATE SEQUENCE user_seq START 10")
    con.execute("CHECKPOINT")
    con.close()

setup_database()


# =============================================================
# Exercise 1: File Constants
# =============================================================
# Fill in the fundamental constants of the DuckDB file format.

MAIN_HEADER_SIZE      = None  # TODO: size of the Main Header block in bytes
DB_HEADER_SIZE        = None  # TODO: size of each Database Header block in bytes
DATA_BLOCK_SIZE       = None  # TODO: size of a data block in bytes
META_BLOCKS_PER_BLOCK = None  # TODO: how many meta blocks fit in one data block?
META_BLOCK_SIZE       = None  # TODO: total size of a single meta block in bytes
META_CONTENT_SIZE     = None  # TODO: usable content per meta block (excluding the 8-byte next-pointer)
HEADER_AREA_SIZE      = None  # TODO: total bytes occupied by all 3 header blocks

def check_constants():
    score = 0
    checks = [
        ("MAIN_HEADER_SIZE",      MAIN_HEADER_SIZE,      4096),
        ("DB_HEADER_SIZE",        DB_HEADER_SIZE,        4096),
        ("DATA_BLOCK_SIZE",       DATA_BLOCK_SIZE,       262144),
        ("META_BLOCKS_PER_BLOCK", META_BLOCKS_PER_BLOCK, 64),
        ("META_BLOCK_SIZE",       META_BLOCK_SIZE,       4088),
        ("META_CONTENT_SIZE",     META_CONTENT_SIZE,     4080),
        ("HEADER_AREA_SIZE",      HEADER_AREA_SIZE,      12288),
    ]
    for name, got, expected in checks:
        ok = got == expected
        score += ok
        status = "PASS" if ok else f"FAIL (got {got}, expected {expected})"
        print(f"  {name}: {status}")
    return score, len(checks)

print("\n" + "="*60)
print("Exercise 1: File Constants")
print("="*60)
s, t = check_constants()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 2: Parse the Main Header
# =============================================================
# Read the first 4096 bytes of the file and extract fields.

def parse_main_header(filepath: str) -> dict:
    """
    Parse the Main Header block (bytes 0..4095).

    Return a dict with keys:
      - "checksum"  : 8-byte unsigned int at offset 0
      - "magic"     : 4-byte ASCII string at offset 8  (should be "DUCK")
      - "version"   : 8-byte unsigned int at offset 12
    """
    with open(filepath, "rb") as f:
        data = f.read(4096)

    checksum = None  # TODO: unpack little-endian uint64 from offset 0..8
    magic    = None  # TODO: decode 4 bytes at offset 8..12 as ASCII
    version  = None  # TODO: unpack little-endian uint64 from offset 12..20

    return {"checksum": checksum, "magic": magic, "version": version}


def check_main_header():
    h = parse_main_header(DB_PATH)
    score = 0

    ok = h["magic"] == "DUCK"
    print(f"  magic == 'DUCK': {'PASS' if ok else 'FAIL (got ' + repr(h['magic']) + ')'}")
    score += ok

    ok = isinstance(h["checksum"], int) and h["checksum"] > 0
    print(f"  checksum is valid int: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = isinstance(h["version"], int) and h["version"] > 0
    print(f"  version is valid int: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 3

print("="*60)
print("Exercise 2: Parse Main Header")
print("="*60)
s, t = check_main_header()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 3: Parse Database Headers and Find Active Header
# =============================================================

def parse_db_header(filepath: str, header_index: int) -> dict:
    """
    Parse Database Header 0 or 1.

    Header 0 starts at byte offset 4096, Header 1 at byte offset 8192.

    Return a dict with keys:
      - "checksum"            : uint64 at offset +0
      - "iteration"           : uint64 at offset +8
      - "meta_block_pointer"  : uint64 at offset +16  (raw 64-bit value)
      - "free_list_pointer"   : uint64 at offset +24
      - "block_count"         : uint64 at offset +32
      - "block_size"          : uint64 at offset +40
      - "vector_size"         : uint64 at offset +48
    """
    # TODO: calculate the file offset where this header starts
    offset = None  # TODO

    with open(filepath, "rb") as f:
        f.seek(offset)
        data = f.read(4096)

    # TODO: unpack 7 little-endian uint64 values from the data
    checksum           = None  # TODO
    iteration          = None  # TODO
    meta_block_pointer = None  # TODO
    free_list_pointer  = None  # TODO
    block_count        = None  # TODO
    block_size         = None  # TODO
    vector_size        = None  # TODO

    return {
        "checksum": checksum,
        "iteration": iteration,
        "meta_block_pointer": meta_block_pointer,
        "free_list_pointer": free_list_pointer,
        "block_count": block_count,
        "block_size": block_size,
        "vector_size": vector_size,
    }


def find_active_header(filepath: str) -> tuple[int, dict]:
    """
    Compare h0 and h1, return (active_index, active_header_dict).

    The active header is the one with the HIGHER iteration value.
    """
    h0 = parse_db_header(filepath, 0)
    h1 = parse_db_header(filepath, 1)

    # TODO: compare iterations and return the active one
    active_index  = None  # TODO: 0 or 1
    active_header = None  # TODO: h0 or h1

    return active_index, active_header


def check_db_headers():
    score = 0

    h0 = parse_db_header(DB_PATH, 0)
    h1 = parse_db_header(DB_PATH, 1)

    ok = h0["block_size"] == 262144
    print(f"  h0 block_size == 262144: {'PASS' if ok else 'FAIL (got ' + str(h0['block_size']) + ')'}")
    score += ok

    ok = h0["vector_size"] == 2048
    print(f"  h0 vector_size == 2048: {'PASS' if ok else 'FAIL (got ' + str(h0['vector_size']) + ')'}")
    score += ok

    idx, active = find_active_header(DB_PATH)
    ok = idx in (0, 1) and active["iteration"] == max(h0["iteration"], h1["iteration"])
    print(f"  active header has higher iteration: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = active["meta_block_pointer"] != 0xFFFFFFFFFFFFFFFF
    print(f"  active meta_block_pointer is valid: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 4

print("="*60)
print("Exercise 3: Parse Database Headers")
print("="*60)
s, t = check_db_headers()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 4: Decode a Meta Block Pointer
# =============================================================

def decode_meta_block_pointer(raw: int) -> tuple[int, int]:
    """
    A MetaBlockPointer is a 64-bit value where:
      - The upper 8 bits encode the meta block INDEX (0..63)
      - The lower 56 bits encode the BLOCK ID

    Return (block_id, meta_index).
    """
    meta_index = None  # TODO: extract upper 8 bits
    block_id   = None  # TODO: extract lower 56 bits

    return block_id, meta_index


def meta_block_to_file_offset(block_id: int, meta_index: int) -> int:
    """
    Convert a (block_id, meta_index) to the actual byte offset in the file.

    Remember:
      - Data blocks start after the 3 header blocks (12 KB)
      - Each data block is 256 KB
      - Each meta block within a data block is META_BLOCK_SIZE bytes
      - Add 8 bytes to skip the data block's checksum area? No — meta blocks
        are laid out sequentially within the block.
    """
    # TODO: compute the byte offset in the file
    # Hint: file_offset = HEADER_AREA + (block_id * DATA_BLOCK_SIZE) + (meta_index * META_BLOCK_SIZE)
    file_offset = None  # TODO

    return file_offset


def check_meta_block_pointer():
    score = 0

    # Known test value: meta_index=5, block_id=2
    # Encoded: (5 << 56) | 2
    test_raw = (5 << 56) | 2
    bid, midx = decode_meta_block_pointer(test_raw)

    ok = bid == 2
    print(f"  block_id == 2: {'PASS' if ok else f'FAIL (got {bid})'}")
    score += ok

    ok = midx == 5
    print(f"  meta_index == 5: {'PASS' if ok else f'FAIL (got {midx})'}")
    score += ok

    offset = meta_block_to_file_offset(2, 5)
    expected = 12288 + (2 * 262144) + (5 * 4088)
    ok = offset == expected
    print(f"  file_offset correct: {'PASS' if ok else f'FAIL (got {offset}, expected {expected})'}")
    score += ok

    # Now test with real file
    _, active = find_active_header(DB_PATH)
    raw_ptr = active["meta_block_pointer"]
    bid, midx = decode_meta_block_pointer(raw_ptr)
    ok = 0 <= midx < 64 and bid >= 0
    print(f"  real pointer decodes to valid values: {'PASS' if ok else f'FAIL (block_id={bid}, meta_index={midx})'}")
    score += ok

    return score, 4

print("="*60)
print("Exercise 4: Decode Meta Block Pointer")
print("="*60)
s, t = check_meta_block_pointer()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 5: Walk a Meta Block Chain
# =============================================================

def walk_meta_chain(filepath: str, start_block_id: int, start_meta_index: int) -> list[bytes]:
    """
    Follow the meta block chain starting from (start_block_id, start_meta_index).

    Each meta block is META_BLOCK_SIZE bytes:
      - First 8 bytes: next-pointer (uint64, little-endian)
        - If all bits set (0xFFFFFFFFFFFFFFFF or -1 as signed), this is the LAST block in chain
        - Otherwise, decode as MetaBlockPointer -> (next_block_id, next_meta_index)
      - Remaining META_CONTENT_SIZE bytes: content

    Return a list of content byte-strings (excluding the 8-byte pointers).
    """
    contents = []
    current_bid = start_block_id
    current_midx = start_meta_index

    with open(filepath, "rb") as f:
        while True:
            # TODO: calculate file offset for current meta block
            offset = None  # TODO

            f.seek(offset)
            block_data = f.read(META_BLOCK_SIZE)

            # TODO: read the 8-byte next-pointer
            next_raw = None  # TODO: unpack little-endian uint64 from first 8 bytes

            # TODO: extract the content (everything after the first 8 bytes)
            content = None  # TODO

            contents.append(content)

            # TODO: check if this is the last block in the chain
            # Hint: -1 as unsigned 64-bit is 0xFFFFFFFFFFFFFFFF
            if None:  # TODO: replace with termination condition
                break

            # TODO: decode next_raw as MetaBlockPointer to get next block_id and meta_index
            current_bid  = None  # TODO
            current_midx = None  # TODO

    return contents


def check_chain_walk():
    score = 0

    _, active = find_active_header(DB_PATH)
    raw_ptr = active["meta_block_pointer"]
    bid, midx = decode_meta_block_pointer(raw_ptr)

    contents = walk_meta_chain(DB_PATH, bid, midx)

    ok = len(contents) > 0
    print(f"  chain has >= 1 block: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = all(len(c) == META_CONTENT_SIZE for c in contents)
    print(f"  all content blocks are {META_CONTENT_SIZE} bytes: {'PASS' if ok else 'FAIL'}")
    score += ok

    # The catalog should contain our table names somewhere in the concatenated bytes
    full_catalog = b"".join(contents)
    ok = b"users" in full_catalog and b"orders" in full_catalog
    print(f"  catalog contains 'users' and 'orders': {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = b"user_seq" in full_catalog
    print(f"  catalog contains 'user_seq' sequence: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 4

print("="*60)
print("Exercise 5: Walk Meta Block Chain")
print("="*60)

# Only run if previous exercises passed (we need working decode functions)
try:
    s, t = check_chain_walk()
except Exception as e:
    print(f"  ERROR: {e}")
    print("  (Make sure exercises 3 and 4 pass first)")
    s, t = 0, 4
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Final Score
# =============================================================

# Cleanup
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)
if os.path.exists(DB_PATH + ".wal"):
    os.remove(DB_PATH + ".wal")

print("="*60)
print("Done! Review any FAIL items and try again.")
print("="*60)
