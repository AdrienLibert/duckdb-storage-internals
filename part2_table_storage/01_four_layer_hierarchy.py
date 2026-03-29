"""
=============================================================================
DuckDB Internals - Demo 1: The 4-Layer Storage Hierarchy
=============================================================================

From the article:
  Table -> Row Groups -> Column Data -> Column Segments

  - A Table is horizontally partitioned by rows into multiple Row Groups.
  - A Row Group is vertically partitioned by columns into Column Data.
  - Column Data is horizontally partitioned into Column Segments.
  - A Column Segment = actual data, typically a 256-KB block.

This script creates a real DuckDB table and uses internal functions
to inspect each layer of the hierarchy.
=============================================================================
"""

import duckdb
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "demo.duckdb")

# Clean up any previous run
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

con = duckdb.connect(DB_PATH)

# ─────────────────────────────────────────────────────────────
# STEP 1: Create a table with enough data to see multiple row groups
# DuckDB default row group size is 122,880 rows.
# We insert ~300K rows to get ~3 row groups.
# ─────────────────────────────────────────────────────────────
print("=" * 70)
print("STEP 1: Creating table with ~300K rows (expect ~3 row groups)")
print("=" * 70)

con.execute("""
    CREATE TABLE sensors (
        id       INTEGER,
        name     VARCHAR,
        value    DOUBLE,
        ts       TIMESTAMP,
        active   BOOLEAN
    )
""")

con.execute("""
    INSERT INTO sensors
    SELECT
        i AS id,
        'sensor_' || (i % 100)::VARCHAR AS name,
        random() * 100 AS value,
        TIMESTAMP '2024-01-01' + INTERVAL (i) SECOND AS ts,
        (i % 3 != 0) AS active
    FROM generate_series(1, 300000) t(i)
""")

# Force a checkpoint to persist data to disk (triggers the write process)
con.execute("CHECKPOINT")

row_count = con.execute("SELECT COUNT(*) FROM sensors").fetchone()[0]
print(f"\nTotal rows inserted: {row_count:,}")

# ─────────────────────────────────────────────────────────────
# STEP 2: Inspect LAYER 1 - The Table (catalog metadata)
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("LAYER 1: TABLE (Catalog Metadata)")
print("=" * 70)
print("""
In DuckDB's source code, a table is a DuckTableEntry containing a
pointer to a DataTable. The catalog stores:
  - Table name, schema, column definitions, constraints
  - A 'table_pointer' to the structural metadata
""")

result = con.execute("""
    SELECT table_name, column_count, estimated_size, index_count
    FROM duckdb_tables()
    WHERE table_name = 'sensors'
""").fetchone()

print(f"  Table name:     {result[0]}")
print(f"  Column count:   {result[1]}")
print(f"  Estimated size: {result[2]:,} bytes")
print(f"  Index count:    {result[3]}")

# Column definitions (part of CreateTableInfo::Serialize)
print("\n  Column definitions (serialized in the catalog):")
cols = con.execute("""
    SELECT column_name, data_type, column_index, is_nullable
    FROM duckdb_columns()
    WHERE table_name = 'sensors'
    ORDER BY column_index
""").fetchall()

for col in cols:
    print(f"    [{col[2]}] {col[0]:10s}  {col[1]:12s}  nullable={col[3]}")

# ─────────────────────────────────────────────────────────────
# STEP 3: Inspect LAYER 2 - Row Groups
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("LAYER 2: ROW GROUPS (horizontal partitioning of rows)")
print("=" * 70)
print("""
Each Row Group covers a range of rows, managed by a RowGroupSegmentTree.
The SegmentTree stores (start_row, count) and supports binary search.
Default row group size: 122,880 rows.
""")

# Use the storage info pragma to see row groups
storage = con.execute("""
    SELECT row_group_id,
           MIN(start) as rg_start,
           MAX(start + count) as rg_end,
           COUNT(DISTINCT column_id) as columns_in_group
    FROM pragma_storage_info('sensors')
    GROUP BY row_group_id
    ORDER BY row_group_id
""").fetchall()

print(f"  Number of row groups: {len(storage)}")
print(f"  {'RowGroup':>10s}  {'Start RowID':>12s}  {'End RowID':>10s}  {'Rows':>8s}  {'Columns':>8s}")
print(f"  {'-'*10}  {'-'*12}  {'-'*10}  {'-'*8}  {'-'*8}")
for rg in storage:
    rg_rows = rg[2] - rg[1]
    print(f"  {rg[0]:>10d}  {rg[1]:>12,d}  {rg[2]:>10,d}  {rg_rows:>8,d}  {rg[3]:>8d}")

