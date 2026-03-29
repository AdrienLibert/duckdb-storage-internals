"""
Exercise — Part 2: Table Storage Format
=========================================
Implement DuckDB's storage internals in pure Python.

You will build: segment tree binary search, checkpoint state hierarchy,
block allocation logic, and constant segment detection.

Instructions:
  1. Replace every `None  # TODO` with the correct expression/code.
  2. Run this file: python exercise_part2_table_storage.py
  3. Each section prints PASS/FAIL. Aim for all PASS.
"""

import duckdb

# ─────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────

ROW_GROUP_SIZE   = 122_880       # default max rows per row group
VECTOR_SIZE      = 2048          # default vector size
DATA_BLOCK_SIZE  = 262_144       # 256 KB
BLOCK_THRESHOLD  = 0.80          # 80% threshold for own block vs partial
INVALID_BLOCK    = -1


# =============================================================
# Exercise 1: Row Group Math
# =============================================================

def calculate_row_groups(total_rows: int) -> list[tuple[int, int]]:
    """
    Given total_rows, return a list of (start_row, count) for each row group.

    Rules:
      - Each row group holds at most ROW_GROUP_SIZE rows
      - Row groups are numbered starting from row 0
      - The last row group may have fewer rows

    Example: 300,000 rows -> 3 row groups:
      [(0, 122880), (122880, 122880), (245760, 54240)]
    """
    row_groups = []
    # TODO: build the list of (start, count) tuples
    return row_groups


