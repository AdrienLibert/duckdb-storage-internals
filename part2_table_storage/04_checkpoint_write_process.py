"""
=============================================================================
DuckDB Internals - Demo 4: Checkpoint Write Process Simulation
=============================================================================

From the article, the write process is:

  SingleFileCheckpointWriter::WriteTable
  +-- TableDataWriter::WriteTableData
  |   +-- DataTable::Checkpoint
  |       +-- RowGroupCollection::Checkpoint
  |       |   +-- RowGroup::WriteToDisk
  |       |   |   +-- StandardColumnData::Checkpoint
  |       |   |       +-- ColumnDataCheckpointer::WriteToDisk
  |       |   +-- RowGroup::Checkpoint  (serialize metadata)
  |       +-- SingleFileTableDataWriter::FinalizeTable
  +-- PartialBlockManager::FlushPartialBlocks

Data flows BOTTOM-UP: lower levels return pointers to upper levels.
  ColumnSegment -> DataPointer
  ColumnData    -> ColumnCheckpointState
  RowGroup      -> RowGroupPointer
  Table         -> CollectionCheckpointState

This script simulates the entire checkpoint process in Python.
=============================================================================
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict
import random
import json

# ═════════════════════════════════════════════════════════════
# Data structures (matching article's C++ classes)
# ═════════════════════════════════════════════════════════════

BLOCK_SIZE = 256 * 1024  # 256 KB
PARTIAL_BLOCK_THRESHOLD = int(0.8 * BLOCK_SIZE)  # 80% = 204,800 bytes
ROW_GROUP_SIZE = 122880
SCAN_CHUNK_SIZE = 2048  # DuckDB scans in 2048-row chunks


@dataclass
class BlockPointer:
    """Points to a location within a data block."""
    block_id: int = -1
    offset: int = 0

    def __repr__(self):
        if self.block_id < 0:
            return "BlockPointer(CONSTANT)"
        return f"BlockPointer(block={self.block_id}, offset={self.offset})"


@dataclass
class MetaBlockPointer:
    """Points to metadata within a meta block list."""
    block_id: int
    meta_block_index: int
    offset: int

    def __repr__(self):
        return f"MetaPtr(blk={self.block_id}, idx={self.meta_block_index}, off={self.offset})"


@dataclass
class Statistics:
    """Column segment statistics."""
    min_value: any = None
    max_value: any = None
    null_count: int = 0
    is_constant: bool = False

    def merge(self, other: 'Statistics'):
        if other.min_value is not None:
            if self.min_value is None or other.min_value < self.min_value:
                self.min_value = other.min_value
        if other.max_value is not None:
            if self.max_value is None or other.max_value > self.max_value:
                self.max_value = other.max_value
        self.null_count += other.null_count


@dataclass
class DataPointer:
    """
    Represents a ColumnSegment's metadata.
    From: DataPointer::Serialize()
      - row_start, tuple_count
      - block_pointer (block_id + offset)
      - compression_type
      - statistics
    """
    row_start: int = 0
    tuple_count: int = 0
    block_pointer: BlockPointer = field(default_factory=BlockPointer)
    compression_type: str = "Uncompressed"
    statistics: Statistics = field(default_factory=Statistics)

    def serialize(self) -> dict:
        return {
            "row_start": self.row_start,
            "tuple_count": self.tuple_count,
            "block_pointer": str(self.block_pointer),
            "compression_type": self.compression_type,
            "stats": f"min={self.statistics.min_value}, max={self.statistics.max_value}"
        }


@dataclass
class RowGroupPointer:
    """
    From RowGroup::Serialize():
      - row_start, tuple_count
      - data_pointers (meta block pointers to column data metadata)
      - deletes_pointers (meta block pointers to version info)
    """
    row_start: int = 0
    tuple_count: int = 0
    data_pointers: List[MetaBlockPointer] = field(default_factory=list)
    deletes_pointers: List[MetaBlockPointer] = field(default_factory=list)


# ═════════════════════════════════════════════════════════════
# Checkpoint state classes (context for bottom-up data flow)
# ═════════════════════════════════════════════════════════════

class PartialBlockManager:
    """Manages allocation of 256-KB data blocks."""

    def __init__(self):
        self.next_block_id = 0
        self.partial_blocks: Dict[int, int] = {}  # block_id -> bytes_used
        self.flushed_blocks: List[int] = []

    def get_block_allocation(self, segment_size: int) -> BlockPointer:
        """
        From the article:
          If segment_size > 80% of 256KB -> new block
          Else -> try to fit in a partial block
        """
        if segment_size > PARTIAL_BLOCK_THRESHOLD:
            # Needs its own block
            block_id = self.next_block_id
            self.next_block_id += 1
            self.flushed_blocks.append(block_id)
            return BlockPointer(block_id=block_id, offset=0)
        else:
            # Try to find a partial block with enough space
            for bid, used in self.partial_blocks.items():
                if used + segment_size <= BLOCK_SIZE:
                    offset = used
                    self.partial_blocks[bid] = used + segment_size
                    return BlockPointer(block_id=bid, offset=offset)

            # No space found, allocate new partial block
            block_id = self.next_block_id
            self.next_block_id += 1
            self.partial_blocks[block_id] = segment_size
            return BlockPointer(block_id=block_id, offset=0)

    def flush_partial_blocks(self):
        """Flush remaining partial blocks to disk."""
        for bid in self.partial_blocks:
            self.flushed_blocks.append(bid)
        count = len(self.partial_blocks)
        self.partial_blocks.clear()
        return count


class MetadataWriter:
    """Simulates writing to a meta block list."""

    def __init__(self, name: str):
        self.name = name
        self.next_meta_block_id = 100  # Start at 100 to distinguish from data blocks
        self.current_offset = 0
        self.written_entries: List[dict] = []

    def get_meta_block_pointer(self) -> MetaBlockPointer:
        return MetaBlockPointer(
            block_id=self.next_meta_block_id,
            meta_block_index=0,
            offset=self.current_offset
        )

    def write(self, data: dict):
        self.written_entries.append(data)
        self.current_offset += 1  # Simplified


class ColumnCheckpointState:
    """Corresponds to a Column Data. Collects DataPointers."""

    def __init__(self, column_name: str):
        self.column_name = column_name
        self.data_pointers: List[DataPointer] = []
        self.validity_data_pointers: List[DataPointer] = []
        self.global_stats = Statistics()

    def flush_segment(self, row_start: int, row_count: int,
                      segment_size: int, stats: Statistics,
                      block_mgr: PartialBlockManager, is_validity: bool = False):
        """
        Simulates ColumnCheckpointState::FlushSegmentInternal.
        """
        # 1. Merge statistics
        self.global_stats.merge(stats)

        dp = DataPointer(
            row_start=row_start,
            tuple_count=row_count,
            statistics=stats
        )

        # 2. Check for constants
        if stats.is_constant:
            dp.block_pointer = BlockPointer(block_id=-1, offset=0)
            dp.compression_type = "Constant"
        else:
            # 3. Allocate block space
            dp.block_pointer = block_mgr.get_block_allocation(segment_size)
            dp.compression_type = "Uncompressed"

        if is_validity:
            self.validity_data_pointers.append(dp)
        else:
            self.data_pointers.append(dp)

        return dp


class RowGroupWriteData:
    """Corresponds to a Row Group's checkpoint data."""

    def __init__(self, rg_index: int):
        self.rg_index = rg_index
        self.states: List[ColumnCheckpointState] = []
        self.statistics: List[Statistics] = []


