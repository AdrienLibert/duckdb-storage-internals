"""
Part 1 - Demo 01: Header Blocks
================================
DuckDB file = 3 header blocks (4KB each) + N data blocks (256KB each).

- Main Header (0-4KB): magic bytes "DUCK", version info
- Database Header 0 (4-8KB): meta_block pointer, free_list pointer, block_count...
- Database Header 1 (8-12KB): identical structure, used in rotation

The two Database Headers rotate on checkpoint. The one with the higher
`iteration` field is the active one. This ensures atomic updates via
4KB atomic writes.

Data blocks start at offset 12KB (3 * 4KB), each 256KB, Block ID 0 = offset 12KB.
"""
import duckdb
import struct
import os
import tempfile


# ============================================================
# Constants from DuckDB source
# ============================================================
FILE_HEADER_SIZE = 4096          # 4KB per header block
BLOCK_ALLOC_SIZE = 262144        # 256KB per data block
DATA_START_OFFSET = 3 * FILE_HEADER_SIZE  # 12KB = start of Block 0
MAGIC_BYTES = b"DUCK"
INVALID_BLOCK = 0xFFFFFFFFFFFFFFFF  # -1 as uint64


def read_main_header(filepath: str) -> dict:
    """Read and parse the Main Header Block (first 4KB)."""
    with open(filepath, "rb") as f:
        data = f.read(FILE_HEADER_SIZE)

    checksum = struct.unpack_from("<Q", data, 0)[0]
    magic = data[8:12]
    version_number = struct.unpack_from("<Q", data, 12)[0]
    flags = [struct.unpack_from("<Q", data, 20 + i * 8)[0] for i in range(4)]

    return {
        "checksum": checksum,
        "magic": magic,
        "version_number": version_number,
        "flags": flags,
    }


def read_database_header(filepath: str, header_idx: int) -> dict:
    """
    Read and parse a Database Header Block.
    header_idx=0 -> offset 4KB, header_idx=1 -> offset 8KB.
    """
    offset = FILE_HEADER_SIZE * (1 + header_idx)
    with open(filepath, "rb") as f:
        f.seek(offset)
        data = f.read(FILE_HEADER_SIZE)

    checksum = struct.unpack_from("<Q", data, 0)[0]
    iteration = struct.unpack_from("<Q", data, 8)[0]
    meta_block = struct.unpack_from("<Q", data, 16)[0]
    free_list = struct.unpack_from("<Q", data, 24)[0]
    block_count = struct.unpack_from("<Q", data, 32)[0]
    block_size = struct.unpack_from("<Q", data, 40)[0]
    vector_size = struct.unpack_from("<Q", data, 48)[0]
    serialization_compat = struct.unpack_from("<Q", data, 56)[0]

    return {
        "checksum": checksum,
        "iteration": iteration,
        "meta_block_pointer": meta_block,
        "free_list_pointer": free_list,
        "block_count": block_count,
        "block_size": block_size,
        "vector_size": vector_size,
        "serialization_compatibility": serialization_compat,
    }


def decode_meta_block_pointer(raw: int) -> tuple:
    """
    Meta Block Pointer = upper 8 bits (index within data block) + lower 56 bits (block ID).
    """
    if raw == INVALID_BLOCK:
        return (-1, -1)
    index = (raw >> 56) & 0xFF
    block_id = raw & 0x00FFFFFFFFFFFFFF
    return (block_id, index)


def block_id_to_file_offset(block_id: int) -> int:
    """Convert a Block ID to its byte offset in the file."""
    return DATA_START_OFFSET + block_id * BLOCK_ALLOC_SIZE


def get_active_header(filepath: str) -> tuple:
    """Read both Database Headers, return the active one (higher iteration)."""
    h0 = read_database_header(filepath, 0)
    h1 = read_database_header(filepath, 1)
    if h0["iteration"] >= h1["iteration"]:
        return 0, h0
    return 1, h1


