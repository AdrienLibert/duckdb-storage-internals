"""
Part 1 - Demo 04: Free List Management
========================================
DuckDB tracks free (reusable) data blocks via a Free List stored in its
own Meta Block chain. The Free List pointer lives in the Database Header.

Key concepts:
- DuckDB never modifies data blocks in-place. Old blocks become free.
- Free list is written during checkpoint (WriteHeader).
- Meta blocks for the free list must be PRE-ALLOCATED before writing,
  because allocating during write would change the free list itself.
- Meta blocks share data blocks (64 per 256KB). When all 64 are freed,
  the entire data block goes to the free list.
- "modified_blocks" from last checkpoint can be freed this checkpoint.

This script demonstrates free list growth through repeated checkpoints
and shows how block reuse works.
"""
import duckdb
import struct
import os
import tempfile


FILE_HEADER_SIZE = 4096
BLOCK_SIZE = 262144
DATA_START_OFFSET = 3 * FILE_HEADER_SIZE
CHECKSUM_SIZE = 8
METADATA_BLOCK_COUNT = 64
INVALID_BLOCK = 0xFFFFFFFFFFFFFFFF


def meta_block_size() -> int:
    return ((BLOCK_SIZE - CHECKSUM_SIZE) // METADATA_BLOCK_COUNT // 8) * 8


def decode_meta_block_pointer(raw: int) -> tuple:
    if raw == INVALID_BLOCK:
        return (-1, -1)
    return (raw & 0x00FFFFFFFFFFFFFF, (raw >> 56) & 0xFF)


def file_offset_of_meta_block(block_id: int, index: int) -> int:
    return DATA_START_OFFSET + block_id * BLOCK_SIZE + CHECKSUM_SIZE + index * meta_block_size()


def read_active_header(filepath: str) -> dict:
    with open(filepath, "rb") as f:
        f.seek(FILE_HEADER_SIZE)
        h0 = f.read(FILE_HEADER_SIZE)
        h1 = f.read(FILE_HEADER_SIZE)

    iter0 = struct.unpack_from("<Q", h0, 8)[0]
    iter1 = struct.unpack_from("<Q", h1, 8)[0]
    active = h0 if iter0 >= iter1 else h1
    active_idx = 0 if iter0 >= iter1 else 1

    meta_ptr = struct.unpack_from("<Q", active, 16)[0]
    free_ptr = struct.unpack_from("<Q", active, 24)[0]
    block_count = struct.unpack_from("<Q", active, 32)[0]
    iteration = struct.unpack_from("<Q", active, 8)[0]

    return {
        "index": active_idx,
        "iteration": iteration,
        "meta_block_pointer": meta_ptr,
        "free_list_pointer": free_ptr,
        "block_count": block_count,
    }


def read_free_list_from_chain(filepath: str, block_id: int, index: int) -> dict:
    """
    Read the Free List meta block chain.
    Format: uint64 free_count, then free_count x block_id_t,
            uint64 multi_use_count, then multi_use entries,
            uint64 metadata_block_count, then metadata block map entries.
    """
    mbs = meta_block_size()

    # Collect all content bytes from the chain
    content = bytearray()
    with open(filepath, "rb") as f:
        cur_bid, cur_idx = block_id, index
        while cur_bid != -1:
            offset = file_offset_of_meta_block(cur_bid, cur_idx)
            f.seek(offset)
            data = f.read(mbs)
            next_ptr = struct.unpack_from("<Q", data, 0)[0]
            content.extend(data[8:])
            cur_bid, cur_idx = decode_meta_block_pointer(next_ptr)

    if len(content) < 8:
        return {"free_blocks": [], "multi_use_blocks": [], "metadata_blocks": []}

    pos = 0

    # Free list
    free_count = struct.unpack_from("<Q", content, pos)[0]
    pos += 8
    free_blocks = []
    for _ in range(min(free_count, 1000)):  # safety cap
        bid = struct.unpack_from("<q", content, pos)[0]
        pos += 8
        free_blocks.append(bid)

    # Multi-use blocks
    multi_count = struct.unpack_from("<Q", content, pos)[0]
    pos += 8
    multi_use = []
    for _ in range(min(multi_count, 1000)):
        bid = struct.unpack_from("<q", content, pos)[0]
        pos += 8
        count = struct.unpack_from("<I", content, pos)[0]
        pos += 4
        multi_use.append((bid, count))

    # Metadata blocks map
    meta_count = struct.unpack_from("<Q", content, pos)[0]
    pos += 8
    meta_blocks = []
    for _ in range(min(meta_count, 1000)):
        bid = struct.unpack_from("<q", content, pos)[0]
        pos += 8
        idx_val = struct.unpack_from("<Q", content, pos)[0]
        pos += 8
        meta_blocks.append((bid, idx_val))

    return {
        "free_blocks": free_blocks,
        "multi_use_blocks": multi_use,
        "metadata_blocks": meta_blocks,
    }


def main():
    print("=" * 70)
    print("FREE LIST MANAGEMENT DEMO")
    print("=" * 70)

    db_path = os.path.join(tempfile.gettempdir(), "part1_demo_freelist.duckdb")
    if os.path.exists(db_path):
        os.remove(db_path)

    # --- Step 1: Create initial data ---
    print("\n--- Step 1: Initial creation ---")
    con = duckdb.connect(db_path)
    con.execute("CREATE TABLE t1 (id INTEGER, data VARCHAR)")
    con.execute("INSERT INTO t1 SELECT i, repeat('x', 100) FROM range(10000) t(i)")
    con.execute("CHECKPOINT")
    con.close()

    hdr = read_active_header(db_path)
    file_size = os.path.getsize(db_path)
    print(f"  File size:    {file_size:,} bytes ({file_size / 1024:.0f} KB)")
    print(f"  Block count:  {hdr['block_count']}")
    print(f"  Iteration:    {hdr['iteration']}")

    bid, idx = decode_meta_block_pointer(hdr["free_list_pointer"])
    if bid == -1:
        print(f"  Free list:    EMPTY (no free blocks yet)")
    else:
        fl = read_free_list_from_chain(db_path, bid, idx)
        print(f"  Free blocks:  {len(fl['free_blocks'])} -> {fl['free_blocks']}")
        print(f"  Multi-use:    {len(fl['multi_use_blocks'])}")
        print(f"  Meta blocks:  {len(fl['metadata_blocks'])}")

    # --- Step 2: Delete data and checkpoint (creates free blocks) ---
    print(f"\n--- Step 2: DELETE + CHECKPOINT (creates version info, no immediate free) ---")
    con = duckdb.connect(db_path)
    con.execute("DELETE FROM t1 WHERE id > 5000")
    con.execute("CHECKPOINT")
    con.close()

    hdr2 = read_active_header(db_path)
    file_size2 = os.path.getsize(db_path)
    print(f"  File size:    {file_size2:,} bytes ({file_size2 / 1024:.0f} KB)")
    print(f"  Block count:  {hdr2['block_count']}")
    print(f"  Iteration:    {hdr2['iteration']}")

    bid, idx = decode_meta_block_pointer(hdr2["free_list_pointer"])
    if bid == -1:
        print(f"  Free list:    EMPTY")
    else:
        fl2 = read_free_list_from_chain(db_path, bid, idx)
        print(f"  Free blocks:  {len(fl2['free_blocks'])} -> {fl2['free_blocks'][:10]}{'...' if len(fl2['free_blocks']) > 10 else ''}")

    # --- Step 3: VACUUM reclaims space, then checkpoint ---
    print(f"\n--- Step 3: VACUUM + CHECKPOINT (rewrites data, frees old blocks) ---")
    con = duckdb.connect(db_path)
    con.execute("VACUUM")
    con.execute("CHECKPOINT")
    con.close()

    hdr3 = read_active_header(db_path)
    file_size3 = os.path.getsize(db_path)
    print(f"  File size:    {file_size3:,} bytes ({file_size3 / 1024:.0f} KB)")
    print(f"  Block count:  {hdr3['block_count']}")
    print(f"  Iteration:    {hdr3['iteration']}")

    bid, idx = decode_meta_block_pointer(hdr3["free_list_pointer"])
    if bid == -1:
        print(f"  Free list:    EMPTY")
    else:
        fl3 = read_free_list_from_chain(db_path, bid, idx)
        print(f"  Free blocks:  {len(fl3['free_blocks'])} -> {fl3['free_blocks'][:10]}{'...' if len(fl3['free_blocks']) > 10 else ''}")

    # --- Step 4: Another checkpoint to see rotation and meta block reuse ---
    print(f"\n--- Step 4: INSERT new data + CHECKPOINT (block reuse) ---")
    con = duckdb.connect(db_path)
    con.execute("INSERT INTO t1 SELECT i, repeat('y', 50) FROM range(5000) t(i)")
    con.execute("CHECKPOINT")
    con.close()

    hdr4 = read_active_header(db_path)
    file_size4 = os.path.getsize(db_path)
    print(f"  File size:    {file_size4:,} bytes ({file_size4 / 1024:.0f} KB)")
    print(f"  Block count:  {hdr4['block_count']}")
    print(f"  Iteration:    {hdr4['iteration']}")

    bid, idx = decode_meta_block_pointer(hdr4["free_list_pointer"])
    if bid == -1:
        print(f"  Free list:    EMPTY")
    else:
        fl4 = read_free_list_from_chain(db_path, bid, idx)
        print(f"  Free blocks:  {len(fl4['free_blocks'])} -> {fl4['free_blocks'][:10]}{'...' if len(fl4['free_blocks']) > 10 else ''}")

    # --- Summary ---
    print(f"\n{'=' * 70}")
    print("SUMMARY: Block lifecycle")
    print(f"{'=' * 70}")
    print(f"  Step 1 (create):  {hdr['block_count']} blocks, file={file_size // 1024} KB")
    print(f"  Step 2 (delete):  {hdr2['block_count']} blocks, file={file_size2 // 1024} KB")
    print(f"  Step 3 (vacuum):  {hdr3['block_count']} blocks, file={file_size3 // 1024} KB")
    print(f"  Step 4 (insert):  {hdr4['block_count']} blocks, file={file_size4 // 1024} KB")
    print()
    print("  Key insight: DELETE doesn't free blocks (only marks version info).")
    print("  VACUUM rewrites data without deleted rows, freeing old blocks.")
    print("  New INSERTs can reuse freed blocks from the free list.")


if __name__ == "__main__":
    main()
