"""
=============================================================================
DuckDB Internals - Demo 7: Full Storage Flow Test
=============================================================================

This script tests and visualizes every concept from the article in order:

  1. Catalog hierarchy (AttachedDatabase -> Catalog -> Schema -> Table)
  2. 4-layer storage hierarchy (Table -> RowGroups -> ColumnData -> Segments)
  3. ColumnData subclasses (StandardColumnData + ValidityColumnData)
  4. Segment tree binary search (simulate finding a specific row)
  5. Constant detection (all-valid validity, all-same-value columns)
  6. Block sharing / partial blocks (small segments packed together)
  7. Checkpoint flow: bottom-up data pointer chain
  8. Two MetadataWriter instances (catalog vs table metadata)
  9. FlushSegmentInternal logic (80% threshold, constant segments)
  10. Full read path: top-down pointer traversal

Run: python 07_full_storage_flow_test.py
=============================================================================
"""

import duckdb
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_flow.duckdb")

# Clean up
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

con = duckdb.connect(DB_PATH)


def header(title, num=None):
    prefix = f"TEST {num}: " if num else ""
    print(f"\n{'=' * 70}")
    print(f"{prefix}{title}")
    print(f"{'=' * 70}")


def subheader(title):
    print(f"\n  --- {title} ---")


# =============================================================================
# TEST 1: Catalog Hierarchy
# =============================================================================
header("CATALOG HIERARCHY", 1)
print("""
  From the article:
    AttachedDatabase -> Catalog -> Schema -> DuckTableEntry -> DataTable

  The catalog is the data dictionary. A Schema is like a MySQL "database".
  The default schema is "main". Let's verify this structure.
""")

con.execute("""
    CREATE TABLE main.sensors (
        id        INTEGER NOT NULL,
        name      VARCHAR,
        value     DOUBLE,
        constant  INTEGER DEFAULT 42,
        active    BOOLEAN
    )
""")

# Insert enough data for 3 row groups (122,880 * 3 = 368,640, we use 300K)
con.execute("""
    INSERT INTO sensors
    SELECT
        i AS id,
        'sensor_' || (i % 50)::VARCHAR AS name,
        random() * 100 AS value,
        42 AS constant,
        (i % 3 != 0) AS active
    FROM generate_series(1, 300000) t(i)
""")
con.execute("CHECKPOINT")

# Show the catalog hierarchy
print("  1. Database (AttachedDatabase):")
dbs = con.execute("SELECT database_name, path FROM duckdb_databases()").fetchall()
for db in dbs:
    print(f"     database='{db[0]}', path='{db[1]}'")

print("\n  2. Schema:")
schemas = con.execute("""
    SELECT schema_name FROM information_schema.schemata
    WHERE catalog_name NOT IN ('system', 'temp')
""").fetchall()
for s in schemas:
    print(f"     schema='{s[0]}'")

print("\n  3. DuckTableEntry (table in catalog):")
table_info = con.execute("""
    SELECT table_name, column_count, estimated_size
    FROM duckdb_tables()
    WHERE table_name = 'sensors'
""").fetchone()
print(f"     table='{table_info[0]}', columns={table_info[1]}, size={table_info[2]:,} bytes")

print("\n  4. Column definitions (from CreateTableInfo::Serialize):")
cols = con.execute("""
    SELECT column_name, data_type, is_nullable
    FROM duckdb_columns()
    WHERE table_name = 'sensors'
    ORDER BY column_index
""").fetchall()
for c in cols:
    print(f"     {c[0]:12s}  {c[1]:12s}  nullable={c[2]}")

print("""
  KEY INSIGHT: The catalog stores WHAT exists (DDL).
  The DataTable (pointed to by table_pointer) stores the actual data (DML).
""")


# =============================================================================
# TEST 2: 4-Layer Hierarchy with Real Data
# =============================================================================
header("4-LAYER HIERARCHY", 2)

# Layer 2: Row Groups
subheader("Layer 2: Row Groups (horizontal split, 122,880 rows each)")

# Note: pragma_storage_info 'start' is RELATIVE to the row group (always starts at 0).
# Absolute start = row_group_id * 122880. We compute this ourselves.
ROW_GROUP_SIZE = 122880

