"""
=============================================================================
DuckDB Internals - Demo 5: Version Info and Deletes
=============================================================================

From the article:
  "Each Row Group has version information, used for tracking deleted rows,
   which is stored in a separate meta block list."

  During checkpoint, RowGroup::Checkpoint calls CheckpointDeletes()
  to serialize version info into its own meta block list.

This script demonstrates how DuckDB handles deletes and updates
at the storage level, showing the versioning mechanism.
=============================================================================
"""

import duckdb
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "demo_versions.duckdb")

if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

con = duckdb.connect(DB_PATH)

# ─────────────────────────────────────────────────────────────
# DEMO 1: See storage before and after deletes
# ─────────────────────────────────────────────────────────────
print("=" * 70)
print("DEMO 1: Storage Info Before and After Deletes")
print("=" * 70)

con.execute("""
    CREATE TABLE versioned (
        id    INTEGER PRIMARY KEY,
        name  VARCHAR,
        value DOUBLE
    )
""")

con.execute("""
    INSERT INTO versioned
    SELECT i, 'item_' || i::VARCHAR, random() * 100
    FROM generate_series(1, 200000) t(i)
""")

con.execute("CHECKPOINT")

# Check storage before deletes
print("\nBEFORE deletes:")
before = con.execute("""
    SELECT column_name, segment_type,
           COUNT(*) as segments,
           SUM(count) as total_rows,
           MIN(start) as min_start,
           MAX(start + count - 1) as max_end
    FROM pragma_storage_info('versioned')
    GROUP BY column_name, segment_type
    ORDER BY column_name, segment_type
""").fetchall()

print(f"  {'Column':>12s} {'Type':>10s} {'Segments':>9s} {'Rows':>10s} {'Range':>20s}")
print(f"  {'-'*12} {'-'*10} {'-'*9} {'-'*10} {'-'*20}")
for r in before:
    print(f"  {r[0]:>12s} {r[1]:>10s} {r[2]:>9d} {r[3]:>10,d} {r[4]:>8,d}-{r[5]:>8,d}")

total_before = con.execute("SELECT COUNT(*) FROM versioned").fetchone()[0]
print(f"\n  Active rows: {total_before:,}")

# Delete some rows
print("\n  Deleting rows where id % 100 = 0 (every 100th row)...")
con.execute("DELETE FROM versioned WHERE id % 100 = 0")

# Checkpoint to persist the deletes
con.execute("CHECKPOINT")

total_after = con.execute("SELECT COUNT(*) FROM versioned").fetchone()[0]
print(f"  Active rows after delete: {total_after:,}")
print(f"  Rows deleted: {total_before - total_after:,}")

# Check storage after deletes
print("\nAFTER deletes + checkpoint:")
after = con.execute("""
    SELECT column_name, segment_type,
           COUNT(*) as segments,
           SUM(count) as total_rows,
           MIN(start) as min_start,
           MAX(start + count - 1) as max_end
    FROM pragma_storage_info('versioned')
    GROUP BY column_name, segment_type
    ORDER BY column_name, segment_type
""").fetchall()

print(f"  {'Column':>12s} {'Type':>10s} {'Segments':>9s} {'Rows':>10s} {'Range':>20s}")
print(f"  {'-'*12} {'-'*10} {'-'*9} {'-'*10} {'-'*20}")
for r in after:
    print(f"  {r[0]:>12s} {r[1]:>10s} {r[2]:>9d} {r[3]:>10,d} {r[4]:>8,d}-{r[5]:>8,d}")


# ─────────────────────────────────────────────────────────────
# DEMO 2: Updates as Delete + Insert
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("DEMO 2: Updates (internally = Delete + Insert)")
print("=" * 70)
print("""
From the article's source code:
  UpdateSegment::FetchCommittedRange -> MergeUpdateInfoRange
  "Applies committed updates" during checkpoint scanning.

DuckDB handles updates by marking old values and writing new ones.
Let's see this in action.
""")

