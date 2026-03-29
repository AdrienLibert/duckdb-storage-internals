import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
"""
Part 3 - Demo 03: Optimizer Effects
=====================================
The optimizer transforms the logical plan to make it faster.
Common optimizations:
  - Filter pushdown (move filters closer to scan)
  - Projection pushdown (only read needed columns)
  - Join reordering (smaller table first)
  - Subquery to join conversion
  - Constant folding (compute constants at plan time)
  - TOP_N optimization (ORDER BY + LIMIT)

This script shows plans with optimizer ON vs OFF to see the difference.
"""
import duckdb


def compare_plans(con, query, description):
    """Show physical plan with optimizer ON and OFF."""
    print(f"\n  SQL: {query.strip()}\n")

    # Optimizer ON (default)
    result_on = con.execute(f"EXPLAIN {query}").fetchall()

    # Optimizer OFF
    con.execute("PRAGMA disable_optimizer")
    result_off = con.execute(f"EXPLAIN {query}").fetchall()
    con.execute("PRAGMA enable_optimizer")

    for row in result_off:
        if row[0] == "physical_plan":
            print("  OPTIMIZER OFF:")
            for line in row[1].split("\n"):
                print(f"    {line}")

    print()

    for row in result_on:
        if row[0] == "physical_plan":
            print("  OPTIMIZER ON:")
            for line in row[1].split("\n"):
                print(f"    {line}")

    print()


def main():
    print("=" * 70)
    print("OPTIMIZER EFFECTS")
    print("=" * 70)

    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE products (id INTEGER, name VARCHAR, category VARCHAR, price DOUBLE)
    """)
    con.execute("""
        CREATE TABLE sales (id INTEGER, product_id INTEGER, quantity INTEGER, sale_date DATE)
    """)
    con.execute("""
        INSERT INTO products
        SELECT i, 'product_' || i,
            CASE WHEN i % 5 = 0 THEN 'electronics'
                 WHEN i % 5 = 1 THEN 'books'
                 WHEN i % 5 = 2 THEN 'clothing'
                 WHEN i % 5 = 3 THEN 'food'
                 ELSE 'toys' END,
            (random() * 100)::DOUBLE
        FROM range(1000) t(i)
    """)
    con.execute("""
        INSERT INTO sales
        SELECT i, i % 1000, (random() * 10 + 1)::INTEGER,
            '2024-01-01'::DATE + (i % 365)::INTEGER
        FROM range(100000) t(i)
    """)

    # --- 1: Filter pushdown ---
    print("\n" + "-" * 70)
    print("1. FILTER PUSHDOWN")
    print("   Moves filter closer to scan to read less data")
    print("-" * 70)
    compare_plans(con, """
        SELECT * FROM products WHERE price > 50
    """, "filter pushdown")

    # --- 2: Projection pushdown ---
    print("-" * 70)
    print("2. PROJECTION PUSHDOWN")
    print("   Only reads columns that are actually needed")
    print("-" * 70)
    compare_plans(con, """
        SELECT name FROM products WHERE category = 'books'
    """, "projection pushdown")

    # --- 3: JOIN + filter ---
    print("-" * 70)
    print("3. JOIN WITH FILTER -- filter pushed before join")
    print("-" * 70)
    compare_plans(con, """
        SELECT p.name, SUM(s.quantity)
        FROM sales s
        JOIN products p ON s.product_id = p.id
        WHERE p.category = 'electronics'
        GROUP BY p.name
    """, "join filter pushdown")

    # --- 4: ORDER BY + LIMIT -> TOP_N ---
    print("-" * 70)
    print("4. TOP_N OPTIMIZATION")
    print("   ORDER BY + LIMIT merged into single efficient operator")
    print("-" * 70)
    compare_plans(con, """
        SELECT * FROM sales ORDER BY quantity DESC LIMIT 5
    """, "top_n")

    # --- 5: Constant folding ---
    print("-" * 70)
    print("5. CONSTANT FOLDING")
    print("   Computes constant expressions at plan time")
    print("-" * 70)
    compare_plans(con, """
        SELECT * FROM products WHERE price > 10 * 5
    """, "constant folding")

    # --- 6: Subquery elimination ---
    print("-" * 70)
    print("6. SUBQUERY -> JOIN REWRITE")
    print("   IN/EXISTS subqueries converted to efficient joins")
    print("-" * 70)
    compare_plans(con, """
        SELECT * FROM products
        WHERE id IN (SELECT product_id FROM sales WHERE quantity > 5)
    """, "subquery elimination")

    # --- Summary ---
    print("=" * 70)
    print("OPTIMIZER SUMMARY")
    print("=" * 70)
    print("""
  Optimization          What it does
  --------------------  -----------------------------------------------
  Filter pushdown       Move WHERE closer to SCAN (read less data)
  Projection pushdown   Only read needed columns (skip unused ones)
  Join reordering       Put smaller table on build side of hash join
  Subquery flattening   IN/EXISTS -> SEMI JOIN (avoids repeated scans)
  Constant folding      10 * 5 -> 50 at plan time
  TOP_N                 ORDER BY + LIMIT -> no full sort needed
  Common subexpr elim   Compute shared expressions once

  The optimizer doesn't change WHAT the query returns.
  It only changes HOW it's computed -- fewer reads, less work, same result.
    """)


if __name__ == "__main__":
    main()