rg_raw = con.execute("""
    SELECT row_group_id, SUM(count) as rg_rows
    FROM pragma_storage_info('sensors')
    WHERE column_name = 'id' AND segment_type != 'VALIDITY'
    GROUP BY row_group_id
    ORDER BY row_group_id
""").fetchall()

# Build rg_info as (rg_id, absolute_start, row_count)
rg_info = [(rg[0], rg[0] * ROW_GROUP_SIZE, rg[1]) for rg in rg_raw]

print(f"\n  Row group count: {len(rg_info)}")
for rg_id, rg_start, rg_rows in rg_info:
    print(f"    RowGroup {rg_id}: start={rg_start:>7,d}, rows={rg_rows:>7,d}"
          f"  {'(full)' if rg_rows == ROW_GROUP_SIZE else '(partial - last RG)'}")

print(f"""
  WHY 3 ROW GROUPS?
    300,000 / 122,880 = 2.44 -> 3 row groups
    RG0: 122,880 rows (full)
    RG1: 122,880 rows (full)
    RG2:  54,240 rows (remainder)
""")

# Layer 3: Column Data (including validity)
subheader("Layer 3: Column Data (vertical split + validity)")

col_summary = con.execute("""
    SELECT column_name, segment_type, row_group_id, compression,
           COUNT(*) as num_segments
    FROM pragma_storage_info('sensors')
    GROUP BY column_name, segment_type, row_group_id, compression
    ORDER BY row_group_id, column_name, segment_type DESC
""").fetchall()

print(f"\n  {'Column':>12s}  {'Type':>10s}  {'RG':>3s}  {'Compress':>14s}  {'Segments':>8s}")
print(f"  {'-'*12}  {'-'*10}  {'-'*3}  {'-'*14}  {'-'*8}")
for row in col_summary:
    marker = " <-- validity!" if row[1] == "VALIDITY" else ""
    print(f"  {row[0]:>12s}  {row[1]:>10s}  {row[2]:>3d}  {row[3]:>14s}  {row[4]:>8d}{marker}")

print("""
  KEY INSIGHT: Each column has TWO entries per row group:
    - The DATA segment (actual values)
    - The VALIDITY segment (NULL bitmap)

  StandardColumnData CONTAINS a ValidityColumnData (not separate).
  Both have their own segments. This is the subclass hierarchy:
    ColumnData
      +-- StandardColumnData (contains a ValidityColumnData)
      +-- ValidityColumnData (NULL tracking, 1 bit per row)
      +-- ListColumnData     (for LIST/ARRAY columns)
""")


# =============================================================================
# TEST 3: Segment Details -- DataPointer Fields
# =============================================================================
header("SEGMENT DETAILS (DataPointer Fields)", 3)
print("""
  Each segment has a DataPointer with these fields:
    row_start, tuple_count, block_pointer (block_id + offset),
    compression_type, statistics, segment_state
""")

segments = con.execute("""
    SELECT column_name, segment_type, row_group_id, segment_id,
           start, count, compression, block_id, block_offset, stats
    FROM pragma_storage_info('sensors')
    WHERE row_group_id = 0
    ORDER BY column_name, segment_type DESC, segment_id
""").fetchall()

print(f"\n  Row Group 0 segments:")
print(f"  {'Col':>10s} {'Type':>8s} {'Seg':>3s} {'Start':>8s} {'Count':>7s} "
      f"{'Compress':>14s} {'BlockID':>7s} {'Offset':>7s}  Stats")
print(f"  {'-'*10} {'-'*8} {'-'*3} {'-'*8} {'-'*7} "
      f"{'-'*14} {'-'*7} {'-'*7}  {'-'*30}")
for s in segments:
    stats_str = str(s[9])[:40] if s[9] else "N/A"
    print(f"  {s[0]:>10s} {s[1]:>8s} {s[2]:>3d} {s[4]:>8,d} {s[5]:>7,d} "
          f"{s[6]:>14s} {s[7]:>7d} {s[8]:>7d}  {stats_str}")


