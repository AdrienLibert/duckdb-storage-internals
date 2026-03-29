"""
=============================================================================
DuckDB Internals - Demo 2: Segment Tree Simulation
=============================================================================

From the article:
  "The SegmentTree itself is not a tree but an ordered array, enabling
   fast binary searches on Row ID to locate the correct segment node."

  Both RowGroupSegmentTree and ColumnSegmentTree use this structure.
  Each node has: start (starting Row ID) and count (number of rows).

  Key difference:
  - RowGroupSegmentTree supports LAZY LOADING (loads metadata on demand)
  - ColumnSegmentTree does NOT (all metadata loaded at init)

This script implements the SegmentTree in Python so you can see
the binary search in action and understand lazy loading.
=============================================================================
"""

from dataclasses import dataclass, field
from typing import Optional, List, Callable
import random
import time


# ─────────────────────────────────────────────────────────────
# The SegmentBase - base class for both RowGroup and ColumnSegment
# ─────────────────────────────────────────────────────────────
@dataclass
class SegmentBase:
    """Corresponds to DuckDB's SegmentBase<T> template class."""
    start: int      # Starting Row ID
    count: int      # Number of rows in this segment
    name: str = ""  # For display purposes

    def __repr__(self):
        return f"{self.name}(start={self.start}, count={self.count}, end={self.start + self.count - 1})"


# ─────────────────────────────────────────────────────────────
# The SegmentTree - ordered array with binary search
# ─────────────────────────────────────────────────────────────
class SegmentTree:
    """
    Python implementation of DuckDB's SegmentTree.

    Template params in C++:
      template <class T, bool SUPPORTS_LAZY_LOADING = false>

    The 'supports_lazy_loading' flag controls whether the tree
    can load segments on demand (used by RowGroupSegmentTree).
    """

    def __init__(self, supports_lazy_loading: bool = False,
                 load_segment_fn: Optional[Callable] = None):
        self.nodes: List[SegmentBase] = []
        self.supports_lazy_loading = supports_lazy_loading
        self.load_segment_fn = load_segment_fn
        self.finished_loading = False
        self._search_steps = 0  # Track binary search steps for demo

    def append_segment(self, segment: SegmentBase):
        """Add a segment to the tree (maintains order)."""
        self.nodes.append(segment)

    def _load_next_segment(self) -> bool:
        """
        From the article:
          bool LoadNextSegment(SegmentLock &l) {
              if (!SUPPORTS_LAZY_LOADING) return false;
              if (finished_loading) return false;
              auto result = LoadSegment();
              ...
          }
        """
        if not self.supports_lazy_loading:
            return False
        if self.finished_loading:
            return False
        if self.load_segment_fn:
            segment = self.load_segment_fn()
            if segment:
                self.append_segment(segment)
                return True
        self.finished_loading = True
        return False

    def try_get_segment_index(self, row_number: int, verbose: bool = False) -> Optional[int]:
        """
        Direct translation of DuckDB's TryGetSegmentIndex.

        Binary search to find which segment contains `row_number`.
        With lazy loading, loads segments until row_number is covered.
        """
        self._search_steps = 0

        # Lazy loading: load segments until we cover row_number
        if self.supports_lazy_loading:
            while (len(self.nodes) == 0 or
                   row_number >= self.nodes[-1].start + self.nodes[-1].count):
                if not self._load_next_segment():
                    break

        if len(self.nodes) == 0:
            return None

        lower = 0
        upper = len(self.nodes) - 1

        if verbose:
            print(f"\n  Binary search for row_number={row_number}")
            print(f"  Array has {len(self.nodes)} segments")

        while lower <= upper:
            self._search_steps += 1
            index = (lower + upper) // 2
            entry = self.nodes[index]

            if verbose:
                print(f"    Step {self._search_steps}: checking index={index} -> "
                      f"{entry}, lower={lower}, upper={upper}")

            if row_number < entry.start:
                upper = index - 1
                if verbose:
                    print(f"      row {row_number} < start {entry.start} -> go LEFT")
            elif row_number >= entry.start + entry.count:
                lower = index + 1
                if verbose:
                    print(f"      row {row_number} >= end {entry.start + entry.count} -> go RIGHT")
            else:
                if verbose:
                    print(f"      FOUND! row {row_number} is in {entry}")
                return index

        return None

    def get_segment(self, row_number: int, verbose: bool = False) -> Optional[SegmentBase]:
        """Get the segment containing row_number."""
        idx = self.try_get_segment_index(row_number, verbose)
        if idx is not None:
            return self.nodes[idx]
        return None


# ═════════════════════════════════════════════════════════════
# DEMO 1: ColumnSegmentTree (no lazy loading)
# ═════════════════════════════════════════════════════════════
print("=" * 70)
print("DEMO 1: ColumnSegmentTree (SUPPORTS_LAZY_LOADING = false)")
print("=" * 70)
print("""
All column segment metadata is loaded at initialization.
This mirrors: class ColumnSegmentTree : public SegmentTree<ColumnSegment> {}
""")

col_tree = SegmentTree(supports_lazy_loading=False)

