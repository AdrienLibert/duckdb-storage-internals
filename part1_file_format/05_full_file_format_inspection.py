"""
Part 1 - Demo 05: Full File Format Inspection
===============================================
Puts everything together: reads a DuckDB file from byte 0 and maps out
every section — headers, data blocks, meta block chains, catalog, free list.

Produces a visual "map" of the file layout.
"""
import duckdb
import struct
import os
import tempfile


# ============================================================
# Constants
# ============================================================
FILE_HEADER_SIZE = 4096
BLOCK_SIZE = 262144
DATA_START_OFFSET = 3 * FILE_HEADER_SIZE
CHECKSUM_SIZE = 8
METADATA_BLOCK_COUNT = 64
INVALID_BLOCK = 0xFFFFFFFFFFFFFFFF
MAGIC_BYTES = b"DUCK"


def meta_block_size():
    return ((BLOCK_SIZE - CHECKSUM_SIZE) // METADATA_BLOCK_COUNT // 8) * 8


def decode_ptr(raw):
    if raw == INVALID_BLOCK:
        return (-1, -1)
    return (raw & 0x00FFFFFFFFFFFFFF, (raw >> 56) & 0xFF)


def file_offset_mb(block_id, index):
    return DATA_START_OFFSET + block_id * BLOCK_SIZE + CHECKSUM_SIZE + index * meta_block_size()


def walk_chain(filepath, block_id, index):
    """Walk a meta block chain, return list of (block_id, index)."""
    mbs = meta_block_size()
    chain = []
    with open(filepath, "rb") as f:
        bid, idx = block_id, index
        while bid != -1:
            chain.append((bid, idx))
            offset = file_offset_mb(bid, idx)
            f.seek(offset)
            data = f.read(mbs)
            if len(data) < 8:
                break
            next_ptr = struct.unpack_from("<Q", data, 0)[0]
            bid, idx = decode_ptr(next_ptr)
    return chain


def hexdump(data, offset=0, length=64):
    """Format bytes as a hexdump string."""
    lines = []
    for i in range(0, min(length, len(data)), 16):
        chunk = data[i:i + 16]
        hex_part = " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"    {offset + i:08x}: {hex_part:<48s} |{ascii_part}|")
    return "\n".join(lines)


def main():
    db_path = os.path.join(tempfile.gettempdir(), "part1_demo_full.duckdb")
    if os.path.exists(db_path):
        os.remove(db_path)

    # Create a non-trivial database
    con = duckdb.connect(db_path)
    con.execute("CREATE SCHEMA analytics")
    con.execute("CREATE TABLE users (id INTEGER, name VARCHAR, email VARCHAR)")
    con.execute("CREATE TABLE analytics.events (ts TIMESTAMP, event VARCHAR, user_id INTEGER)")
    con.execute("INSERT INTO users SELECT i, 'user_' || i, 'user' || i || '@test.com' FROM range(1000) t(i)")
    con.execute("INSERT INTO analytics.events SELECT '2024-01-01'::TIMESTAMP + INTERVAL (i) MINUTE, 'click', i % 100 FROM range(5000) t(i)")
    con.execute("CREATE SEQUENCE user_seq START 1000")
    con.execute("CHECKPOINT")
    con.close()

    file_size = os.path.getsize(db_path)

    print("=" * 70)
    print("FULL FILE FORMAT INSPECTION")
    print("=" * 70)
    print(f"\n  File: {db_path}")
    print(f"  Size: {file_size:,} bytes ({file_size / 1024:.1f} KB)")

    # ========================================
    # Section 1: Main Header
    # ========================================
    print(f"\n{'-' * 70}")
    print("SECTION: MAIN HEADER (offset 0x0000, 4 KB)")
    print(f"{'-' * 70}")
    with open(db_path, "rb") as f:
        main_hdr = f.read(FILE_HEADER_SIZE)
    checksum = struct.unpack_from("<Q", main_hdr, 0)[0]
    magic = main_hdr[8:12]
    version = struct.unpack_from("<Q", main_hdr, 12)[0]
    print(f"  Checksum:       0x{checksum:016X}")
    print(f"  Magic:          {magic} {'OK' if magic == MAGIC_BYTES else 'FAIL'}")
    print(f"  Version:        {version}")
    print(hexdump(main_hdr, 0, 64))

    # ========================================
    # Section 2: Database Headers
    # ========================================
    headers = []
    for i in range(2):
        offset = FILE_HEADER_SIZE * (1 + i)
        print(f"\n{'-' * 70}")
        print(f"SECTION: DATABASE HEADER {i} (offset 0x{offset:04X}, 4 KB)")
        print(f"{'-' * 70}")
        with open(db_path, "rb") as f:
            f.seek(offset)
            data = f.read(FILE_HEADER_SIZE)

        hdr = {
            "checksum": struct.unpack_from("<Q", data, 0)[0],
            "iteration": struct.unpack_from("<Q", data, 8)[0],
            "meta_block": struct.unpack_from("<Q", data, 16)[0],
            "free_list": struct.unpack_from("<Q", data, 24)[0],
            "block_count": struct.unpack_from("<Q", data, 32)[0],
            "block_size": struct.unpack_from("<Q", data, 40)[0],
            "vector_size": struct.unpack_from("<Q", data, 48)[0],
        }
        headers.append(hdr)

        active_mark = " <- ACTIVE" if i == (0 if headers[0]["iteration"] >= hdr["iteration"] and i == 1 else (1 if len(headers) == 2 and headers[1]["iteration"] > headers[0]["iteration"] else 0)) else ""
        print(f"  Iteration:      {hdr['iteration']}")
        bid, idx = decode_ptr(hdr["meta_block"])
        print(f"  Meta block ptr: block={bid}, index={idx}")
        bid, idx = decode_ptr(hdr["free_list"])
        print(f"  Free list ptr:  block={bid}, index={idx}")
        print(f"  Block count:    {hdr['block_count']}")
        print(f"  Block size:     {hdr['block_size']:,}")
        print(f"  Vector size:    {hdr['vector_size']}")
        print(hexdump(data, offset, 64))

    # Determine active header
    active_idx = 0 if headers[0]["iteration"] >= headers[1]["iteration"] else 1
    active = headers[active_idx]
    print(f"\n  >>> Active header: {active_idx} (iteration={active['iteration']})")

    # ========================================
    # Section 3: Data Blocks Map
    # ========================================
    num_blocks = (file_size - DATA_START_OFFSET) // BLOCK_SIZE
    print(f"\n{'-' * 70}")
    print(f"SECTION: DATA BLOCKS (offset 0x{DATA_START_OFFSET:04X}, {num_blocks} blocks)")
    print(f"{'-' * 70}")

    # Track which blocks are used for what
    block_usage = {}
    for b in range(num_blocks):
        block_usage[b] = "DATA"

    # Walk catalog chain
    cat_bid, cat_idx = decode_ptr(active["meta_block"])
    catalog_chain = []
    if cat_bid != -1:
        catalog_chain = walk_chain(db_path, cat_bid, cat_idx)
        for bid, idx in catalog_chain:
            block_usage[bid] = "META(catalog)"

    # Walk free list chain
    fl_bid, fl_idx = decode_ptr(active["free_list"])
    freelist_chain = []
    if fl_bid != -1:
        freelist_chain = walk_chain(db_path, fl_bid, fl_idx)
        for bid, idx in freelist_chain:
            if block_usage.get(bid) == "META(catalog)":
                block_usage[bid] = "META(catalog+freelist)"
            else:
                block_usage[bid] = "META(freelist)"

    print(f"\n  Block map:")
    for b in range(num_blocks):
        offset = DATA_START_OFFSET + b * BLOCK_SIZE
        usage = block_usage.get(b, "?")
        print(f"    Block {b:3d} | offset 0x{offset:08X} ({offset:>10,}) | {usage}")

    # ========================================
    # Section 4: Catalog Meta Block Chain
    # ========================================
    print(f"\n{'-' * 70}")
    print(f"SECTION: CATALOG META BLOCK CHAIN ({len(catalog_chain)} meta blocks)")
    print(f"{'-' * 70}")
    mbs = meta_block_size()
    with open(db_path, "rb") as f:
        for i, (bid, idx) in enumerate(catalog_chain):
            offset = file_offset_mb(bid, idx)
            f.seek(offset)
            data = f.read(mbs)
            next_ptr = struct.unpack_from("<Q", data, 0)[0]
            next_bid, next_idx = decode_ptr(next_ptr)
            next_str = f"-> block {next_bid}, idx {next_idx}" if next_bid != -1 else "-> END"
            print(f"  [{i}] Block {bid}, Index {idx} (offset 0x{offset:08X}) {next_str}")
            print(hexdump(data, offset, 32))

    # ========================================
    # Section 5: Free List Chain
    # ========================================
    print(f"\n{'-' * 70}")
    print(f"SECTION: FREE LIST META BLOCK CHAIN ({len(freelist_chain)} meta blocks)")
    print(f"{'-' * 70}")
    if not freelist_chain:
        print("  (empty - no free blocks)")
    else:
        with open(db_path, "rb") as f:
            for i, (bid, idx) in enumerate(freelist_chain):
                offset = file_offset_mb(bid, idx)
                f.seek(offset)
                data = f.read(mbs)
                next_ptr = struct.unpack_from("<Q", data, 0)[0]
                next_bid, next_idx = decode_ptr(next_ptr)
                next_str = f"-> block {next_bid}, idx {next_idx}" if next_bid != -1 else "-> END"
                print(f"  [{i}] Block {bid}, Index {idx} (offset 0x{offset:08X}) {next_str}")
                print(hexdump(data, offset, 32))

    # ========================================
    # Visual file map
    # ========================================
    print(f"\n{'-' * 70}")
    print("VISUAL FILE MAP")
    print(f"{'-' * 70}")
    print()
    print("  +--------------+")
    print("  | Main Header  |  0x0000 - 0x0FFF  (4 KB)")
    print("  +--------------+")
    print("  | DB Header 0  |  0x1000 - 0x1FFF  (4 KB)")
    print("  +--------------+")
    print("  | DB Header 1  |  0x2000 - 0x2FFF  (4 KB)")
    print("  +--------------+")
    for b in range(min(num_blocks, 20)):
        offset = DATA_START_OFFSET + b * BLOCK_SIZE
        end = offset + BLOCK_SIZE - 1
        usage = block_usage.get(b, "?")
        label = f"Block {b:2d} [{usage}]"
        print(f"  | {label:<25s} |  0x{offset:08X} - 0x{end:08X}  (256 KB)")
        if b < num_blocks - 1:
            print("  +--------------------------+")
    if num_blocks > 20:
        print(f"  | ... {num_blocks - 20} more blocks ...    |")
    print("  +--------------------------+")
    print(f"\n  Total: 12 KB headers + {num_blocks} x 256 KB data = {file_size:,} bytes")


if __name__ == "__main__":
    main()
