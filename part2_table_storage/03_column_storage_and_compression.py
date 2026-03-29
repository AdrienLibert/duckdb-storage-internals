"""
=============================================================================
DuckDB Internals - Demo 3: Column Storage, Compression & Block Allocation
=============================================================================

From the article:
  - Column Segments are stored in 256-KB Data Blocks.
  - If segment size > 80% of 256KB -> gets its own block.
  - Otherwise -> packed into a partial block with other segments.
  - Constant segments (all same value, or all NULL/not-NULL validity)
    store only statistics, no data block needed.

This script demonstrates these concepts using real DuckDB queries.
=============================================================================
"""

import duckdb
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "demo_compression.duckdb")

if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

con = duckdb.connect(DB_PATH)

# ─────────────────────────────────────────────────────────────
# DEMO 1: See how different data types use different block sizes
# ─────────────────────────────────────────────────────────────
print("=" * 70)
print("DEMO 1: Column Segment Sizes by Data Type")
print("=" * 70)
print("""
A 256-KB block can hold different numbers of values depending on type:
  - INTEGER (4 bytes):  256KB / 4  = 65,536 values
  - BIGINT  (8 bytes):  256KB / 8  = 32,768 values
  - DOUBLE  (8 bytes):  256KB / 8  = 32,768 values
  - VARCHAR: variable length, compressed differently

Let's create a table and see actual segment sizes.
""")

con.execute("""
    CREATE TABLE type_demo (
        col_int     INTEGER,
        col_bigint  BIGINT,
        col_double  DOUBLE,
        col_varchar VARCHAR,
        col_bool    BOOLEAN
    )
""")

con.execute("""
    INSERT INTO type_demo
    SELECT
        i::INTEGER,
        i::BIGINT,
        i::DOUBLE,
        'value_' || i::VARCHAR,
        (i % 2 = 0)::BOOLEAN
    FROM generate_series(1, 200000) t(i)
""")

con.execute("CHECKPOINT")

segments = con.execute("""
    SELECT column_name, segment_type, segment_id, start, count,
           compression, block_id, block_offset
    FROM pragma_storage_info('type_demo')
    WHERE segment_type != 'VALIDITY'
    ORDER BY column_name, segment_id
""").fetchall()

print(f"  {'Column':>12s} {'Seg':>4s} {'StartRow':>10s} {'Count':>8s} {'Compression':>14s} {'BlockID':>8s} {'Offset':>8s}")
print(f"  {'-'*12} {'-'*4} {'-'*10} {'-'*8} {'-'*14} {'-'*8} {'-'*8}")
for s in segments:
    print(f"  {s[0]:>12s} {s[2]:>4d} {s[3]:>10,d} {s[4]:>8,d} {s[5]:>14s} {s[6]:>8d} {s[7]:>8d}")


# ─────────────────────────────────────────────────────────────
# DEMO 2: Constant Segments (no data block needed)
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("DEMO 2: Constant Segments (no data block needed)")
print("=" * 70)
print("""
From the article:
  "If a segment contains only constant values, only its statistics
   but not the data are stored."

  Cases:
  1. Validity column that is all NULL or all not-NULL
  2. Numeric column where all values are identical

  The block_id will be INVALID (-1 or max value) for constant segments.
""")

con.execute("""
    CREATE TABLE constant_demo (
        all_same_int   INTEGER,      -- All values = 42 -> constant segment
        all_not_null   INTEGER,      -- No NULLs -> validity is constant
        has_some_nulls INTEGER,      -- Some NULLs -> validity NOT constant
        all_null       INTEGER       -- All NULL -> constant segment
    )
""")

con.execute("""
    INSERT INTO constant_demo
    SELECT
        42,                                          -- always 42
        i,                                           -- never NULL
        CASE WHEN i % 10 = 0 THEN NULL ELSE i END,  -- 10% NULLs
        NULL                                         -- always NULL
    FROM generate_series(1, 200000) t(i)
""")

con.execute("CHECKPOINT")

const_segments = con.execute("""
    SELECT column_name, segment_type, segment_id, count,
           compression, block_id, block_offset
    FROM pragma_storage_info('constant_demo')
    ORDER BY column_name, segment_type, segment_id
""").fetchall()

print(f"\n  {'Column':>16s} {'Type':>10s} {'Seg':>4s} {'Count':>8s} {'Compress':>14s} {'BlockID':>8s} {'Offset':>8s}")
print(f"  {'-'*16} {'-'*10} {'-'*4} {'-'*8} {'-'*14} {'-'*8} {'-'*8}")
for s in const_segments:
    marker = " <-- CONSTANT!" if s[5] < 0 or s[5] > 1000000 else ""
    print(f"  {s[0]:>16s} {s[1]:>10s} {s[2]:>4d} {s[3]:>8,d} {s[4]:>14s} {s[5]:>8d} {s[6]:>8d}{marker}")