# Simulate a column with segments (like a DOUBLE column in our sensors table)
# Each segment covers ~40K rows (fitting in a 256KB block at 8 bytes/value)
segments_config = [
    (0,       40000),
    (40000,   40000),
    (80000,   42880),  # Row group 1: 122,880 rows total
    (122880,  40000),
    (162880,  40000),
    (202880,  42880),  # Row group 2: 122,880 rows total
    (245760,  40000),
    (285760,  14240),  # Row group 3: partial
]

for i, (start, count) in enumerate(segments_config):
    col_tree.append_segment(SegmentBase(start=start, count=count, name=f"Seg{i}"))

print("Loaded segments:")
for seg in col_tree.nodes:
    print(f"  {seg}")

# Search for various row IDs
test_rows = [0, 50000, 122880, 200000, 299999]
for row_id in test_rows:
    seg = col_tree.get_segment(row_id, verbose=True)
    if seg:
        print(f"  => Row {row_id:>6,d} found in {seg} ({col_tree._search_steps} steps)\n")
    else:
        print(f"  => Row {row_id:>6,d} NOT FOUND\n")


# ═════════════════════════════════════════════════════════════
# DEMO 2: RowGroupSegmentTree (with lazy loading)
# ═════════════════════════════════════════════════════════════
print("\n" + "=" * 70)
print("DEMO 2: RowGroupSegmentTree (SUPPORTS_LAZY_LOADING = true)")
print("=" * 70)
print("""
Row group metadata is loaded lazily - only when needed.
This mirrors: class RowGroupSegmentTree : public SegmentTree<RowGroup, true>

When searching for a row, if the row isn't covered yet,
LoadNextSegment() is called to load more row group metadata.
""")

# Simulate a "disk" with row group metadata not yet loaded
ROW_GROUP_SIZE = 122880
disk_row_groups = [
    SegmentBase(start=0,           count=ROW_GROUP_SIZE, name="RowGroup0"),
    SegmentBase(start=122880,      count=ROW_GROUP_SIZE, name="RowGroup1"),
    SegmentBase(start=245760,      count=54240,          name="RowGroup2"),
]
disk_index = 0

def load_segment_from_disk():
    """Simulates RowGroupSegmentTree::LoadSegment() reading from disk."""
    global disk_index
    if disk_index < len(disk_row_groups):
        seg = disk_row_groups[disk_index]
        disk_index += 1
        print(f"    [LAZY LOAD] Loaded {seg} from disk metadata")
        return seg
    return None

rg_tree = SegmentTree(supports_lazy_loading=True, load_segment_fn=load_segment_from_disk)

print("Initially: tree is EMPTY (no segments loaded yet)")
print(f"  Nodes in tree: {len(rg_tree.nodes)}")

# Search for row 0 - triggers loading of RowGroup0
print("\n--- Searching for row 0 ---")
seg = rg_tree.get_segment(0, verbose=True)
print(f"  Result: {seg}")
print(f"  Nodes now in tree: {len(rg_tree.nodes)}")

# Search for row 150000 - triggers loading of RowGroup1
print("\n--- Searching for row 150000 ---")
seg = rg_tree.get_segment(150000, verbose=True)
print(f"  Result: {seg}")
print(f"  Nodes now in tree: {len(rg_tree.nodes)}")

# Search for row 250000 - triggers loading of RowGroup2
print("\n--- Searching for row 250000 ---")
seg = rg_tree.get_segment(250000, verbose=True)
print(f"  Result: {seg}")
print(f"  Nodes now in tree: {len(rg_tree.nodes)}")


# ═════════════════════════════════════════════════════════════
# DEMO 3: Performance comparison - binary search vs linear
# ═════════════════════════════════════════════════════════════
print("\n" + "=" * 70)
print("DEMO 3: Binary Search Performance")
print("=" * 70)
print("""
Why a segment tree (sorted array + binary search)?
With 1 billion rows and 122,880 rows per row group = ~8,138 row groups.
Binary search: log2(8138) ≈ 13 steps to find any row.
Linear scan: up to 8,138 steps.
""")

# Create a large tree
large_tree = SegmentTree()
num_row_groups = 8138
for i in range(num_row_groups):
    large_tree.append_segment(SegmentBase(
        start=i * ROW_GROUP_SIZE,
        count=ROW_GROUP_SIZE,
        name=f"RG{i}"
    ))

# Search for random rows
random.seed(42)
test_rows = [random.randint(0, num_row_groups * ROW_GROUP_SIZE - 1) for _ in range(1000)]

total_steps = 0
max_steps = 0
for row in test_rows:
    large_tree.get_segment(row)
    total_steps += large_tree._search_steps
    max_steps = max(max_steps, large_tree._search_steps)

print(f"  Row groups:         {num_row_groups:,}")
print(f"  Total rows:         {num_row_groups * ROW_GROUP_SIZE:,}")
print(f"  Random searches:    1,000")
print(f"  Avg steps/search:   {total_steps / 1000:.1f}")
print(f"  Max steps:          {max_steps}")
print(f"  log2({num_row_groups}):          {num_row_groups.bit_length()}")

print("\n  The binary search guarantees O(log n) lookups by Row ID!")