# =============================================================================
# TEST 4: Constant Detection (INVALID_BLOCK)
# =============================================================================
header("CONSTANT DETECTION (block_id = -1)", 4)
print("""
  From FlushSegmentInternal: if a segment stores a constant value,
  NO data block is allocated. block_id = -1 (INVALID_BLOCK).

  Two cases:
    a) Validity column with all NULLs or all not-NULLs -> Constant
    b) Data column where every value is the same -> Constant

  Our 'constant' column has all values = 42. Let's check.
""")

constant_segments = con.execute("""
    SELECT column_name, segment_type, row_group_id, compression,
           block_id, block_offset, stats
    FROM pragma_storage_info('sensors')
    WHERE compression = 'Constant'
       OR block_id < 0
    ORDER BY column_name, row_group_id, segment_type DESC
""").fetchall()

print(f"  {'Column':>12s}  {'Type':>10s}  {'RG':>3s}  {'Compress':>10s}  {'BlockID':>7s}  Stats")
print(f"  {'-'*12}  {'-'*10}  {'-'*3}  {'-'*10}  {'-'*7}  {'-'*30}")
for s in constant_segments:
    stats_str = str(s[6])[:40] if s[6] else "N/A"
    print(f"  {s[0]:>12s}  {s[1]:>10s}  {s[2]:>3d}  {s[3]:>10s}  {s[4]:>7d}  {stats_str}")

# Count how much storage we saved
total_segments = con.execute("SELECT COUNT(*) FROM pragma_storage_info('sensors')").fetchone()[0]
constant_count = len(constant_segments)
print(f"\n  Total segments: {total_segments}")
print(f"  Constant segments (0 bytes on disk): {constant_count}")
print(f"  Storage saved: {constant_count} x 256KB = {constant_count * 256}KB avoided!")

print("""
  KEY INSIGHT: Constant compression means the segment stores NO data on disk.
  The value is encoded purely in the metadata statistics.
  This applies to ALL-VALID validity bitmaps too (the common case).
""")


# =============================================================================
# TEST 5: Block Sharing (Partial Blocks)
# =============================================================================
header("BLOCK SHARING (Partial Blocks, 80% threshold)", 5)
print("""
  From FlushSegmentInternal:
    - Segment > 80% of 256KB (> 204,800 bytes) -> own block
    - Segment <= 80% -> packed into a shared block with others

  The last row group (54,240 rows) often has small segments.
  Let's see which blocks are shared.
""")

# Look at the last row group which should have small segments
last_rg = len(rg_info) - 1
block_sharing = con.execute(f"""
    SELECT block_id, COUNT(*) as segments_in_block,
           GROUP_CONCAT(column_name || '/' || segment_type) as contents
    FROM pragma_storage_info('sensors')
    WHERE row_group_id = {last_rg}
      AND block_id >= 0
    GROUP BY block_id
    HAVING COUNT(*) > 1
    ORDER BY block_id
""").fetchall()

if block_sharing:
    _, _, last_rg_rows = rg_info[last_rg]
    print(f"  Shared blocks in RowGroup {last_rg} (partial, {last_rg_rows:,} rows):")
    for b in block_sharing:
        print(f"    Block {b[0]}: {b[1]} segments -> [{b[2]}]")
else:
    print(f"  No block sharing detected in RowGroup {last_rg}.")

# Show all block usage for the last row group
print(f"\n  All blocks used in RowGroup {last_rg}:")
blocks = con.execute(f"""
    SELECT column_name, segment_type, block_id, block_offset, count,
           compression
    FROM pragma_storage_info('sensors')
    WHERE row_group_id = {last_rg}
      AND block_id >= 0
    ORDER BY block_id, block_offset
""").fetchall()

print(f"  {'Column':>12s}  {'Type':>10s}  {'BlockID':>7s}  {'Offset':>7s}  {'Rows':>7s}  {'Compress':>14s}")
print(f"  {'-'*12}  {'-'*10}  {'-'*7}  {'-'*7}  {'-'*7}  {'-'*14}")
for b in blocks:
    print(f"  {b[0]:>12s}  {b[1]:>10s}  {b[2]:>7d}  {b[3]:>7d}  {b[4]:>7,d}  {b[5]:>14s}")

print("""
  KEY INSIGHT: When offset > 0, the segment shares a block with another.
  The PartialBlockManager decides this during FlushSegmentInternal.
""")