# ─────────────────────────────────────────────────────────────
# STEP 4: Inspect LAYER 3 - Column Data (within a Row Group)
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("LAYER 3: COLUMN DATA (vertical partitioning within a Row Group)")
print("=" * 70)
print("""
Each Row Group contains one ColumnData per column. Each ColumnData
also has a ValidityColumnData for NULL tracking.

From source: StandardColumnData contains a ValidityColumnData.
The validity column has its own separate segments.
""")

col_data = con.execute("""
    SELECT column_name, column_id, row_group_id, segment_type, compression,
           COUNT(*) as num_segments
    FROM pragma_storage_info('sensors')
    GROUP BY column_name, column_id, row_group_id, segment_type, compression
    ORDER BY row_group_id, column_id, segment_type
""").fetchall()

print(f"  {'Column':>12s}  {'ColID':>5s}  {'RowGrp':>6s}  {'SegType':>10s}  {'Compress':>12s}  {'Segments':>8s}")
print(f"  {'-'*12}  {'-'*5}  {'-'*6}  {'-'*10}  {'-'*12}  {'-'*8}")
for cd in col_data:
    print(f"  {cd[0]:>12s}  {cd[1]:>5d}  {cd[2]:>6d}  {cd[3]:>10s}  {cd[4]:>12s}  {cd[5]:>8d}")

# ─────────────────────────────────────────────────────────────
# STEP 5: Inspect LAYER 4 - Column Segments (actual data blocks)
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("LAYER 4: COLUMN SEGMENTS (the actual 256-KB data blocks)")
print("=" * 70)
print("""
Each ColumnSegment maps to a data block via (block_id, block_offset).
From the article: DataPointer contains:
  - row_start, tuple_count
  - block_pointer (block_id + offset)
  - compression_type
  - statistics
""")

segments = con.execute("""
    SELECT column_name, column_id, row_group_id, segment_id,
           segment_type, start, count, compression, block_id, block_offset
    FROM pragma_storage_info('sensors')
    ORDER BY row_group_id, column_id, segment_type, segment_id
    LIMIT 30
""").fetchall()

print(f"\n  First 30 segments (showing the DataPointer fields):")
print(f"  {'Column':>10s} {'RG':>3s} {'Seg':>4s} {'Type':>8s} {'StartRow':>10s} {'Count':>8s} {'Compress':>12s} {'BlockID':>8s} {'Offset':>8s}")
print(f"  {'-'*10} {'-'*3} {'-'*4} {'-'*8} {'-'*10} {'-'*8} {'-'*12} {'-'*8} {'-'*8}")
for s in segments:
    print(f"  {s[0]:>10s} {s[2]:>3d} {s[3]:>4d} {s[4]:>8s} {s[5]:>10,d} {s[6]:>8,d} {s[7]:>12s} {s[8]:>8d} {s[9]:>8d}")

# ─────────────────────────────────────────────────────────────
# STEP 6: Summary - Show the full hierarchy visually
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("FULL HIERARCHY VISUALIZATION")
print("=" * 70)

all_data = con.execute("""
    SELECT row_group_id, column_name, column_id, segment_type,
           segment_id, start, count, compression, block_id
    FROM pragma_storage_info('sensors')
    ORDER BY row_group_id, column_id, segment_type, segment_id
""").fetchall()

current_rg = None
current_col = None
for row in all_data:
    rg_id, col_name, col_id, seg_type, seg_id, start, count, compress, blk = row

    if rg_id != current_rg:
        current_rg = rg_id
        current_col = None
        print(f"\n  Table: sensors")
        print(f"  +-- RowGroup {rg_id} (rows {start}..{start+count-1})")

    col_key = (col_id, seg_type)
    if col_key != current_col:
        current_col = col_key
        label = f"{col_name}" if seg_type != "VALIDITY" else f"{col_name} [VALIDITY]"
        print(f"      +-- ColumnData: {label}")

    print(f"          +-- Segment {seg_id}: rows={start}-{start+count-1}, "
          f"compress={compress}, block={blk}")

# ─────────────────────────────────────────────────────────────
# STEP 7: File size analysis
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("FILE SIZE ANALYSIS")
print("=" * 70)

file_size = os.path.getsize(DB_PATH)
block_size = 256 * 1024  # 256 KB
estimated_blocks = file_size / block_size

print(f"  Database file size: {file_size:,} bytes ({file_size/1024/1024:.2f} MB)")
print(f"  Block size:         {block_size:,} bytes (256 KB)")
print(f"  Estimated blocks:   {estimated_blocks:.1f}")

con.close()
print(f"\nDatabase saved to: {DB_PATH}")
print("You can open it with the DuckDB CLI to explore further.")