con.execute("""
    CREATE TABLE update_demo (
        id    INTEGER,
        value INTEGER
    )
""")

con.execute("""
    INSERT INTO update_demo
    SELECT i, i * 10 FROM generate_series(1, 100000) t(i)
""")
con.execute("CHECKPOINT")

print("Before update:")
stats_before = con.execute("""
    SELECT MIN(value), MAX(value), COUNT(*) FROM update_demo
""").fetchone()
print(f"  MIN={stats_before[0]:,}, MAX={stats_before[1]:,}, COUNT={stats_before[2]:,}")

storage_before = con.execute("""
    SELECT COUNT(*) as segments, SUM(count) as total
    FROM pragma_storage_info('update_demo')
    WHERE column_name = 'value' AND segment_type != 'VALIDITY'
""").fetchone()
print(f"  Value column: {storage_before[0]} segments, {storage_before[1]:,} rows")

# Update 10% of rows
print("\n  Updating 10,000 rows (setting value = value * -1 where id <= 10000)...")
con.execute("UPDATE update_demo SET value = value * -1 WHERE id <= 10000")
con.execute("CHECKPOINT")

print("\nAfter update + checkpoint:")
stats_after = con.execute("""
    SELECT MIN(value), MAX(value), COUNT(*) FROM update_demo
""").fetchone()
print(f"  MIN={stats_after[0]:,}, MAX={stats_after[1]:,}, COUNT={stats_after[2]:,}")

storage_after = con.execute("""
    SELECT COUNT(*) as segments, SUM(count) as total
    FROM pragma_storage_info('update_demo')
    WHERE column_name = 'value' AND segment_type != 'VALIDITY'
""").fetchone()
print(f"  Value column: {storage_after[0]} segments, {storage_after[1]:,} rows")
print(f"\n  Note: The checkpoint process scans segments, applies committed")
print(f"  updates via MergeUpdateInfoRange, and writes new clean segments.")


# ─────────────────────────────────────────────────────────────
# DEMO 3: File size growth with modifications
# ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("DEMO 3: File Size and Block Reuse")
print("=" * 70)
print("""
From the article:
  "Mark all data blocks of old column segments as modified.
   They will be added to the free list for reuse."

  ColumnDataCheckpointer::DropSegments() marks old blocks for reuse.
  New segments get allocated from the free list or new blocks.
""")

# Track file size through operations
sizes = []

sizes.append(("After initial load", os.path.getsize(DB_PATH)))

# Insert more data
con.execute("""
    INSERT INTO update_demo
    SELECT i + 100000, i * 5 FROM generate_series(1, 50000) t(i)
""")
con.execute("CHECKPOINT")
sizes.append(("After INSERT 50K rows", os.path.getsize(DB_PATH)))

# Delete some data
con.execute("DELETE FROM update_demo WHERE id > 120000")
con.execute("CHECKPOINT")
sizes.append(("After DELETE 30K rows", os.path.getsize(DB_PATH)))

# Update more data
con.execute("UPDATE update_demo SET value = 0 WHERE id > 50000")
con.execute("CHECKPOINT")
sizes.append(("After UPDATE 70K rows", os.path.getsize(DB_PATH)))

# Vacuum to reclaim space
con.execute("VACUUM")
sizes.append(("After VACUUM", os.path.getsize(DB_PATH)))

print(f"\n  {'Operation':<30s} {'File Size':>12s} {'Change':>10s}")
print(f"  {'-'*30} {'-'*12} {'-'*10}")
prev = 0
for label, size in sizes:
    change = size - prev if prev > 0 else 0
    sign = "+" if change > 0 else ""
    print(f"  {label:<30s} {size:>10,d} B {sign + str(change) if prev > 0 else '':>10s}")
    prev = size

con.close()

if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

print(f"\nDone! Temporary database cleaned up.")
