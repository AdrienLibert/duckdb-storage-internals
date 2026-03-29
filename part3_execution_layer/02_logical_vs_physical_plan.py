import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
"""
Part 3 - Demo 02: Logical vs Physical Plan
============================================
A logical operator says WHAT to do (filter, join, aggregate).
A physical operator says HOW to do it (hash join vs nested loop, seq scan vs index).

Same logical plan can produce different physical plans depending on:
  - Table size
  - Available indexes
  - Data distribution
  - Join type

This script shows the same logical operation mapping to different
physical operators depending on context.
"""
import duckdb


def explain_physical(con, query):
    """Extract just the physical plan."""
    result = con.execute(f"EXPLAIN {query}").fetchall()
    for row in result:
        if row[0] == "physical_plan":
            for line in row[1].split("\n"):
                print(f"    {line}")
    print()


def main():
    print("=" * 70)
    print("LOGICAL vs PHYSICAL PLAN")
    print("=" * 70)

    con = duckdb.connect(":memory:")

    con.execute("CREATE TABLE small_t (id INTEGER, val VARCHAR)")
    con.execute("INSERT INTO small_t SELECT i, 'val_' || i FROM range(10) t(i)")

    con.execute("CREATE TABLE big_t (id INTEGER, val VARCHAR)")
    con.execute("INSERT INTO big_t SELECT i, 'val_' || i FROM range(1000000) t(i)")

    con.execute("CREATE TABLE t1 (id INTEGER, x INTEGER)")
    con.execute("CREATE TABLE t2 (id INTEGER, y INTEGER)")
    con.execute("INSERT INTO t1 SELECT i, i * 10 FROM range(100000) t(i)")
    con.execute("INSERT INTO t2 SELECT i, i * 20 FROM range(100000) t(i)")

    # --- Example 1: Scan ---
    print("\n" + "-" * 70)
    print("EXAMPLE 1: Scan operator")
    print("-" * 70)
    print("\n  Logical: GET(table) -- just 'read from this table'")
    print("  Physical: SEQ_SCAN -- specific method: sequential scan\n")
    print("  Small table:")
    explain_physical(con, "SELECT * FROM small_t")
    print("  Big table (same logical op, same physical op, different cost):")
    explain_physical(con, "SELECT * FROM big_t")

    # --- Example 2: Join methods ---
    print("-" * 70)
    print("EXAMPLE 2: Join -- same logic, different physical methods")
    print("-" * 70)

    print("  Equality join (=) -> HASH_JOIN:")
    explain_physical(con, "SELECT * FROM t1 JOIN t2 ON t1.id = t2.id")

    print("  Inequality join (>) -> NESTED_LOOP_JOIN or BLOCKWISE_NL_JOIN:")
    explain_physical(con, "SELECT * FROM small_t a JOIN small_t b ON a.id > b.id")

    print("  Cross join (no condition) -> CROSS_PRODUCT:")
    explain_physical(con, "SELECT * FROM small_t a CROSS JOIN small_t b")

    # --- Example 3: Aggregation ---
    print("-" * 70)
    print("EXAMPLE 3: Aggregation -- logical vs physical")
    print("-" * 70)

    print("  GROUP BY with multiple groups -> HASH_GROUP_BY:")
    explain_physical(con, "SELECT val, COUNT(*) FROM big_t GROUP BY val")

    print("  Simple aggregate (no GROUP BY) -> UNGROUPED_AGGREGATE:")
    explain_physical(con, "SELECT COUNT(*), SUM(id) FROM big_t")

    # --- Example 4: Sort + Limit optimization ---
    print("-" * 70)
    print("EXAMPLE 4: ORDER BY + LIMIT optimization")
    print("-" * 70)

    print("  ORDER BY alone -> full SORT:")
    explain_physical(con, "SELECT * FROM big_t ORDER BY id DESC")

    print("  ORDER BY + LIMIT -> TOP_N (no full sort needed):")
    explain_physical(con, "SELECT * FROM big_t ORDER BY id DESC LIMIT 10")

    # --- Example 5: Subquery rewriting ---
    print("-" * 70)
    print("EXAMPLE 5: Subquery rewriting by optimizer")
    print("-" * 70)

    print("  IN subquery -> rewritten to SEMI JOIN:")
    explain_physical(con, """
        SELECT * FROM t1 WHERE id IN (SELECT id FROM t2 WHERE y > 50000)
    """)

    print("  EXISTS subquery -> also rewritten to SEMI JOIN:")
    explain_physical(con, """
        SELECT * FROM t1 WHERE EXISTS (SELECT 1 FROM t2 WHERE t2.id = t1.id)
    """)

    # --- Summary ---
    print("=" * 70)
    print("LOGICAL vs PHYSICAL OPERATOR MAPPING")
    print("=" * 70)
    print("""
  Logical Operator      Physical Operator(s)
  ------------------    ------------------------------------------
  GET / SCAN            SEQ_SCAN, INDEX_SCAN
  FILTER                (pushed into SCAN, or separate FILTER)
  PROJECTION            PROJECTION
  JOIN                  HASH_JOIN, NESTED_LOOP_JOIN, CROSS_PRODUCT
  AGGREGATE             HASH_GROUP_BY, UNGROUPED_AGGREGATE
  ORDER BY              SORT, TOP_N (when LIMIT present)
  LIMIT                 LIMIT (or merged into TOP_N)
  IN / EXISTS           Rewritten to MARK_JOIN / SEMI_JOIN

  Logical = relational algebra (WHAT)
  Physical = algorithm choice  (HOW)
    """)


if __name__ == "__main__":
    main()
