"""
Part 1 - Demo 02: Meta Blocks
===============================
Metadata in DuckDB is stored in 4088-byte Meta Blocks.

Key facts:
- Each 256KB Data Block holds 64 Meta Blocks (tightly packed, no gaps)
- Meta Block size = AlignFloor((256KB - 8B checksum) / 64) = 4088 bytes
- Each Meta Block = 8B next-pointer + 4080B content
- Pointer = -1 means end of chain
- Meta Block Pointer encoding: upper 8 bits = index, lower 56 bits = block ID

This script simulates Meta Block allocation, chaining, and traversal,
then verifies the math against a real DuckDB file.
"""
import duckdb
import struct
import os
import tempfile


# ============================================================
# Constants
# ============================================================
BLOCK_SIZE = 262144              # 256 KB
CHECKSUM_SIZE = 8                # first 8B of each data block
METADATA_BLOCK_COUNT = 64        # meta blocks per data block
FILE_HEADER_SIZE = 4096
DATA_START_OFFSET = 3 * FILE_HEADER_SIZE
INVALID_BLOCK = 0xFFFFFFFFFFFFFFFF


def meta_block_size() -> int:
    """Replicate DuckDB's MetadataManager::GetMetadataBlockSize()."""
    raw = (BLOCK_SIZE - CHECKSUM_SIZE) // METADATA_BLOCK_COUNT  # = 4095
    aligned = (raw // 8) * 8  # AlignValueFloor to 8 = 4088
    return aligned


def meta_block_content_size() -> int:
    """Usable content per meta block (excluding the 8B next-pointer)."""
    return meta_block_size() - 8  # 4080


def meta_block_offset_in_data_block(index: int) -> int:
    """Byte offset of meta block `index` within a data block (after checksum)."""
    return CHECKSUM_SIZE + index * meta_block_size()


def decode_meta_block_pointer(raw: int) -> tuple:
    if raw == INVALID_BLOCK:
        return (-1, -1)
    index = (raw >> 56) & 0xFF
    block_id = raw & 0x00FFFFFFFFFFFFFF
    return (block_id, index)


def file_offset_of_meta_block(block_id: int, index: int) -> int:
    """Absolute file offset of a meta block."""
    block_start = DATA_START_OFFSET + block_id * BLOCK_SIZE
    return block_start + meta_block_offset_in_data_block(index)


# ============================================================
# Simulation: Meta Block Allocator
# ============================================================
class SimMetadataManager:
    """Simulates DuckDB's MetadataManager allocation logic."""

    def __init__(self):
        self.blocks = {}       # block_id -> list of free indices
        self.next_block_id = 0

    def allocate_new_block(self) -> int:
        block_id = self.next_block_id
        self.next_block_id += 1
        # 64 meta block slots, free_blocks in descending order (earlier preferred)
        self.blocks[block_id] = list(range(METADATA_BLOCK_COUNT - 1, -1, -1))
        return block_id

    def allocate_handle(self) -> tuple:
        """Returns (block_id, index) for a free meta block."""
        # Find a block with free meta blocks
        free_block = None
        for bid, free_list in self.blocks.items():
            if free_list:
                free_block = bid
                break
        if free_block is None:
            free_block = self.allocate_new_block()

        index = self.blocks[free_block].pop()
        return (free_block, index)


class SimMetaBlockChain:
    """Simulates writing metadata across chained meta blocks."""

    def __init__(self, manager: SimMetadataManager):
        self.manager = manager
        self.chain = []  # list of (block_id, index)
        self.current_used = 0
        self._new_block()

    def _new_block(self):
        handle = self.manager.allocate_handle()
        if self.chain:
            pass  # In real DuckDB, previous block's first 8B would point here
        self.chain.append(handle)
        self.current_used = 8  # reserve 8B for next-pointer

    def write(self, num_bytes: int):
        """Simulate writing num_bytes of metadata."""
        remaining = num_bytes
        while remaining > 0:
            available = meta_block_size() - self.current_used
            if available == 0:
                self._new_block()
                available = meta_block_size() - self.current_used
            consume = min(remaining, available)
            self.current_used += consume
            remaining -= consume

    def total_blocks_used(self) -> int:
        return len(self.chain)


# ============================================================
# Read real meta block chain from a DuckDB file
# ============================================================
def walk_meta_block_chain(filepath: str, block_id: int, index: int, max_steps: int = 100) -> list:
    """Follow a meta block chain, return list of (block_id, index, first_16_bytes_hex)."""
    chain = []
    with open(filepath, "rb") as f:
        current_bid, current_idx = block_id, index
        for _ in range(max_steps):
            if current_bid == -1 or current_bid == (INVALID_BLOCK & 0x00FFFFFFFFFFFFFF):
                break
            offset = file_offset_of_meta_block(current_bid, current_idx)
            f.seek(offset)
            data = f.read(meta_block_size())
            next_ptr = struct.unpack_from("<Q", data, 0)[0]
            content_preview = data[8:24].hex()
            chain.append((current_bid, current_idx, content_preview))
            current_bid, current_idx = decode_meta_block_pointer(next_ptr)
    return chain


# ============================================================
# Demo
# ============================================================
def main():
    print("=" * 70)
    print("META BLOCKS DEMO")
    print("=" * 70)

    # --- Math verification ---
    mbs = meta_block_size()
    mbc = meta_block_content_size()
    print(f"\n--- Meta Block Math ---")
    print(f"  Block size:            {BLOCK_SIZE:,} bytes (256 KB)")
    print(f"  Checksum:              {CHECKSUM_SIZE} bytes")
    print(f"  Usable per data block: {BLOCK_SIZE - CHECKSUM_SIZE:,} bytes")
    print(f"  Meta blocks per block: {METADATA_BLOCK_COUNT}")
    print(f"  Raw size:              ({BLOCK_SIZE} - {CHECKSUM_SIZE}) / {METADATA_BLOCK_COUNT} = {(BLOCK_SIZE - CHECKSUM_SIZE) / METADATA_BLOCK_COUNT:.1f}")
    print(f"  AlignFloor to 8:       {mbs} bytes  <-- meta block size")
    print(f"  Next-pointer:          8 bytes")
    print(f"  Content per block:     {mbc} bytes")
    print(f"  Total used:            {CHECKSUM_SIZE} + {METADATA_BLOCK_COUNT} x {mbs} = {CHECKSUM_SIZE + METADATA_BLOCK_COUNT * mbs:,} bytes")
    print(f"  Wasted per data block: {BLOCK_SIZE - CHECKSUM_SIZE - METADATA_BLOCK_COUNT * mbs} bytes")

    # --- Pointer encoding ---
    print(f"\n--- Meta Block Pointer Encoding ---")
    print(f"  64-bit pointer = [8-bit index | 56-bit block_id]")
    # Example: block_id=5, index=3 -> 0x0300000000000005
    example_ptr = (3 << 56) | 5
    bid, idx = decode_meta_block_pointer(example_ptr)
    print(f"  Example: 0x{example_ptr:016X} -> block_id={bid}, index={idx}")
    print(f"  File offset: {file_offset_of_meta_block(bid, idx):,} bytes")

    # --- Simulation ---
    print(f"\n--- Allocation Simulation ---")
    mgr = SimMetadataManager()
    chain = SimMetaBlockChain(mgr)
    # Simulate writing 50KB of catalog metadata
    payload = 50_000
    chain.write(payload)
    print(f"  Writing {payload:,} bytes of metadata")
    print(f"  Meta blocks used:      {chain.total_blocks_used()}")
    print(f"  Capacity per block:    {mbc} bytes content")
    print(f"  Expected blocks:       ceil({payload}/{mbc}) = {-(-payload // mbc)}")
    print(f"  Data blocks allocated: {mgr.next_block_id}")
    print(f"  Chain: {chain.chain}")

    # --- Real file inspection ---
    print(f"\n--- Real DuckDB File Chain Walk ---")
    db_path = os.path.join(tempfile.gettempdir(), "part1_demo_meta.duckdb")
    if os.path.exists(db_path):
        os.remove(db_path)

    con = duckdb.connect(db_path)
    con.execute("CREATE TABLE t1 (id INTEGER, name VARCHAR)")
    con.execute("INSERT INTO t1 VALUES (1, 'hello'), (2, 'world')")
    # Create several schemas/tables to produce more catalog metadata
    for i in range(5):
        con.execute(f"CREATE TABLE extra_{i} (a INT, b VARCHAR, c DOUBLE)")
    con.execute("CHECKPOINT")
    con.close()

    # Read active header to get catalog meta block pointer
    with open(db_path, "rb") as f:
        # Read both database headers, pick active
        f.seek(FILE_HEADER_SIZE)
        h0_data = f.read(FILE_HEADER_SIZE)
        h1_data = f.read(FILE_HEADER_SIZE)

    iter0 = struct.unpack_from("<Q", h0_data, 8)[0]
    iter1 = struct.unpack_from("<Q", h1_data, 8)[0]
    active_data = h0_data if iter0 >= iter1 else h1_data
    active_idx = 0 if iter0 >= iter1 else 1

    meta_ptr = struct.unpack_from("<Q", active_data, 16)[0]
    bid, idx = decode_meta_block_pointer(meta_ptr)
    print(f"  Active header: {active_idx} (iteration={max(iter0, iter1)})")
    print(f"  Catalog meta block pointer: block_id={bid}, index={idx}")
    print(f"  File offset: {file_offset_of_meta_block(bid, idx):,} bytes")

    chain_entries = walk_meta_block_chain(db_path, bid, idx)
    print(f"  Chain length: {len(chain_entries)} meta block(s)")
    for i, (b, ix, preview) in enumerate(chain_entries):
        marker = "HEAD" if i == 0 else ("TAIL" if i == len(chain_entries) - 1 else f"  {i} ")
        print(f"    [{marker}] Block {b}, Index {ix} | content preview: {preview}")


if __name__ == "__main__":
    main()