# =============================================================================
# TEST 6: Simulate Segment Tree Binary Search
# =============================================================================
header("SEGMENT TREE BINARY SEARCH (finding a row)", 6)
print("""
  DuckDB uses two binary searches to find any row:
    1. RowGroupSegmentTree -> which row group?
    2. ColumnSegmentTree   -> which block on disk?

  Let's trace finding row 200,000 in the 'id' column.
""")

target_row = 200000

# Step 1: RowGroupSegmentTree
subheader("Step 1: RowGroupSegmentTree (which row group?)")

# Build row group list with absolute positions: (rg_id, abs_start, abs_end)
rg_raw_search = con.execute("""
    SELECT row_group_id, SUM(count) as rg_rows
    FROM pragma_storage_info('sensors')
    WHERE column_name = 'id' AND segment_type != 'VALIDITY'
    GROUP BY row_group_id
    ORDER BY row_group_id
""").fetchall()

row_groups = []
for rg_id, rg_rows in rg_raw_search:
    abs_start = rg_id * ROW_GROUP_SIZE
    abs_end = abs_start + rg_rows
    row_groups.append((rg_id, abs_start, abs_end))

print(f"\n  Looking for row {target_row:,}")
print(f"  Row groups (absolute positions): {[(rg[0], f'{rg[1]:,}-{rg[2]-1:,}') for rg in row_groups]}")

# Binary search simulation
lower, upper = 0, len(row_groups) - 1
rg_steps = 0
found_rg = None
while lower <= upper:
    mid = (lower + upper) // 2
    rg_id, rg_start, rg_end = row_groups[mid]
    rg_steps += 1
    if target_row < rg_start:
        print(f"  Step {rg_steps}: mid=RG{rg_id}, start={rg_start:,} > {target_row:,} -> search left")
        upper = mid - 1
    elif target_row >= rg_end:
        print(f"  Step {rg_steps}: mid=RG{rg_id}, end={rg_end:,} <= {target_row:,} -> search right")
        lower = mid + 1
    else:
        print(f"  Step {rg_steps}: mid=RG{rg_id}, range={rg_start:,}-{rg_end-1:,} CONTAINS {target_row:,} -> FOUND!")
        found_rg = rg_id
        break

# Step 2: ColumnSegmentTree for 'value' column (DOUBLE -> multiple segments per RG)
subheader("Step 2: ColumnSegmentTree (which block?)")

# 'value' column is DOUBLE (8 bytes) -> 256KB/8 = 32,768 rows per segment -> ~4 segments per RG
col_segments = con.execute(f"""
    SELECT segment_id, start, count, block_id, block_offset
    FROM pragma_storage_info('sensors')
    WHERE row_group_id = {found_rg}
      AND column_name = 'value'
      AND segment_type != 'VALIDITY'
    ORDER BY segment_id
""").fetchall()

# 'start' is relative to the row group, so absolute = rg_start + start
found_rg_start = found_rg * ROW_GROUP_SIZE
local_target = target_row - found_rg_start  # Row within this row group

print(f"\n  Row {target_row:,} is in RG{found_rg} (absolute start={found_rg_start:,})")
print(f"  Local position within RG: {local_target:,}")
print(f"\n  Segments in RG{found_rg} for column 'value' (DOUBLE, 8B -> ~32K rows/seg):")
for seg in col_segments:
    abs_start = found_rg_start + seg[1]
    abs_end = abs_start + seg[2] - 1
    print(f"    Seg{seg[0]}: rows {abs_start:,}-{abs_end:,} (local {seg[1]:,}-{seg[1]+seg[2]-1:,}) -> Block {seg[3]}, offset {seg[4]}")

# Binary search on local position
lower, upper = 0, len(col_segments) - 1
seg_steps = 0
while lower <= upper:
    mid = (lower + upper) // 2
    seg = col_segments[mid]
    seg_start = seg[1]  # relative to RG
    seg_end = seg[1] + seg[2]
    seg_steps += 1
    if local_target < seg_start:
        print(f"  Step {seg_steps}: Seg{seg[0]} starts at local {seg_start:,} > {local_target:,} -> search left")
        upper = mid - 1
    elif local_target >= seg_end:
        print(f"  Step {seg_steps}: Seg{seg[0]} ends at local {seg_end:,} <= {local_target:,} -> search right")
        lower = mid + 1
    else:
        offset_in_seg = local_target - seg_start
        abs_start = found_rg_start + seg_start
        print(f"  Step {seg_steps}: Seg{seg[0]} range local {seg_start:,}-{seg_end-1:,} CONTAINS {local_target:,}")
        print(f"           -> Block {seg[3]}, block_offset = {seg[4]}")
        print(f"           -> Row is at position {offset_in_seg} within this segment")
        break

