import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
"""
Part 3 - Demo 04: Pipeline Execution
======================================
After the physical plan is built, DuckDB splits it into Pipelines.

A Pipeline is a chain of operators that can stream data through
without stopping. A "pipeline breaker" is an operator that needs
ALL input before producing ANY output (e.g., ORDER BY, HASH JOIN build).

Pipeline -> 4 Events (init, execute, finish, complete)
Event    -> N Tasks  (one per thread for parallelism)

This script uses EXPLAIN ANALYZE to show actual execution with
timing, rows processed, and pipeline structure.
"""
import duckdb


def explain_analyze(con, query):
    """Show EXPLAIN ANALYZE output."""
    print(f"\n  SQL: {query.strip()}\n")
    result = con.execute(f"EXPLAIN ANALYZE {query}").fetchall()
    for row in result:
        for line in row[1].split("\n"):
            print(f"    {line}")
    print()


def main():
    print("=" * 70)
    print("PIPELINE EXECUTION")
    print("=" * 70)

    con = duckdb.connect(":memory:")

    # Setup data
    con.execute("""
        CREATE TABLE t1 AS
        SELECT i as id, 'name_' || i as name, (random() * 100)::INTEGER as score
        FROM range(500000) t(i)
    """)
    con.execute("""
        CREATE TABLE t2 AS
        SELECT i as id, i % 1000 as group_id, (random() * 50)::DOUBLE as value
        FROM range(500000) t(i)
    """)

    # --- Example 1: Simple scan (1 pipeline) ---
    print("\n" + "-" * 70)
    print("EXAMPLE 1: Simple scan + filter (single pipeline, no breaker)")
    print("-" * 70)
    print("""
  Pipeline: SCAN -> FILTER -> RESULT
  No pipeline breaker = data streams straight through.
    """)
    explain_analyze(con, "SELECT * FROM t1 WHERE score > 90")

    # --- Example 2: Aggregation (2 pipelines) ---
    print("-" * 70)
    print("EXAMPLE 2: Aggregation (2 pipelines, GROUP BY is a breaker)")
    print("-" * 70)
    print("""
  Pipeline 1: SCAN -> HASH_GROUP_BY (build hash table)
              *** PIPELINE BREAK *** (must see all rows before outputting)
  Pipeline 2: HASH_GROUP_BY (scan hash table) -> RESULT
    """)
    explain_analyze(con, """
        SELECT score, COUNT(*) as cnt
        FROM t1
        GROUP BY score
    """)

    # --- Example 3: Hash Join (3 pipelines) ---
    print("-" * 70)
    print("EXAMPLE 3: Hash Join (3 pipelines)")
    print("-" * 70)
    print("""
  Pipeline 1: SCAN t2 -> HASH_JOIN (build side - builds hash table)
              *** PIPELINE BREAK *** (hash table must be complete)
  Pipeline 2: SCAN t1 -> HASH_JOIN (probe side) -> RESULT
  The build side blocks; the probe side streams.
    """)
    explain_analyze(con, """
        SELECT t1.name, t2.value
        FROM t1 JOIN t2 ON t1.id = t2.id
        WHERE t1.score > 95
    """)

    # --- Example 4: ORDER BY (pipeline breaker) ---
    print("-" * 70)
    print("EXAMPLE 4: ORDER BY (classic pipeline breaker)")
    print("-" * 70)
    print("""
  Pipeline 1: SCAN -> SORT (must collect ALL rows before sorting)
              *** PIPELINE BREAK ***
  Pipeline 2: SORT (output sorted rows) -> RESULT
    """)
    explain_analyze(con, """
        SELECT * FROM t1 ORDER BY score DESC
    """)

    # --- Example 5: Complex query (multiple breakers) ---
    print("-" * 70)
    print("EXAMPLE 5: Complex query with multiple pipeline breakers")
    print("-" * 70)
    print("""
  This query has:
  - JOIN (breaker for build side)
  - GROUP BY (breaker)
  - ORDER BY (breaker)
  Multiple pipelines chained with dependencies.
    """)
    explain_analyze(con, """
        SELECT t1.name, SUM(t2.value) as total
        FROM t1
        JOIN t2 ON t1.id = t2.id
        WHERE t1.score > 50
        GROUP BY t1.name
        ORDER BY total DESC
        LIMIT 10
    """)

    # --- Pipeline breakers summary ---
    print("=" * 70)
    print("PIPELINE BREAKERS -- WHY THEY BREAK")
    print("=" * 70)
    print("""
  Operator        Why it breaks the pipeline
  --------------- ---------------------------------------------------
  HASH_JOIN       Build side must be fully hashed before probing
  HASH_GROUP_BY   Must see ALL rows to compute aggregates
  ORDER BY/SORT   Must see ALL rows before outputting sorted result
  WINDOW          Must see partition before computing window functions

  Non-breakers (data streams through):
  --------------- ---------------------------------------------------
  SEQ_SCAN        Reads chunk by chunk
  FILTER          Checks each chunk immediately
  PROJECTION      Transforms each chunk immediately
  LIMIT           Just stops after N rows
    """)

    # --- Execution model summary ---
    print("=" * 70)
    print("EXECUTION MODEL SUMMARY")
    print("=" * 70)
    print("""
  Physical Plan
    |
    +-- split by pipeline breakers into:
    |
    Pipelines (ordered by dependencies)
      |
      +-- each pipeline has 4 Events:
      |     PipelineInitializeEvent
      |     PipelineEvent           (the actual work)
      |     PipelineFinishEvent
      |     PipelineCompleteEvent
      |
      +-- each Event creates N Tasks (one per thread)
            |
            Worker threads pick Tasks from a shared queue
            and execute them in parallel
    """)


if __name__ == "__main__":
    main()
