import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
"""
Part 3 - Demo 01: Query Pipeline Overview
==========================================
Every SQL query in DuckDB goes through the same pipeline:

  SQL text
    -> Parser        (SQL -> AST)
    -> Transformer   (PG AST -> DuckDB AST / SQLStatement)
    -> Binder        (resolve tables, columns, functions via Catalog)
    -> Planner       (BoundStatement -> Logical Plan)
    -> Optimizer     (Logical Plan -> Optimized Logical Plan)
    -> PhysicalPlan  (Logical -> Physical operators)
    -> Executor      (Pipelines -> Events -> Tasks -> Results)

This script demonstrates each stage using DuckDB's EXPLAIN output,
showing what happens at the logical and physical plan levels.
"""
import duckdb
import os
import tempfile


def show_plan(con, query, plan_type="all"):
    """Show EXPLAIN output for a query."""
    if plan_type == "all":
        result = con.execute(f"EXPLAIN {query}").fetchall()
    elif plan_type == "analyze":
        result = con.execute(f"EXPLAIN ANALYZE {query}").fetchall()
    else:
        result = con.execute(f"EXPLAIN {query}").fetchall()

    for row in result:
        print(f"  [{row[0]}]")
        for line in row[1].split("\n"):
            print(f"    {line}")
    print()


def main():
    print("=" * 70)
    print("QUERY PIPELINE OVERVIEW")
    print("=" * 70)

    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE orders (
            id INTEGER,
            customer_id INTEGER,
            amount DOUBLE,
            status VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE customers (
            id INTEGER,
            name VARCHAR,
            country VARCHAR
        )
    """)
    con.execute("""
        INSERT INTO customers
        SELECT i, 'customer_' || i, CASE WHEN i % 3 = 0 THEN 'US'
            WHEN i % 3 = 1 THEN 'UK' ELSE 'FR' END
        FROM range(100) t(i)
    """)
    con.execute("""
        INSERT INTO orders
        SELECT i, i % 100, (random() * 1000)::DOUBLE,
            CASE WHEN i % 4 = 0 THEN 'completed'
                 WHEN i % 4 = 1 THEN 'pending'
                 WHEN i % 4 = 2 THEN 'shipped'
                 ELSE 'cancelled' END
        FROM range(10000) t(i)
    """)

    # --- Stage 1: Simple SELECT ---
    print("\n" + "-" * 70)
    print("STAGE 1: Simple SELECT (scan + filter)")
    print("-" * 70)
    print("\n  SQL: SELECT * FROM orders WHERE amount > 500\n")
    show_plan(con, "SELECT * FROM orders WHERE amount > 500")

    # --- Stage 2: Aggregation ---
    print("-" * 70)
    print("STAGE 2: Aggregation (scan + group by)")
    print("-" * 70)
    print("\n  SQL: SELECT status, COUNT(*), AVG(amount) FROM orders GROUP BY status\n")
    show_plan(con, "SELECT status, COUNT(*), AVG(amount) FROM orders GROUP BY status")

    # --- Stage 3: JOIN ---
    print("-" * 70)
    print("STAGE 3: JOIN (two tables)")
    print("-" * 70)
    query = """
        SELECT c.name, SUM(o.amount) as total
        FROM orders o
        JOIN customers c ON o.customer_id = c.id
        WHERE c.country = 'US'
        GROUP BY c.name
        ORDER BY total DESC
        LIMIT 10
    """
    print(f"  SQL: {query.strip()}\n")
    show_plan(con, query)

    # --- Stage 4: Subquery ---
    print("-" * 70)
    print("STAGE 4: Subquery")
    print("-" * 70)
    query = """
        SELECT * FROM orders
        WHERE customer_id IN (
            SELECT id FROM customers WHERE country = 'UK'
        )
    """
    print(f"  SQL: {query.strip()}\n")
    show_plan(con, query)

    # --- Stage 5: DDL also goes through the same pipeline ---
    print("-" * 70)
    print("STAGE 5: DDL goes through the same pipeline")
    print("-" * 70)
    print("\n  SQL: CREATE TABLE test AS SELECT 1 as x\n")
    show_plan(con, "CREATE TABLE test AS SELECT 1 as x")

    # --- Summary ---
    print("=" * 70)
    print("KEY OBSERVATIONS")
    print("=" * 70)
    print("""
  1. Every query shows both LOGICAL and PHYSICAL plan
  2. Logical plan = WHAT to compute (relational algebra)
     Physical plan = HOW to compute it (actual algorithms)
  3. Simple filter  -> SEQ_SCAN with filter pushdown
  4. GROUP BY       -> HASH_GROUP_BY operator
  5. JOIN           -> HASH_JOIN (physical choice for equality join)
  6. ORDER BY+LIMIT -> TOP_N (optimized, doesn't sort everything)
  7. Subquery IN    -> Often rewritten to SEMI JOIN by optimizer
  8. Even DDL (CREATE TABLE) goes through the same pipeline
    """)


if __name__ == "__main__":
    main()