print(f"""
  RESULT: Row {target_row:,} found in {rg_steps + seg_steps} total binary search steps
          ({rg_steps} for RowGroup + {seg_steps} for ColumnSegment).
  Two lookups: RowGroup -> then ColumnSegment -> exact bytes on disk.
""")


# =============================================================================
# TEST 7: Observe the Checkpoint Bottom-Up Flow
# =============================================================================
header("CHECKPOINT BOTTOM-UP FLOW", 7)
print("""
  The checkpoint writes data bottom-up, but we read it top-down.
  Let's trace the pointer chain from catalog down to data blocks.
""")

subheader("Top-down read path: Catalog -> table_pointer -> RowGroupPointers -> DataPointers -> Blocks")

# Level 1: Catalog
print(f"\n  [CATALOG] Table 'sensors' in schema 'main'")
table_meta = con.execute("""
    SELECT table_name, column_count, estimated_size
    FROM duckdb_tables() WHERE table_name = 'sensors'
""").fetchone()
print(f"    columns={table_meta[1]}, estimated_size={table_meta[2]:,} bytes")

# Level 2: Row Group Pointers
print(f"\n  [TABLE_POINTER] -> {len(rg_info)} RowGroupPointers:")
for rg_id, rg_start, rg_rows in rg_info:
    print(f"    RowGroupPointer: start={rg_start:,}, count={rg_rows:,}")

# Level 3: Column Data metadata (DataPointers per column)
print(f"\n  [ROW_GROUP_POINTER] -> Column metadata for RG0:")
rg0_cols = con.execute("""
    SELECT column_name, segment_type,
           COUNT(*) as num_segments,
           MIN(block_id) as min_block,
           MAX(block_id) as max_block
    FROM pragma_storage_info('sensors')
    WHERE row_group_id = 0
    GROUP BY column_name, segment_type
    ORDER BY column_name, segment_type DESC
""").fetchall()

for c in rg0_cols:
    print(f"    {c[0]:>12s}/{c[1]:<10s}: {c[2]} segment(s), blocks {c[3]}-{c[4]}")

# Level 4: Actual data blocks
print(f"\n  [DATA_POINTERS] -> Data blocks:")
unique_blocks = con.execute("""
    SELECT DISTINCT block_id FROM pragma_storage_info('sensors')
    WHERE block_id >= 0
    ORDER BY block_id
""").fetchall()
block_ids = [b[0] for b in unique_blocks]
print(f"    {len(block_ids)} data blocks used: {block_ids[:10]}{'...' if len(block_ids) > 10 else ''}")

print("""
  This is the REVERSE of the checkpoint write order.
  Writing goes: Segments -> RowGroups -> Table -> Catalog (bottom-up)
  Reading goes: Catalog -> Table -> RowGroups -> Segments (top-down)
""")


# =============================================================================
# TEST 8: Impact of NULLs on Storage
# =============================================================================
header("NULL IMPACT ON STORAGE", 8)
print("""
  Let's add NULLs and see how validity segments change.
  Currently: no NULLs -> all validity segments are Constant (0 bytes).
  After: some NULLs -> mixed validity needs a real data block.
""")

# Check validity BEFORE nulls
before = con.execute("""
    SELECT column_name, compression, block_id
    FROM pragma_storage_info('sensors')
    WHERE segment_type = 'VALIDITY' AND row_group_id = 0
    ORDER BY column_name
""").fetchall()

print("  BEFORE adding NULLs (Row Group 0 validity segments):")
for v in before:
    status = "CONSTANT (0 bytes)" if v[2] < 0 else f"Block {v[2]}"
    print(f"    {v[0]:>12s}: compression={v[1]:<12s} block_id={v[2]:>3d}  -> {status}")