def check_row_groups():
    score = 0

    rg = calculate_row_groups(300_000)
    ok = len(rg) == 3
    print(f"  300K rows -> 3 row groups: {'PASS' if ok else f'FAIL (got {len(rg)})'}")
    score += ok

    ok = rg[0] == (0, 122_880) if len(rg) > 0 else False
    print(f"  first RG starts at 0 with 122880 rows: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = rg[-1] == (245_760, 54_240) if len(rg) > 0 else False
    print(f"  last RG is (245760, 54240): {'PASS' if ok else 'FAIL'}")
    score += ok

    rg2 = calculate_row_groups(122_880)
    ok = len(rg2) == 1 and rg2[0] == (0, 122_880)
    print(f"  exactly 1 RG for 122880 rows: {'PASS' if ok else 'FAIL'}")
    score += ok

    rg3 = calculate_row_groups(0)
    ok = len(rg3) == 0
    print(f"  0 rows -> 0 row groups: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 5

print("\n" + "="*60)
print("Exercise 1: Row Group Math")
print("="*60)
s, t = check_row_groups()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 2: Segment Tree Binary Search
# =============================================================

class SegmentBase:
    """A segment covering [start, start+count) rows."""
    def __init__(self, start: int, count: int):
        self.start = start
        self.count = count

    def __repr__(self):
        return f"Segment(start={self.start}, count={self.count})"


class SegmentTree:
    """
    An ordered array of SegmentBase objects with binary search.

    This mimics DuckDB's SegmentTree — NOT an actual tree data structure,
    but a sorted array that supports O(log n) lookup by Row ID.
    """
    def __init__(self):
        self.nodes: list[SegmentBase] = []

    def append(self, segment: SegmentBase):
        self.nodes.append(segment)

    def find_segment(self, row_id: int) -> SegmentBase | None:
        """
        Binary search for the segment containing row_id.

        Return the segment where: segment.start <= row_id < segment.start + segment.count
        Return None if row_id is out of range.
        """
        if not self.nodes:
            return None

        lower = 0
        upper = len(self.nodes) - 1

        # TODO: implement binary search
        # Hint: compare row_id against each segment's start..start+count range

        return None  # TODO: return the correct segment or None


def check_binary_search():
    score = 0

    tree = SegmentTree()
    # 5 segments of varying sizes
    tree.append(SegmentBase(0, 65536))
    tree.append(SegmentBase(65536, 65536))
    tree.append(SegmentBase(131072, 40000))
    tree.append(SegmentBase(171072, 65536))
    tree.append(SegmentBase(236608, 10000))

    seg = tree.find_segment(0)
    ok = seg is not None and seg.start == 0
    print(f"  row 0 -> first segment: {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(65535)
    ok = seg is not None and seg.start == 0
    print(f"  row 65535 -> first segment: {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(65536)
    ok = seg is not None and seg.start == 65536
    print(f"  row 65536 -> second segment: {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(150000)
    ok = seg is not None and seg.start == 131072
    print(f"  row 150000 -> third segment: {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(246607)
    ok = seg is not None and seg.start == 236608
    print(f"  row 246607 (last valid): {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(246608)
    ok = seg is None
    print(f"  row 246608 (out of range) -> None: {'PASS' if ok else 'FAIL'}")
    score += ok

    seg = tree.find_segment(999999)
    ok = seg is None
    print(f"  row 999999 (way out) -> None: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 7

print("="*60)
print("Exercise 2: Segment Tree Binary Search")
print("="*60)
s, t = check_binary_search()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 3: Block Allocation Logic
# =============================================================

class BlockPointer:
    def __init__(self, block_id: int, offset: int):
        self.block_id = block_id
        self.offset = offset

    def __repr__(self):
        return f"BlockPointer(block_id={self.block_id}, offset={self.offset})"


class PartialBlockManager:
    """
    Manages partially-filled 256-KB blocks.

    When a segment is too small for its own block (≤ 80% of 256 KB),
    it gets packed into a shared partial block.
    """
    def __init__(self):
        self.next_block_id = 0
        self.partial_blocks: list[dict] = []  # [{"block_id": int, "used": int}]

    def allocate(self, segment_size: int) -> BlockPointer:
        """
        Allocate space for a segment of `segment_size` bytes.

        Rules:
          - If segment_size > 80% of DATA_BLOCK_SIZE -> allocate a NEW dedicated block
            (offset = 0, entire block for this segment)
          - Otherwise -> try to fit into an existing partial block that has enough space
          - If no partial block has room -> create a new partial block

        Return a BlockPointer(block_id, offset).
        """
        threshold = None  # TODO: calculate 80% of DATA_BLOCK_SIZE

        if None:  # TODO: condition for dedicated block
            block_id = self.next_block_id
            self.next_block_id += 1
            return BlockPointer(block_id, 0)

        # Try to fit in an existing partial block
        for pb in self.partial_blocks:
            remaining = None  # TODO: how much space is left in this partial block?
            if None:  # TODO: does it fit?
                pointer = BlockPointer(pb["block_id"], pb["used"])
                pb["used"] += segment_size
                return pointer

        # No existing partial block has room -> create new one
        block_id = self.next_block_id
        self.next_block_id += 1
        # TODO: create a new partial block entry and add to self.partial_blocks
        # TODO: return the pointer (offset = 0 for the first segment in this block)

        return None  # TODO


def check_block_allocation():
    score = 0
    mgr = PartialBlockManager()

    # Large segment (220 KB > 80% of 256 KB) -> own block
    p1 = mgr.allocate(220_000)
    ok = p1.offset == 0 and p1.block_id == 0
    print(f"  220KB -> dedicated block 0: {'PASS' if ok else f'FAIL ({p1})'}")
    score += ok

    # Small segment (50 KB ≤ 80%) -> partial block
    p2 = mgr.allocate(50_000)
    ok = p2.offset == 0  # first in a new partial block
    print(f"  50KB -> new partial block offset=0: {'PASS' if ok else f'FAIL ({p2})'}")
    score += ok

    # Another small segment (60 KB) -> should fit in same partial block
    p3 = mgr.allocate(60_000)
    ok = p3.block_id == p2.block_id and p3.offset == 50_000
    print(f"  60KB -> same partial block offset=50000: {'PASS' if ok else f'FAIL ({p3})'}")
    score += ok

    # Another small segment (200 KB) -> doesn't fit in existing partial (110K used), new block
    p4 = mgr.allocate(200_000)
    ok = p4.offset == 0 and p4.block_id != p2.block_id
    print(f"  200KB -> new partial block: {'PASS' if ok else f'FAIL ({p4})'}")
    score += ok

    # Exactly at threshold
    threshold = int(DATA_BLOCK_SIZE * BLOCK_THRESHOLD)
    p5 = mgr.allocate(threshold)
    ok = p5.offset == 0  # at threshold -> partial (not >)
    print(f"  exactly 80% -> partial block: {'PASS' if ok else f'FAIL ({p5})'}")
    score += ok

    # Just above threshold
    p6 = mgr.allocate(threshold + 1)
    ok = p6.offset == 0
    print(f"  80%+1 -> dedicated block: {'PASS' if ok else f'FAIL ({p6})'}")
    score += ok

    return score, 6

print("="*60)
print("Exercise 3: Block Allocation Logic")
print("="*60)
s, t = check_block_allocation()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 4: Constant Segment Detection
# =============================================================

def detect_constant(values: list) -> tuple[bool, any]:
    """
    Check if a list of values represents a constant segment.

    A segment is constant if ALL values are identical (including all-NULL).

    Return (is_constant, constant_value).
      - If constant: (True, the_value)    — the_value is None for all-NULL
      - If not constant: (False, None)
    """
    if not values:
        return (True, None)

    # TODO: implement constant detection

    return None  # TODO


def detect_validity_constant(values: list) -> tuple[bool, str]:
    """
    Check if the validity (NULL status) of a column is constant.

    Return (is_constant, validity_type):
      - All values are None -> (True, "ALL_NULL")
      - No values are None  -> (True, "ALL_VALID")
      - Mixed               -> (False, "MIXED")
    """
    if not values:
        return (True, "ALL_VALID")

    # TODO: implement validity constant detection

    return None  # TODO


def check_constant_detection():
    score = 0

    ok = detect_constant([42, 42, 42, 42]) == (True, 42)
    print(f"  all 42s -> constant: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_constant([None, None, None]) == (True, None)
    print(f"  all NULLs -> constant: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_constant([1, 2, 3])[0] == False
    print(f"  [1,2,3] -> not constant: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_constant(["hello", "hello"]) == (True, "hello")
    print(f"  same strings -> constant: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_constant([1, None, 1])[0] == False
    print(f"  [1, None, 1] -> not constant: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_validity_constant([1, 2, 3]) == (True, "ALL_VALID")
    print(f"  no NULLs -> ALL_VALID: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_validity_constant([None, None]) == (True, "ALL_NULL")
    print(f"  all NULLs -> ALL_NULL: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = detect_validity_constant([1, None, 3]) == (False, "MIXED")
    print(f"  mixed NULLs -> MIXED: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 8

print("="*60)
print("Exercise 4: Constant Segment Detection")
print("="*60)
s, t = check_constant_detection()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 5: Checkpoint State Hierarchy
# =============================================================

class Statistics:
    def __init__(self):
        self.min_val = None
        self.max_val = None
        self.null_count = 0

    def merge(self, other: "Statistics"):
        """Merge another Statistics into this one."""
        if other.min_val is not None:
            if self.min_val is None or other.min_val < self.min_val:
                self.min_val = other.min_val
        if other.max_val is not None:
            if self.max_val is None or other.max_val > self.max_val:
                self.max_val = other.max_val
        self.null_count += other.null_count


class DataPointer:
    """Represents one column segment's metadata after checkpoint."""
    def __init__(self, row_start: int, tuple_count: int, block_pointer: BlockPointer,
                 compression_type: str, statistics: Statistics):
        self.row_start = row_start
        self.tuple_count = tuple_count
        self.block_pointer = block_pointer
        self.compression_type = compression_type
        self.statistics = statistics


class ColumnCheckpointState:
    """
    Checkpoint state for one column within one row group.
    Contains a list of DataPointers (one per column segment).
    """
    def __init__(self, column_name: str):
        self.column_name = column_name
        self.data_pointers: list[DataPointer] = []
        self.global_stats = Statistics()

    def add_segment(self, dp: DataPointer):
        """Add a DataPointer and merge its stats into global_stats."""
        self.data_pointers.append(dp)
        # TODO: merge dp.statistics into self.global_stats
        pass  # TODO


class RowGroupWriteData:
    """
    Checkpoint state for one row group.
    Contains a ColumnCheckpointState per column.
    """
    def __init__(self, start_row: int, row_count: int):
        self.start_row = start_row
        self.row_count = row_count
        self.column_states: list[ColumnCheckpointState] = []

    def add_column_state(self, state: ColumnCheckpointState):
        self.column_states.append(state)


class CollectionCheckpointState:
    """
    Checkpoint state for the entire table (row group collection).
    Contains a RowGroupWriteData per row group.
    """
    def __init__(self):
        self.row_groups: list[RowGroupWriteData] = []

    def add_row_group(self, rg: RowGroupWriteData):
        self.row_groups.append(rg)

    def get_table_stats(self, column_index: int) -> Statistics:
        """
        Merge statistics for a given column across ALL row groups.

        This is what happens during FinalizeTable — global stats are
        computed by merging each RowGroup's column stats.
        """
        table_stats = Statistics()
        # TODO: iterate over all row groups, get the column at column_index,
        #       and merge its global_stats into table_stats
        return table_stats


def check_checkpoint_hierarchy():
    score = 0

    # Build a mini checkpoint: 2 row groups, 1 column ("value"), 2 segments each
    collection = CollectionCheckpointState()

    # Row Group 0
    rg0 = RowGroupWriteData(0, 100)
    col0 = ColumnCheckpointState("value")
    s1 = Statistics(); s1.min_val = 10; s1.max_val = 50; s1.null_count = 0
    col0.add_segment(DataPointer(0, 50, BlockPointer(0, 0), "BitPacking", s1))
    s2 = Statistics(); s2.min_val = 5; s2.max_val = 80; s2.null_count = 2
    col0.add_segment(DataPointer(50, 50, BlockPointer(0, 1024), "BitPacking", s2))
    rg0.add_column_state(col0)
    collection.add_row_group(rg0)

    # Row Group 1
    rg1 = RowGroupWriteData(100, 60)
    col1 = ColumnCheckpointState("value")
    s3 = Statistics(); s3.min_val = 1; s3.max_val = 30; s3.null_count = 1
    col1.add_segment(DataPointer(100, 60, BlockPointer(1, 0), "Constant", s3))
    rg1.add_column_state(col1)
    collection.add_row_group(rg1)

    # Check structure
    ok = len(collection.row_groups) == 2
    print(f"  2 row groups in collection: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = len(collection.row_groups[0].column_states[0].data_pointers) == 2
    print(f"  RG0 has 2 data pointers: {'PASS' if ok else 'FAIL'}")
    score += ok

    # Check stats merging within column
    ok = col0.global_stats.min_val == 5 and col0.global_stats.max_val == 80
    print(f"  RG0 column stats merged (min=5,max=80): {'PASS' if ok else f'FAIL (min={col0.global_stats.min_val}, max={col0.global_stats.max_val})'}")
    score += ok

    ok = col0.global_stats.null_count == 2
    print(f"  RG0 null_count=2: {'PASS' if ok else f'FAIL ({col0.global_stats.null_count})'}")
    score += ok

    # Check table-level stats (FinalizeTable)
    table_stats = collection.get_table_stats(0)
    ok = table_stats.min_val == 1
    print(f"  table min=1 (from RG1): {'PASS' if ok else f'FAIL ({table_stats.min_val})'}")
    score += ok

    ok = table_stats.max_val == 80
    print(f"  table max=80 (from RG0): {'PASS' if ok else f'FAIL ({table_stats.max_val})'}")
    score += ok

    ok = table_stats.null_count == 3
    print(f"  table null_count=3 (2+1): {'PASS' if ok else f'FAIL ({table_stats.null_count})'}")
    score += ok

    return score, 7

print("="*60)
print("Exercise 5: Checkpoint State Hierarchy")
print("="*60)
s, t = check_checkpoint_hierarchy()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 6: Real DuckDB Inspection
# =============================================================

def inspect_storage(con: duckdb.DuckDBPyConnection) -> dict:
    """
    Use DuckDB's built-in pragma to inspect a table's storage.

    Create a table with 200,000 rows and inspect its structure.
    Return a dict with:
      - "num_row_groups"     : number of distinct row groups
      - "num_segments"       : total number of column segments (all columns)
      - "compression_types"  : set of compression types used
      - "has_constant"       : True if any segment uses Constant compression
    """
    con.execute("CREATE OR REPLACE TABLE test_inspect AS SELECT i AS id, i % 100 AS category, 'fixed' AS label FROM range(200000) t(i)")
    con.execute("CHECKPOINT")

    # TODO: query pragma_storage_info('test_inspect') to extract:
    #   - row_group_id, column_id, segment_type, compression, etc.
    #
    # Hints:
    #   SELECT * FROM pragma_storage_info('test_inspect')
    #   columns include: row_group_id, column_name, segment_type, compression, ...

    num_row_groups    = None  # TODO
    num_segments      = None  # TODO
    compression_types = None  # TODO: a set of strings
    has_constant      = None  # TODO: bool

    return {
        "num_row_groups": num_row_groups,
        "num_segments": num_segments,
        "compression_types": compression_types,
        "has_constant": has_constant,
    }


def check_real_inspection():
    score = 0
    con = duckdb.connect(":memory:")

    try:
        info = inspect_storage(con)

        # 200K rows -> 2 row groups (122880 + 77120)
        ok = info["num_row_groups"] == 2
        rg_count = info["num_row_groups"]
        print(f"  200K rows -> 2 row groups: {'PASS' if ok else 'FAIL (got ' + str(rg_count) + ')'}")
        score += ok

        ok = info["num_segments"] is not None and info["num_segments"] > 0
        print(f"  found segments: {'PASS' if ok else 'FAIL'}")
        score += ok

        ok = isinstance(info["compression_types"], set) and len(info["compression_types"]) > 0
        print(f"  compression types detected: {'PASS' if ok else 'FAIL'}")
        score += ok

        # 'label' column is all 'fixed' -> should be Constant
        ok = info["has_constant"] == True
        print(f"  constant segment found (label='fixed'): {'PASS' if ok else 'FAIL'}")
        score += ok

    except Exception as e:
        print(f"  ERROR: {e}")
        s, t = 0, 4
    finally:
        con.close()

    return score, 4

print("="*60)
print("Exercise 6: Real DuckDB Inspection")
print("="*60)
s, t = check_real_inspection()
print(f"\n  Score: {s}/{t}\n")


print("="*60)
print("Done! Review any FAIL items and try again.")
print("="*60)