class CollectionCheckpointState:
    """Corresponds to the whole Row Group Collection."""

    def __init__(self):
        self.row_group_write_data: List[RowGroupWriteData] = []
        self.row_group_pointers: List[RowGroupPointer] = []


# ═════════════════════════════════════════════════════════════
# SIMULATION: Full Checkpoint Process
# ═════════════════════════════════════════════════════════════

def simulate_checkpoint():
    print("=" * 70)
    print("SIMULATING THE DUCKDB CHECKPOINT WRITE PROCESS")
    print("=" * 70)

    # Table definition
    columns = [
        {"name": "id",     "type": "INTEGER", "bytes_per_row": 4, "nullable": False},
        {"name": "name",   "type": "VARCHAR", "bytes_per_row": 20, "nullable": False},
        {"name": "value",  "type": "DOUBLE",  "bytes_per_row": 8, "nullable": True},
    ]
    total_rows = 300000

    # Initialize managers
    block_mgr = PartialBlockManager()
    metadata_writer = MetadataWriter("catalog_metadata")
    table_metadata_writer = MetadataWriter("table_metadata")

    print(f"\n  Table: test_table")
    print(f"  Columns: {', '.join(c['name'] + ' ' + c['type'] for c in columns)}")
    print(f"  Total rows: {total_rows:,}")
    print(f"  Row group size: {ROW_GROUP_SIZE:,}")

    # Calculate row groups
    num_row_groups = (total_rows + ROW_GROUP_SIZE - 1) // ROW_GROUP_SIZE
    print(f"  Row groups: {num_row_groups}")

    # ─────────────────────────────────────────────────────────
    # Phase 1: RowGroup::WriteToDisk -> ColumnData::Checkpoint
    # Bottom-up: generate DataPointers
    # ─────────────────────────────────────────────────────────
    print("\n" + "-" * 70)
    print("PHASE 1: WriteToDisk (generate DataPointers for each ColumnSegment)")
    print("-" * 70)

    collection_state = CollectionCheckpointState()

    for rg_idx in range(num_row_groups):
        rg_start = rg_idx * ROW_GROUP_SIZE
        rg_count = min(ROW_GROUP_SIZE, total_rows - rg_start)

        print(f"\n  RowGroup {rg_idx}: rows {rg_start:,} - {rg_start + rg_count - 1:,}")

        rg_write_data = RowGroupWriteData(rg_idx)

        for col in columns:
            col_state = ColumnCheckpointState(col["name"])
            bytes_per_row = col["bytes_per_row"]

            # Calculate how many rows fit in a 256-KB segment
            rows_per_segment = BLOCK_SIZE // bytes_per_row
            num_segments = (rg_count + rows_per_segment - 1) // rows_per_segment

            print(f"    Column '{col['name']}' ({col['type']}, {bytes_per_row}B/row):")
            print(f"      rows_per_segment={rows_per_segment:,}, segments={num_segments}")

            rows_written = 0
            for seg_idx in range(num_segments):
                seg_start = rg_start + rows_written
                seg_count = min(rows_per_segment, rg_count - rows_written)
                seg_size = seg_count * bytes_per_row

                stats = Statistics(
                    min_value=seg_start,
                    max_value=seg_start + seg_count - 1,
                    is_constant=False
                )

                dp = col_state.flush_segment(seg_start, seg_count, seg_size, stats, block_mgr)
                print(f"      Segment {seg_idx}: {dp.serialize()}")
                rows_written += seg_count

            # Validity column (all not-null -> constant!)
            validity_stats = Statistics(is_constant=True, null_count=0)
            validity_dp = col_state.flush_segment(
                rg_start, rg_count, 0, validity_stats, block_mgr, is_validity=True
            )
            print(f"      Validity: {validity_dp.serialize()}")

            rg_write_data.states.append(col_state)
            rg_write_data.statistics.append(col_state.global_stats)

        collection_state.row_group_write_data.append(rg_write_data)

    # ─────────────────────────────────────────────────────────
    # Phase 2: RowGroup::Checkpoint -> serialize column metadata
    # ─────────────────────────────────────────────────────────
    print("\n" + "-" * 70)
    print("PHASE 2: RowGroup::Checkpoint (serialize metadata, return RowGroupPointers)")
    print("-" * 70)

    global_stats = [Statistics() for _ in columns]

    for rg_data in collection_state.row_group_write_data:
        rg_idx = rg_data.rg_index
        rg_start = rg_idx * ROW_GROUP_SIZE
        rg_count = min(ROW_GROUP_SIZE, total_rows - rg_start)

        rg_pointer = RowGroupPointer(row_start=rg_start, tuple_count=rg_count)

        print(f"\n  RowGroup {rg_idx}:")

        # 1. Merge stats
        for i, stats in enumerate(rg_data.statistics):
            global_stats[i].merge(stats)

        # 2. For each column, get meta pointer and serialize
        for state in rg_data.states:
            meta_ptr = table_metadata_writer.get_meta_block_pointer()
            rg_pointer.data_pointers.append(meta_ptr)

            # Serialize column data metadata
            serialized = {
                "data_pointers": [dp.serialize() for dp in state.data_pointers],
                "validity": [dp.serialize() for dp in state.validity_data_pointers]
            }
            table_metadata_writer.write(serialized)
            print(f"    Column '{state.column_name}' metadata -> {meta_ptr}")

        # 3. Version info (deletes) - simulate empty
        rg_pointer.deletes_pointers = []
        print(f"    Version info: (no deletes)")

        collection_state.row_group_pointers.append(rg_pointer)

    # ─────────────────────────────────────────────────────────
    # Phase 3: FinalizeTable -> serialize row group pointers
    # ─────────────────────────────────────────────────────────
    print("\n" + "-" * 70)
    print("PHASE 3: FinalizeTable (serialize RowGroupPointers + global stats)")
    print("-" * 70)

    # 1. Get meta block pointer for table metadata
    table_pointer = table_metadata_writer.get_meta_block_pointer()
    print(f"\n  Table metadata pointer: {table_pointer}")

    # 2. Serialize global stats
    for i, col in enumerate(columns):
        stats_data = {
            "column": col["name"],
            "min": global_stats[i].min_value,
            "max": global_stats[i].max_value,
            "null_count": global_stats[i].null_count
        }
        table_metadata_writer.write(stats_data)
        print(f"  Global stats for '{col['name']}': min={global_stats[i].min_value}, "
              f"max={global_stats[i].max_value}")

    # 3. Serialize row group pointers
    table_metadata_writer.write({"row_group_count": len(collection_state.row_group_pointers)})
    for rg_ptr in collection_state.row_group_pointers:
        rg_serialized = {
            "row_start": rg_ptr.row_start,
            "tuple_count": rg_ptr.tuple_count,
            "data_pointers": [str(p) for p in rg_ptr.data_pointers],
            "delete_pointers": [str(p) for p in rg_ptr.deletes_pointers]
        }
        table_metadata_writer.write(rg_serialized)
        print(f"  RowGroupPointer: start={rg_ptr.row_start:,}, count={rg_ptr.tuple_count:,}")

    # 4. Write to catalog (metadata_writer)
    catalog_entry = {
        "catalog_type": "TABLE_ENTRY",
        "schema": "main",
        "table": "test_table",
        "columns": [c["name"] + " " + c["type"] for c in columns],
        "table_pointer": str(table_pointer),
        "total_rows": total_rows,
        "index_pointers": []
    }
    metadata_writer.write(catalog_entry)
    print(f"\n  Catalog entry written with table_pointer -> {table_pointer}")

    # ─────────────────────────────────────────────────────────
    # Phase 4: Flush partial blocks
    # ─────────────────────────────────────────────────────────
    print("\n" + "-" * 70)
    print("PHASE 4: FlushPartialBlocks")
    print("-" * 70)

    flushed = block_mgr.flush_partial_blocks()
    print(f"\n  Flushed {flushed} partial blocks")
    print(f"  Total data blocks used: {len(block_mgr.flushed_blocks)}")
    print(f"  Block IDs: {block_mgr.flushed_blocks}")

    # ─────────────────────────────────────────────────────────
    # Summary: 4 storage locations
    # ─────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("SUMMARY: 4 Storage Locations (matching the article's diagram)")
    print("=" * 70)

    print(f"""
  1. CATALOG METADATA (metadata_writer):
     - {len(metadata_writer.written_entries)} entries written
     - Contains: table name, columns, table_pointer, total_rows

  2. TABLE STRUCTURAL METADATA (table_metadata_writer):
     - {len(table_metadata_writer.written_entries)} entries written
     - Contains: global stats, RowGroupPointers, ColumnData metadata

  3. VERSION INFO (delete pointers):
     - Per row group, separate meta block list
     - Currently empty (no deletes)

  4. ACTUAL DATA (256-KB data blocks):
     - {len(block_mgr.flushed_blocks)} blocks allocated
     - Block size: {BLOCK_SIZE:,} bytes (256 KB)
     - Total data size: ~{len(block_mgr.flushed_blocks) * BLOCK_SIZE / 1024 / 1024:.1f} MB
""")


simulate_checkpoint()