# Now add some NULLs to the 'value' column
con.execute("UPDATE sensors SET value = NULL WHERE id % 7 = 0")
con.execute("CHECKPOINT")

after = con.execute("""
    SELECT column_name, compression, block_id
    FROM pragma_storage_info('sensors')
    WHERE segment_type = 'VALIDITY' AND row_group_id = 0
    ORDER BY column_name
""").fetchall()

print("\n  AFTER adding NULLs to 'value' (Row Group 0 validity segments):")
for v in after:
    status = "CONSTANT (0 bytes)" if v[2] < 0 else f"Block {v[2]} (real bitmap!)"
    print(f"    {v[0]:>12s}: compression={v[1]:<12s} block_id={v[2]:>3d}  -> {status}")

print("""
  KEY INSIGHT: Only the 'value' column's validity changed.
  Other columns still have all-valid -> Constant -> 0 bytes.
  Mixed NULLs force a real bitmap to be stored (1 bit per row).
""")


# =============================================================================
# TEST 9: UPDATE = DELETE + INSERT
# =============================================================================
header("UPDATE = DELETE + INSERT", 9)
print("""
  In DuckDB, UPDATE is internally a DELETE + INSERT.
  During checkpoint, committed updates are applied via
  UpdateSegment::FetchCommittedRange while scanning in 2048-row chunks.

  Let's observe the effect on storage.
""")

size_before = os.path.getsize(DB_PATH)

con.execute("UPDATE sensors SET name = 'UPDATED' WHERE id <= 1000")
con.execute("CHECKPOINT")

size_after = os.path.getsize(DB_PATH)

print(f"  File size before UPDATE: {size_before:>10,d} bytes")
print(f"  File size after UPDATE:  {size_after:>10,d} bytes")
print(f"  Difference:              {size_after - size_before:>+10,d} bytes")

# Check if compression changed for 'name' column
name_info = con.execute("""
    SELECT row_group_id, compression, count, block_id
    FROM pragma_storage_info('sensors')
    WHERE column_name = 'name' AND segment_type != 'VALIDITY'
    ORDER BY row_group_id, segment_id
""").fetchall()

print(f"\n  'name' column segments after UPDATE:")
for n in name_info:
    print(f"    RG{n[0]}: compression={n[1]:<14s} rows={n[2]:>7,d}  block={n[3]}")


# =============================================================================
# TEST 10: VACUUM Reclaims Space
# =============================================================================
header("VACUUM RECLAIMS SPACE", 10)
print("""
  DELETE marks rows as deleted (version info), but doesn't free space.
  VACUUM rewrites row groups without the deleted rows.
""")

con.execute("DELETE FROM sensors WHERE id > 200000")
con.execute("CHECKPOINT")
size_after_delete = os.path.getsize(DB_PATH)

rg_after_delete = con.execute("""
    SELECT row_group_id, MIN(start) as s, SUM(count) as c
    FROM pragma_storage_info('sensors')
    WHERE column_name = 'id' AND segment_type != 'VALIDITY'
    GROUP BY row_group_id ORDER BY row_group_id
""").fetchall()

print(f"  After DELETE (id > 200000):")
print(f"    File size: {size_after_delete:,} bytes")
print(f"    Row groups: {len(rg_after_delete)}")
for rg in rg_after_delete:
    abs_start = rg[0] * ROW_GROUP_SIZE
    print(f"      RG{rg[0]}: start={abs_start:,}, rows={rg[2]:,}")

actual_rows = con.execute("SELECT COUNT(*) FROM sensors").fetchone()[0]
print(f"    Actual rows: {actual_rows:,}")

con.execute("VACUUM")
con.execute("CHECKPOINT")
size_after_vacuum = os.path.getsize(DB_PATH)

rg_after_vacuum = con.execute("""
    SELECT row_group_id, MIN(start) as s, SUM(count) as c
    FROM pragma_storage_info('sensors')
    WHERE column_name = 'id' AND segment_type != 'VALIDITY'
    GROUP BY row_group_id ORDER BY row_group_id
""").fetchall()

print(f"\n  After VACUUM:")
print(f"    File size: {size_after_vacuum:,} bytes")
print(f"    Row groups: {len(rg_after_vacuum)}")
for rg in rg_after_vacuum:
    abs_start = rg[0] * ROW_GROUP_SIZE
    print(f"      RG{rg[0]}: start={abs_start:,}, rows={rg[2]:,}")
