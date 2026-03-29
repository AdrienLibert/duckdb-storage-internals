import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
"""
Part 3 - Demo 05: Full Execution Trace
========================================
Traces a single query through every stage of DuckDB's execution layer:
  1. Parser:          SQL text -> AST
  2. Transformer:     PG AST -> DuckDB AST (SQLStatement)
  3. Binder:          Resolve table/column names via Catalog
  4. Planner:         BoundStatement -> Logical Plan
  5. Optimizer:       Logical Plan -> Optimized Logical Plan
  6. PhysicalPlanGen: Logical -> Physical operators
  7. Executor:        Pipelines -> Events -> Tasks -> Result

We trace this using EXPLAIN, EXPLAIN ANALYZE, profiling, and
pragmas to show as much of the internal state as possible.
"""
import duckdb
import json


def section(title):
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print(f"{'=' * 70}")


def main():
    print("=" * 70)
    print("FULL EXECUTION TRACE OF A SINGLE QUERY")
    print("=" * 70)

    con = duckdb.connect(":memory:")

    # Setup
    con.execute("""
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY,
            name VARCHAR,
            department VARCHAR,
            salary DOUBLE,
            hire_date DATE
        )
    """)
    con.execute("""
        CREATE TABLE departments (
            id INTEGER PRIMARY KEY,
            name VARCHAR,
            budget DOUBLE
        )
    """)
    con.execute("""
        INSERT INTO departments VALUES
            (1, 'Engineering', 500000),
            (2, 'Sales', 300000),
            (3, 'Marketing', 200000),
            (4, 'HR', 150000)
    """)
    con.execute("""
        INSERT INTO employees
        SELECT
            i,
            'emp_' || i,
            CASE WHEN i % 4 = 0 THEN 'Engineering'
                 WHEN i % 4 = 1 THEN 'Sales'
                 WHEN i % 4 = 2 THEN 'Marketing'
                 ELSE 'HR' END,
            30000 + (random() * 70000)::DOUBLE,
            '2020-01-01'::DATE + (random() * 1500)::INTEGER
        FROM range(10000) t(i)
    """)

    # The query we'll trace
    QUERY = """
        SELECT d.name as department,
               COUNT(*) as headcount,
               ROUND(AVG(e.salary), 2) as avg_salary,
               MIN(e.hire_date) as earliest_hire
        FROM employees e
        JOIN departments d ON e.department = d.name
        WHERE e.salary > 50000
        GROUP BY d.name
        ORDER BY avg_salary DESC
    """

    section("THE QUERY")
    print(f"\n{QUERY}")

    # --- Stage 1-2: Parser + Transformer ---
    section("STAGE 1-2: PARSER + TRANSFORMER")
    print("""
  SQL text is parsed by PostgreSQL's parser into a PG-format AST.
  The Transformer converts it to DuckDB's own AST (SQLStatement).

  DuckDB's AST has 4 base classes:
    SQLStatement      -> the complete statement (SELECT ...)
    QueryNode         -> the SELECT body
    TableRef          -> table references (employees, departments)
    ParsedExpression  -> expressions (e.salary > 50000, AVG(e.salary))

  This stage checks SYNTAX only. It does NOT check if tables exist.
  "SELECT * FROM nonexistent_table" would pass parsing just fine.
    """)

    # --- Stage 3: Binder ---
    section("STAGE 3: BINDER")
    print("""
  The Binder resolves names against the Catalog:
    - Does table 'employees' exist?        -> YES (found in catalog)
    - Does column 'salary' exist in it?    -> YES (DOUBLE type)
    - Is 'AVG' a valid function for DOUBLE? -> YES
    - Does 'nonexistent_col' exist?         -> ERROR!

  After binding, we know the exact types and sources of everything.
    """)
    # Demonstrate binding error
    print("  Binding error example:")
    try:
        con.execute("SELECT nonexistent_col FROM employees")
    except Exception as e:
        error_msg = str(e).split("\n")[0]
        print(f"    -> {error_msg}")
    print()

    # --- Stage 4-5: Planner + Optimizer ---
    section("STAGE 4-5: PLANNER + OPTIMIZER")
    print("\n  Unoptimized logical plan (optimizer OFF):\n")
    con.execute("PRAGMA disable_optimizer")
    result = con.execute(f"EXPLAIN {QUERY}").fetchall()
    for row in result:
        if row[0] == "logical_plan":
            for line in row[1].split("\n"):
                print(f"    {line}")
    con.execute("PRAGMA enable_optimizer")

    print("\n  Optimized logical plan (optimizer ON):\n")
    result = con.execute(f"EXPLAIN {QUERY}").fetchall()
    for row in result:
        if row[0] == "logical_plan":
            for line in row[1].split("\n"):
                print(f"    {line}")
    print()

    # --- Stage 6: Physical Plan ---
    section("STAGE 6: PHYSICAL PLAN GENERATOR")
    print("  Converts logical operators -> physical operators:\n")
    for row in result:
        if row[0] == "physical_plan":
            for line in row[1].split("\n"):
                print(f"    {line}")
    print()

    # --- Stage 7: Executor ---
    section("STAGE 7: EXECUTOR (Pipelines -> Events -> Tasks)")

    print("\n  Pipeline breakdown for this query:")
    print("""
    Pipeline 1: SCAN(departments) -> HASH_JOIN [build side]
                *** BREAK *** (hash table must be complete)

    Pipeline 2: SCAN(employees) -> FILTER(salary>50000)
                -> HASH_JOIN [probe] -> HASH_GROUP_BY [build]
                *** BREAK *** (must see all rows to compute AVG/COUNT)

    Pipeline 3: HASH_GROUP_BY [scan] -> SORT(avg_salary DESC) [build]
                *** BREAK *** (must see all groups to sort)

    Pipeline 4: SORT [scan] -> RESULT

    Dependencies: Pipeline 1 must finish before Pipeline 2 starts.
                  Pipeline 2 must finish before Pipeline 3 starts.
                  Pipeline 3 must finish before Pipeline 4 starts.
    """)

    # EXPLAIN ANALYZE for actual execution stats
    print("  Actual execution (EXPLAIN ANALYZE):\n")
    result = con.execute(f"EXPLAIN ANALYZE {QUERY}").fetchall()
    for row in result:
        for line in row[1].split("\n"):
            print(f"    {line}")
    print()

    # --- Final result ---
    section("FINAL RESULT")
    result = con.execute(QUERY).fetchall()
    print(f"\n  {'Department':<15} {'Headcount':<12} {'Avg Salary':<15} {'Earliest Hire'}")
    print(f"  {'-'*15} {'-'*12} {'-'*15} {'-'*13}")
    for row in result:
        print(f"  {row[0]:<15} {row[1]:<12} {row[2]:<15.2f} {row[3]}")

    # --- Complete flow summary ---
    section("COMPLETE FLOW SUMMARY")
    print("""
  SQL text
    |  Parser (PostgreSQL's parser)
    v
  PG AST
    |  Transformer
    v
  SQLStatement (DuckDB AST)
    |  Binder (checks Catalog: tables, columns, types)
    v
  BoundStatement
    |  Planner (Binder::CreatePlan)
    v
  Logical Plan (tree of LogicalOperators)
    |  Optimizer (filter pushdown, join reorder, etc.)
    v
  Optimized Logical Plan
    |  PhysicalPlanGenerator
    v
  Physical Plan (tree of PhysicalOperators)
    |  Executor::InitializeInternal (BuildPipelines)
    v
  Pipelines (split at pipeline breakers)
    |  Each pipeline -> 4 Events
    v
  Events (init, execute, finish, complete)
    |  Each event -> N Tasks
    v
  Tasks in queue -> Worker threads execute -> Result
    """)


if __name__ == "__main__":
    main()