# ─────────────────────────────────────────────────────────────
# DEMO 3: Compression types in action
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("DEMO 3: Compression Types")
print("=" * 70)
print("""
DuckDB automatically selects compression per column segment.
From the article, the checkpoint process:
  1. Analyzes data to pick best compression
  2. Scans segments and compresses
  3. Writes compressed data to blocks

Common compression types:
  - Uncompressed: raw data
  - Constant: single value
  - RLE (Run-Length Encoding): repeated values
  - BitPacking: small integers packed tightly
  - Dictionary: string deduplication
  - FSST: Fast Static Symbol Table (string compression)
""")

con.execute("""
    CREATE TABLE compress_demo (
        sequential    INTEGER,   -- 1,2,3... -> good for BitPacking/Frame of Reference
        low_cardinality VARCHAR, -- few distinct values -> Dictionary compression
        random_double DOUBLE,    -- random values -> harder to compress
        repeated_int  INTEGER,   -- many repeats -> RLE
        monotonic     BIGINT     -- monotonically increasing -> Delta encoding
    )
""")

con.execute("""
    INSERT INTO compress_demo
    SELECT
        i,
        CASE i % 5
            WHEN 0 THEN 'alpha'
            WHEN 1 THEN 'beta'
            WHEN 2 THEN 'gamma'
            WHEN 3 THEN 'delta'
            WHEN 4 THEN 'epsilon'
        END,
        random() * 1000000,
        (i / 1000)::INTEGER,  -- same value for 1000 consecutive rows
        i * 100::BIGINT
    FROM generate_series(1, 200000) t(i)
""")

con.execute("CHECKPOINT")

compress = con.execute("""
    SELECT column_name, segment_type, compression,
           COUNT(*) as num_segments,
           SUM(count) as total_rows
    FROM pragma_storage_info('compress_demo')
    WHERE segment_type != 'VALIDITY'
    GROUP BY column_name, segment_type, compression
    ORDER BY column_name
""").fetchall()

print(f"\n  {'Column':>18s} {'Type':>10s} {'Compression':>16s} {'Segments':>9s} {'Rows':>10s}")
print(f"  {'-'*18} {'-'*10} {'-'*16} {'-'*9} {'-'*10}")
for c in compress:
    print(f"  {c[0]:>18s} {c[1]:>10s} {c[2]:>16s} {c[3]:>9d} {c[4]:>10,d}")


# ─────────────────────────────────────────────────────────────
# DEMO 4: Partial Block Sharing
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("DEMO 4: Block Sharing (Partial Blocks)")
print("=" * 70)
print("""
From the article:
  - If segment_size > 80% of 256KB -> gets its own block
  - If segment_size <= 80% of 256KB -> PartialBlockManager tries
    to pack it with other small segments in the same block.

Small columns or heavily compressed data share blocks.
Let's see if any block_ids are shared between different columns.
""")

shared = con.execute("""
    WITH block_usage AS (
        SELECT block_id, column_name, segment_type, block_offset
        FROM pragma_storage_info('compress_demo')
        WHERE block_id >= 0
    )
    SELECT block_id,
           COUNT(DISTINCT column_name || segment_type) as users,
           STRING_AGG(DISTINCT column_name || '(' || segment_type || ')', ', ') as columns
    FROM block_usage
    GROUP BY block_id
    HAVING COUNT(DISTINCT column_name || segment_type) > 1
    ORDER BY block_id
    LIMIT 10
""").fetchall()

if shared:
    print(f"\n  Blocks shared between multiple column segments:")
    print(f"  {'BlockID':>8s} {'Users':>6s}  {'Columns'}")
    print(f"  {'-'*8} {'-'*6}  {'-'*40}")
    for s in shared:
        print(f"  {s[0]:>8d} {s[1]:>6d}  {s[2]}")
else:
    print("\n  No shared blocks found (segments are large enough for own blocks)")

    # Show block allocation pattern instead
    blocks = con.execute("""
        SELECT column_name, segment_type, block_id, block_offset,
               count as rows_in_segment
        FROM pragma_storage_info('compress_demo')
        WHERE block_id >= 0
        ORDER BY block_id, block_offset
        LIMIT 20
    """).fetchall()

    print(f"\n  Block allocation pattern:")
    print(f"  {'Column':>18s} {'Type':>10s} {'BlockID':>8s} {'Offset':>8s} {'Rows':>8s}")
    print(f"  {'-'*18} {'-'*10} {'-'*8} {'-'*8} {'-'*8}")
    for b in blocks:
        print(f"  {b[0]:>18s} {b[1]:>10s} {b[2]:>8d} {b[3]:>8d} {b[4]:>8,d}")

con.close()

# Clean up
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

print(f"\nDone! Temporary database cleaned up.")