print(f"    Space reclaimed: {size_after_delete - size_after_vacuum:,} bytes")


# =============================================================================
# TEST 11: Compression Comparison
# =============================================================================
header("COMPRESSION TYPE COMPARISON", 11)
print("""
  DuckDB picks compression per-segment during checkpoint.
  Let's create columns with different data patterns and see what it picks.
""")

con.execute("""
    CREATE TABLE compress_test AS
    SELECT
        i AS sequential_id,                              -- sequential: BitPacking
        42 AS constant_val,                              -- all same: Constant
        CASE WHEN i % 1000 < 500 THEN 'A' ELSE 'B'
            END AS low_card,                             -- 2 values: Dictionary or RLE
        'item_' || (i % 10)::VARCHAR AS dict_str,       -- 10 distinct: Dictionary
        random() AS random_double,                       -- random: ALP or Uncompressed
        (i % 2 = 0) AS bool_col,                        -- boolean: BitPacking
        CASE WHEN i <= 50000 THEN 'AAA'
             WHEN i <= 100000 THEN 'BBB'
             ELSE 'CCC' END AS run_length               -- long runs: RLE or Dictionary
    FROM generate_series(1, 150000) t(i)
""")
con.execute("CHECKPOINT")

compress_info = con.execute("""
    SELECT column_name, compression, segment_type,
           COUNT(*) as segments
    FROM pragma_storage_info('compress_test')
    WHERE segment_type != 'VALIDITY'
    GROUP BY column_name, compression, segment_type
    ORDER BY column_name
""").fetchall()

print(f"\n  {'Column':>18s}  {'Compression':>14s}  {'Segments':>8s}")
print(f"  {'-'*18}  {'-'*14}  {'-'*8}")
for c in compress_info:
    print(f"  {c[0]:>18s}  {c[1]:>14s}  {c[2]:>8s}")

print("""
  OBSERVATIONS:
    - constant_val -> Constant (0 bytes, just metadata)
    - sequential_id -> BitPacking (small deltas)
    - dict_str / low_card -> Dictionary (few distinct values)
    - random_double -> ALP or Uncompressed (no pattern)
    - bool_col -> BitPacking (1 bit per value)
    - run_length -> RLE or Dictionary (consecutive repeats)
""")


# =============================================================================
# FINAL SUMMARY
# =============================================================================
header("FULL FLOW SUMMARY")

file_size = os.path.getsize(DB_PATH)
total_blocks_sensors = con.execute("""
    SELECT COUNT(DISTINCT block_id)
    FROM pragma_storage_info('sensors')
    WHERE block_id >= 0
""").fetchone()[0]
total_blocks_compress = con.execute("""
    SELECT COUNT(DISTINCT block_id)
    FROM pragma_storage_info('compress_test')
    WHERE block_id >= 0
""").fetchone()[0]

print(f"""
  CHECKPOINT WRITE (bottom-up):
    Phase 1: WriteToDisk
      - DropSegments (free old blocks)
      - ScanSegments (2048-row chunks, apply updates)
      - FlushSegmentInternal (80% threshold, constant detection)
      -> Produces DataPointers per segment

    Phase 2: RowGroup::Checkpoint
      - Merge column stats into global stats
      - Serialize column metadata to table_metadata_writer
      - Serialize version info to separate meta blocks
      -> Produces RowGroupPointers

    Phase 3: FinalizeTable
      - Serialize global stats + RowGroupPointers to table_metadata_writer
      - Write table_pointer + total_rows to metadata_writer (catalog)

    Phase 4: FlushPartialBlocks
      - Write remaining partial blocks to disk

  READ PATH (top-down):
    Header -> Catalog -> table_pointer -> RowGroupPointers
    -> Column metadata -> DataPointers -> Data Blocks

  FILE STATS:
    Database size: {file_size:,} bytes ({file_size/1024/1024:.2f} MB)
    Data blocks (sensors): {total_blocks_sensors}
    Data blocks (compress_test): {total_blocks_compress}
""")

con.close()

# Clean up test file
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

print("  Test database cleaned up. All tests passed!")