# ============================================================
# Demo
# ============================================================
def main():
    db_path = os.path.join(tempfile.gettempdir(), "part1_demo_headers.duckdb")
    if os.path.exists(db_path):
        os.remove(db_path)

    # Create a database with some data to force a checkpoint
    con = duckdb.connect(db_path)
    con.execute("CREATE TABLE t1 (id INTEGER, name VARCHAR)")
    con.execute("INSERT INTO t1 VALUES (1, 'alice'), (2, 'bob'), (3, 'charlie')")
    con.execute("CHECKPOINT")
    con.close()

    file_size = os.path.getsize(db_path)
    print("=" * 70)
    print("HEADER BLOCKS DEMO")
    print("=" * 70)
    print(f"\nFile: {db_path}")
    print(f"File size: {file_size:,} bytes ({file_size / 1024:.1f} KB)")
    print(f"  - 3 header blocks: {3 * FILE_HEADER_SIZE:,} bytes (12 KB)")
    num_data_blocks = (file_size - DATA_START_OFFSET) // BLOCK_ALLOC_SIZE
    print(f"  - Data blocks: {num_data_blocks} x {BLOCK_ALLOC_SIZE // 1024} KB")

    # --- Main Header ---
    print("\n" + "-" * 70)
    print("MAIN HEADER (offset 0, 4KB)")
    print("-" * 70)
    mh = read_main_header(db_path)
    print(f"  Magic bytes:    {mh['magic']} {'OK' if mh['magic'] == MAGIC_BYTES else 'FAIL'}")
    print(f"  Version number: {mh['version_number']}")
    print(f"  Checksum:       0x{mh['checksum']:016X}")

    # --- Database Headers ---
    for idx in range(2):
        print(f"\n{'-' * 70}")
        print(f"DATABASE HEADER {idx} (offset {FILE_HEADER_SIZE * (1 + idx)} bytes)")
        print(f"{'-' * 70}")
        dh = read_database_header(db_path, idx)
        print(f"  Iteration:       {dh['iteration']}")

        bid, midx = decode_meta_block_pointer(dh["meta_block_pointer"])
        if bid == -1:
            print(f"  Meta block ptr:  INVALID (no catalog yet)")
        else:
            print(f"  Meta block ptr:  Block {bid}, Index {midx} (file offset {block_id_to_file_offset(bid):,})")

        bid, midx = decode_meta_block_pointer(dh["free_list_pointer"])
        if bid == -1:
            print(f"  Free list ptr:   INVALID (empty free list)")
        else:
            print(f"  Free list ptr:   Block {bid}, Index {midx}")

        print(f"  Block count:     {dh['block_count']}")
        print(f"  Block size:      {dh['block_size']:,} ({dh['block_size'] // 1024} KB)")
        print(f"  Vector size:     {dh['vector_size']}")

    # --- Active header ---
    active_idx, active = get_active_header(db_path)
    print(f"\n{'=' * 70}")
    print(f"ACTIVE HEADER: Database Header {active_idx} (iteration={active['iteration']})")
    print(f"{'=' * 70}")

    # --- Demonstrate rotation with a second checkpoint ---
    print(f"\n{'~' * 70}")
    print("ROTATION DEMO: doing another checkpoint...")
    print(f"{'~' * 70}")

    con = duckdb.connect(db_path)
    con.execute("INSERT INTO t1 VALUES (4, 'dave')")
    con.execute("CHECKPOINT")
    con.close()

    active_idx2, active2 = get_active_header(db_path)
    print(f"  Before: active = Header {active_idx}, iteration = {active['iteration']}")
    print(f"  After:  active = Header {active_idx2}, iteration = {active2['iteration']}")
    print(f"  Rotated: {'yes' if active_idx != active_idx2 else 'same header (iteration bumped)'}")
    print(f"  Iteration incremented: {active['iteration']} -> {active2['iteration']}")


if __name__ == "__main__":
    main()
