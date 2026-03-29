"""
=============================================================================
DuckDB Internals - Demo 6: Inspect a Real DuckDB File
=============================================================================

This is an interactive tool that lets you inspect any DuckDB database
file and see all the storage concepts from the article:

  - Catalog metadata (table definitions)
  - Row groups and their ranges
  - Column data and segments
  - Compression types
  - Block allocation
  - File structure

Run this on the demo.duckdb file from Demo 1, or any DuckDB file.
=============================================================================
"""

import duckdb
import os
import sys
import struct


def format_bytes(n):
    """Format bytes into human-readable string."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def inspect_file_header(filepath):
    """Read and display the DuckDB file header."""
    print("\n" + "=" * 70)
    print("FILE HEADER")
    print("=" * 70)

    file_size = os.path.getsize(filepath)
    print(f"  File path: {filepath}")
    print(f"  File size: {format_bytes(file_size)} ({file_size:,} bytes)")

    with open(filepath, 'rb') as f:
        # DuckDB magic bytes
        magic = f.read(4)
        print(f"  Magic bytes: {magic}")

        # Read more of header
        f.seek(0)
        header = f.read(64)
        print(f"  First 64 bytes (hex): {header[:32].hex()}")
        print(f"                        {header[32:64].hex()}")


def inspect_tables(con):
    """Inspect all tables in the database."""
    print("\n" + "=" * 70)
    print("CATALOG: TABLES (Layer 1)")
    print("=" * 70)

    tables = con.execute("""
        SELECT table_name, column_count, estimated_size, index_count
        FROM duckdb_tables()
        ORDER BY table_name
    """).fetchall()

    if not tables:
        print("  No tables found.")
        return []

    for t in tables:
        print(f"\n  Table: {t[0]}")
        print(f"    Columns:        {t[1]}")
        print(f"    Estimated size: {format_bytes(t[2])}")
        print(f"    Indexes:        {t[3]}")

        # Column details
        cols = con.execute(f"""
            SELECT column_name, data_type, is_nullable
            FROM duckdb_columns()
            WHERE table_name = '{t[0]}'
            ORDER BY column_index
        """).fetchall()

        print(f"    Column definitions:")
        for c in cols:
            print(f"      - {c[0]:20s} {c[1]:12s} nullable={c[2]}")

    return [t[0] for t in tables]


def inspect_row_groups(con, table_name):
    """Inspect row groups for a table."""
    print(f"\n  ROW GROUPS for '{table_name}' (Layer 2)")
    print(f"  " + "-" * 60)

    rgs = con.execute(f"""
        SELECT row_group_id,
               MIN(start) as min_start,
               MAX(start + count) as rg_end,
               COUNT(DISTINCT column_id) as num_columns
        FROM pragma_storage_info('{table_name}')
        GROUP BY row_group_id
        ORDER BY row_group_id
    """).fetchall()

    print(f"  {'RG_ID':>6s} {'Start':>10s} {'End':>10s} {'Rows':>8s} {'Columns':>8s}")
    print(f"  {'-'*6} {'-'*10} {'-'*10} {'-'*8} {'-'*8}")
    for rg in rgs:
        rg_rows = rg[2] - rg[1]
        print(f"  {rg[0]:>6d} {rg[1]:>10,d} {rg[2]:>10,d} {rg_rows:>8,d} {rg[3]:>8d}")

    return len(rgs)


def inspect_column_data(con, table_name):
    """Inspect column data for a table."""
    print(f"\n  COLUMN DATA for '{table_name}' (Layer 3)")
    print(f"  " + "-" * 60)

    cols = con.execute(f"""
        SELECT column_name, column_id, segment_type,
               COUNT(*) as num_segments,
               SUM(count) as total_rows,
               MIN(compression) as compression
        FROM pragma_storage_info('{table_name}')
        GROUP BY column_name, column_id, segment_type
        ORDER BY column_id, segment_type
    """).fetchall()

    print(f"  {'Column':>15s} {'ID':>4s} {'Type':>10s} {'Segments':>9s} {'Rows':>10s} {'Compression':>14s}")
    print(f"  {'-'*15} {'-'*4} {'-'*10} {'-'*9} {'-'*10} {'-'*14}")
    for c in cols:
        print(f"  {c[0]:>15s} {c[1]:>4d} {c[2]:>10s} {c[3]:>9d} {c[4]:>10,d} {c[5]:>14s}")


def inspect_segments(con, table_name):
    """Inspect individual column segments."""
    print(f"\n  COLUMN SEGMENTS for '{table_name}' (Layer 4)")
    print(f"  " + "-" * 60)

    segs = con.execute(f"""
        SELECT column_name, segment_type, segment_id,
               start, count, compression, block_id, block_offset
        FROM pragma_storage_info('{table_name}')
        ORDER BY row_group_id, column_id, segment_type, segment_id
    """).fetchall()

    print(f"  {'Column':>12s} {'Type':>8s} {'Seg':>4s} {'Start':>10s} {'Count':>8s} "
          f"{'Compress':>12s} {'Block':>8s} {'Offset':>8s}")
    print(f"  {'-'*12} {'-'*8} {'-'*4} {'-'*10} {'-'*8} {'-'*12} {'-'*8} {'-'*8}")

    for s in segs:
        const = "*" if s[6] < 0 or s[6] > 100000000 else " "
        print(f"  {s[0]:>12s} {s[1]:>8s} {s[2]:>4d} {s[3]:>10,d} {s[4]:>8,d} "
              f"{s[5]:>12s} {s[6]:>8d} {s[7]:>8d}{const}")

    print(f"\n  * = constant segment (no data block)")
    print(f"  Total segments: {len(segs)}")


def inspect_compression_stats(con, table_name):
    """Show compression statistics."""
    print(f"\n  COMPRESSION STATISTICS for '{table_name}'")
    print(f"  " + "-" * 60)

    stats = con.execute(f"""
        SELECT compression,
               COUNT(*) as segment_count,
               SUM(count) as total_rows
        FROM pragma_storage_info('{table_name}')
        GROUP BY compression
        ORDER BY segment_count DESC
    """).fetchall()

    print(f"  {'Compression':>16s} {'Segments':>9s} {'Rows':>12s}")
    print(f"  {'-'*16} {'-'*9} {'-'*12}")
    for s in stats:
        print(f"  {s[0]:>16s} {s[1]:>9d} {s[2]:>12,d}")


def inspect_block_usage(con, table_name):
    """Show block allocation and sharing."""
    print(f"\n  BLOCK USAGE for '{table_name}'")
    print(f"  " + "-" * 60)

    blocks = con.execute(f"""
        SELECT block_id,
               COUNT(*) as segments_in_block,
               COUNT(DISTINCT column_name) as columns_using,
               SUM(count) as total_rows
        FROM pragma_storage_info('{table_name}')
        WHERE block_id >= 0
        GROUP BY block_id
        ORDER BY block_id
    """).fetchall()

    shared = [b for b in blocks if b[1] > 1]
    dedicated = [b for b in blocks if b[1] == 1]

    print(f"  Total data blocks:    {len(blocks)}")
    print(f"  Dedicated blocks:     {len(dedicated)} (1 segment per block)")
    print(f"  Shared blocks:        {len(shared)} (multiple segments per block)")

    if shared:
        print(f"\n  Shared blocks detail:")
        print(f"  {'Block':>8s} {'Segments':>9s} {'Columns':>8s} {'Rows':>10s}")
        print(f"  {'-'*8} {'-'*9} {'-'*8} {'-'*10}")
        for b in shared[:10]:
            print(f"  {b[0]:>8d} {b[1]:>9d} {b[2]:>8d} {b[3]:>10,d}")


def main():
    # Try to use demo.duckdb from Demo 1, or accept a path
    default_path = os.path.join(os.path.dirname(__file__), "demo.duckdb")

    if len(sys.argv) > 1:
        db_path = sys.argv[1]
    elif os.path.exists(default_path):
        db_path = default_path
    else:
        # Create a sample database
        print("No demo.duckdb found. Run 01_four_layer_hierarchy.py first,")
        print("or creating a sample database...")
        db_path = default_path
        con = duckdb.connect(db_path)
        con.execute("""
            CREATE TABLE sample AS
            SELECT i AS id, 'name_' || i::VARCHAR AS name, random() * 100 AS value
            FROM generate_series(1, 200000) t(i)
        """)
        con.execute("CHECKPOINT")
        con.close()

    print("=" * 70)
    print(f"DUCKDB FILE INSPECTOR")
    print(f"Inspecting: {db_path}")
    print("=" * 70)

    # Inspect file header
    inspect_file_header(db_path)

    # Open and inspect
    con = duckdb.connect(db_path, read_only=True)

    # List and inspect tables
    table_names = inspect_tables(con)

    for table in table_names:
        print(f"\n{'#' * 70}")
        print(f"# Detailed inspection of table: {table}")
        print(f"{'#' * 70}")

        inspect_row_groups(con, table)
        inspect_column_data(con, table)
        inspect_segments(con, table)
        inspect_compression_stats(con, table)
        inspect_block_usage(con, table)

    con.close()
    print(f"\nDone! You can also run: python {__file__} <path-to-your.duckdb>")


if __name__ == "__main__":
    main()
