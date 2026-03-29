"""
Exercise -- Part 3: Execution Layer
====================================
Implement DuckDB's query execution concepts in Python.

You will build: query stage classification, logical-to-physical mapping,
pipeline breaker detection, pipeline splitting, and optimizer prediction.

Instructions:
  1. Replace every `None  # TODO` with the correct expression/code.
  2. Run this file: python exercise_part3_execution_layer.py
  3. Each section prints PASS/FAIL. Aim for all PASS.
"""

import duckdb

# =============================================================
# Exercise 1: Query Processing Stages
# =============================================================

def get_stage_order() -> list[str]:
    """
    Return the 7 query processing stages in correct order.

    Choose from (unordered):
      "Executor", "PhysicalPlanGenerator", "Transformer", "Binder",
      "Optimizer", "Parser", "Planner"
    """
    # TODO: return them in the correct order
    return []  # TODO


def get_stage_role(stage: str) -> str:
    """
    Return what each stage does. Match these descriptions to the stages:

      - "Parses SQL text into a PostgreSQL-format AST"
      - "Converts PG AST into DuckDB AST (SQLStatement, QueryNode, TableRef, ParsedExpression)"
      - "Resolves names against Catalog, validates tables/columns/functions exist"
      - "Creates logical operator tree from bound AST"
      - "Applies optimization rules to logical plan"
      - "Converts logical operators to physical operators"
      - "Divides plan into Pipelines and executes Tasks"
    """
    roles = {
        # TODO: map each stage name to its description
    }
    return roles.get(stage, "Unknown")


def check_stages():
    score = 0

    order = get_stage_order()
    expected = ["Parser", "Transformer", "Binder", "Planner", "Optimizer",
                "PhysicalPlanGenerator", "Executor"]

    ok = order == expected
    print(f"  correct stage order: {'PASS' if ok else f'FAIL (got {order})'}")
    score += ok

    ok = "PostgreSQL" in get_stage_role("Parser") or "PG" in get_stage_role("Parser")
    print(f"  Parser role mentions PostgreSQL: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = "Catalog" in get_stage_role("Binder") or "catalog" in get_stage_role("Binder").lower()
    print(f"  Binder role mentions Catalog: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = "logical" in get_stage_role("Planner").lower()
    print(f"  Planner role mentions logical: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = "physical" in get_stage_role("PhysicalPlanGenerator").lower()
    print(f"  PhysicalPlanGenerator role mentions physical: {'PASS' if ok else 'FAIL'}")
    score += ok

    ok = "Pipeline" in get_stage_role("Executor") or "pipeline" in get_stage_role("Executor").lower()
    print(f"  Executor role mentions Pipeline: {'PASS' if ok else 'FAIL'}")
    score += ok

    return score, 6

print("\n" + "="*60)
print("Exercise 1: Query Processing Stages")
print("="*60)
s, t = check_stages()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 2: Logical -> Physical Operator Mapping
# =============================================================

def logical_to_physical(logical_op: str, context: dict | None = None) -> str:
    """
    Map a logical operator to the correct physical operator.

    Mappings to implement:
      - "SCAN"      -> "SEQ_SCAN" (default) or "INDEX_SCAN" (if context has index=True)
      - "FILTER"    -> "FILTER"
      - "PROJECTION"-> "PROJECTION"
      - "JOIN_EQ"   -> "HASH_JOIN"       (equality join)
      - "JOIN_INEQ" -> "NESTED_LOOP_JOIN" (inequality join)
      - "JOIN_CROSS" -> "CROSS_PRODUCT"  (no condition)
      - "AGGREGATE" -> "HASH_GROUP_BY" (if has GROUP BY, context group_by=True)
                     -> "UNGROUPED_AGGREGATE" (no GROUP BY)
      - "ORDER_BY"  -> "TOP_N" (if context has limit=True)
                     -> "SORT" (no limit)
      - "IN_SUBQUERY" -> "MARK_JOIN" or "SEMI_JOIN" -- return "SEMI_JOIN"
    """
    if context is None:
        context = {}

    # TODO: implement the mapping logic
    return "UNKNOWN"  # TODO


def check_logical_to_physical():
    score = 0

    tests = [
        (("SCAN", None), "SEQ_SCAN"),
        (("SCAN", {"index": True}), "INDEX_SCAN"),
        (("FILTER", None), "FILTER"),
        (("JOIN_EQ", None), "HASH_JOIN"),
        (("JOIN_INEQ", None), "NESTED_LOOP_JOIN"),
        (("JOIN_CROSS", None), "CROSS_PRODUCT"),
        (("AGGREGATE", {"group_by": True}), "HASH_GROUP_BY"),
        (("AGGREGATE", {"group_by": False}), "UNGROUPED_AGGREGATE"),
        (("ORDER_BY", {"limit": True}), "TOP_N"),
        (("ORDER_BY", None), "SORT"),
        (("IN_SUBQUERY", None), "SEMI_JOIN"),
    ]
    for (op, ctx), expected in tests:
        got = logical_to_physical(op, ctx)
        ok = got == expected
        label = f"{op}" + (f" ({ctx})" if ctx else "")
        print(f"  {label:40s} -> {expected}: {'PASS' if ok else f'FAIL (got {got})'}")
        score += ok

    return score, len(tests)

print("="*60)
print("Exercise 2: Logical -> Physical Mapping")
print("="*60)
s, t = check_logical_to_physical()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 3: Pipeline Breaker Detection
# =============================================================

def is_pipeline_breaker(operator: str) -> bool:
    """
    Determine if a physical operator is a pipeline breaker.

    A pipeline breaker is an operator that must consume ALL its input
    before producing ANY output.

    Pipeline breakers:
      - HASH_GROUP_BY (must see all rows to compute aggregates)
      - SORT (must see all rows before producing sorted output)
      - HASH_JOIN (build side must be fully hashed before probing)
      - WINDOW (must see entire partition)
      - ORDER_BY (same as SORT)

    NOT pipeline breakers (streaming):
      - SEQ_SCAN, FILTER, PROJECTION, LIMIT, TOP_N, UNGROUPED_AGGREGATE
    """
    # TODO: return True if the operator is a pipeline breaker
    return None  # TODO


def check_pipeline_breakers():
    score = 0

    breakers = ["HASH_GROUP_BY", "SORT", "HASH_JOIN", "WINDOW", "ORDER_BY"]
    streamers = ["SEQ_SCAN", "FILTER", "PROJECTION", "LIMIT", "TOP_N"]

    for op in breakers:
        ok = is_pipeline_breaker(op) == True
        print(f"  {op:20s} is breaker: {'PASS' if ok else 'FAIL'}")
        score += ok

    for op in streamers:
        ok = is_pipeline_breaker(op) == False
        print(f"  {op:20s} is streaming: {'PASS' if ok else 'FAIL'}")
        score += ok

    return score, len(breakers) + len(streamers)

print("="*60)
print("Exercise 3: Pipeline Breaker Detection")
print("="*60)
s, t = check_pipeline_breakers()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 4: Pipeline Splitting
# =============================================================

def split_into_pipelines(operators: list[str]) -> list[list[str]]:
    """
    Given a list of physical operators (in execution order, bottom to top),
    split them into pipelines at pipeline breakers.

    A pipeline breaker ENDS the current pipeline and starts a new one.
    The breaker itself belongs to the pipeline it ends.

    Example:
      ["SEQ_SCAN", "FILTER", "HASH_GROUP_BY", "PROJECTION", "SORT", "LIMIT"]
      ->
      Pipeline 1: ["SEQ_SCAN", "FILTER", "HASH_GROUP_BY"]
      Pipeline 2: ["PROJECTION", "SORT"]
      Pipeline 3: ["LIMIT"]

    Note: The breaker terminates the pipeline because downstream operators
    cannot receive data until the breaker has consumed all input.
    """
    pipelines = []
    current = []

    for op in operators:
        # TODO: add the operator to the current pipeline
        # TODO: if it's a breaker, close the current pipeline and start a new one
        pass  # TODO

    # Don't forget the last pipeline if it has operators
    # TODO

    return pipelines


def count_events(num_pipelines: int) -> int:
    """
    Each Pipeline corresponds to exactly 4 Events:
      PipelineInitializeEvent, PipelineEvent, PipelineFinishEvent, PipelineCompleteEvent

    Return the total number of events.
    """
    return None  # TODO


def check_pipeline_splitting():
    score = 0

    # Test 1: simple scan + filter (no breaker)
    p = split_into_pipelines(["SEQ_SCAN", "FILTER", "PROJECTION"])
    ok = p == [["SEQ_SCAN", "FILTER", "PROJECTION"]]
    print(f"  no breakers -> 1 pipeline: {'PASS' if ok else f'FAIL ({p})'}")
    score += ok

    # Test 2: aggregation
    p = split_into_pipelines(["SEQ_SCAN", "FILTER", "HASH_GROUP_BY", "PROJECTION"])
    ok = len(p) == 2 and p[0] == ["SEQ_SCAN", "FILTER", "HASH_GROUP_BY"] and p[1] == ["PROJECTION"]
    print(f"  GROUP BY splits into 2: {'PASS' if ok else f'FAIL ({p})'}")
    score += ok

    # Test 3: join + sort
    p = split_into_pipelines(["SEQ_SCAN", "HASH_JOIN", "SORT", "LIMIT"])
    ok = len(p) == 3
    print(f"  JOIN + SORT -> 3 pipelines: {'PASS' if ok else f'FAIL ({p})'}")
    score += ok

    ok = p == [["SEQ_SCAN", "HASH_JOIN"], ["SORT"], ["LIMIT"]] if len(p) == 3 else False
    print(f"  correct split boundaries: {'PASS' if ok else f'FAIL ({p})'}")
    score += ok

    # Test 4: complex chain
    p = split_into_pipelines(["SEQ_SCAN", "FILTER", "HASH_JOIN", "HASH_GROUP_BY", "SORT", "LIMIT"])
    ok = len(p) == 4
    print(f"  3 breakers -> 4 pipelines: {'PASS' if ok else f'FAIL (got {len(p)})'}")
    score += ok

    # Test 5: events
    ok = count_events(3) == 12
    print(f"  3 pipelines -> 12 events: {'PASS' if ok else f'FAIL (got {count_events(3)})'}")
    score += ok

    ok = count_events(1) == 4
    print(f"  1 pipeline -> 4 events: {'PASS' if ok else f'FAIL (got {count_events(1)})'}")
    score += ok

    return score, 7

print("="*60)
print("Exercise 4: Pipeline Splitting")
print("="*60)
s, t = check_pipeline_splitting()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 5: Optimizer Prediction
# =============================================================

def predict_optimization(query_pattern: str) -> str:
    """
    Given a query pattern, predict which optimizer transformation applies.

    Patterns and expected optimizations:
      - "SELECT * FROM t WHERE x > 10"
        -> "filter_pushdown" (filter pushed into scan)

      - "SELECT a FROM t WHERE x > 10"
        -> "projection_pushdown" (only columns a, x read)

      - "SELECT * FROM t ORDER BY x LIMIT 5"
        -> "top_n" (ORDER BY + LIMIT merged into TOP_N)

      - "SELECT * FROM t WHERE x IN (SELECT y FROM s)"
        -> "subquery_to_join" (IN subquery -> SEMI JOIN)

      - "SELECT * FROM t WHERE x > 10 * 5"
        -> "constant_folding" (10 * 5 computed at plan time)

      - "SELECT * FROM big JOIN small ON big.id = small.id"
        -> "join_reorder" (smaller table on build side)
    """
    optimizations = {
        "SELECT * FROM t WHERE x > 10":                        None,  # TODO
        "SELECT a FROM t WHERE x > 10":                        None,  # TODO
        "SELECT * FROM t ORDER BY x LIMIT 5":                  None,  # TODO
        "SELECT * FROM t WHERE x IN (SELECT y FROM s)":        None,  # TODO
        "SELECT * FROM t WHERE x > 10 * 5":                    None,  # TODO
        "SELECT * FROM big JOIN small ON big.id = small.id":   None,  # TODO
    }
    return optimizations.get(query_pattern, "unknown")


def check_optimizer_prediction():
    score = 0

    tests = [
        ("SELECT * FROM t WHERE x > 10",                      "filter_pushdown"),
        ("SELECT a FROM t WHERE x > 10",                      "projection_pushdown"),
        ("SELECT * FROM t ORDER BY x LIMIT 5",                "top_n"),
        ("SELECT * FROM t WHERE x IN (SELECT y FROM s)",      "subquery_to_join"),
        ("SELECT * FROM t WHERE x > 10 * 5",                  "constant_folding"),
        ("SELECT * FROM big JOIN small ON big.id = small.id", "join_reorder"),
    ]
    for query, expected in tests:
        got = predict_optimization(query)
        ok = got == expected
        short_q = query[:50] + "..." if len(query) > 50 else query
        print(f"  {short_q:55s} -> {expected}: {'PASS' if ok else f'FAIL (got {got})'}")
        score += ok

    return score, len(tests)

print("="*60)
print("Exercise 5: Optimizer Prediction")
print("="*60)
s, t = check_optimizer_prediction()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 6: Real Query Plan Analysis
# =============================================================

def analyze_query_plan(con: duckdb.DuckDBPyConnection, query: str) -> dict:
    """
    Use EXPLAIN to analyze a query plan.

    Return a dict with:
      - "physical_operators": list of physical operator names found in the plan
      - "has_top_n": True if TOP_N appears (ORDER BY + LIMIT optimization)
      - "has_hash_join": True if HASH_JOIN appears
      - "has_seq_scan": True if SEQ_SCAN appears
    """
    # TODO: run EXPLAIN on the query and parse the output
    # Hint: con.execute(f"EXPLAIN {query}").fetchall() returns rows with plan text
    #
    # The plan text contains lines like:
    #   +---------------------------+
    #   |         HASH_JOIN         |
    #   |   - - - - - - - - - -     |
    #
    # Look for operator names in the text.

    result = {
        "physical_operators": [],  # TODO: extract operator names
        "has_top_n":    None,      # TODO
        "has_hash_join": None,     # TODO
        "has_seq_scan":  None,     # TODO
    }
    return result


def check_real_plans():
    score = 0
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE products (id INTEGER, name VARCHAR, price DOUBLE)")
    con.execute("CREATE TABLE orders (id INTEGER, product_id INTEGER, qty INTEGER)")
    con.execute("INSERT INTO products SELECT i, 'prod_' || i, random() * 100 FROM range(1000) t(i)")
    con.execute("INSERT INTO orders SELECT i, (random() * 999)::INTEGER, (random() * 10)::INTEGER FROM range(5000) t(i)")

    try:
        # Test 1: ORDER BY + LIMIT -> should have TOP_N
        plan = analyze_query_plan(con, "SELECT * FROM products ORDER BY price LIMIT 10")
        ok = plan["has_top_n"] == True
        print(f"  ORDER BY + LIMIT -> TOP_N: {'PASS' if ok else 'FAIL'}")
        score += ok

        # Test 2: JOIN -> should have HASH_JOIN
        plan = analyze_query_plan(con, "SELECT * FROM products p JOIN orders o ON p.id = o.product_id")
        ok = plan["has_hash_join"] == True
        print(f"  JOIN -> HASH_JOIN: {'PASS' if ok else 'FAIL'}")
        score += ok

        # Test 3: simple scan
        plan = analyze_query_plan(con, "SELECT * FROM products WHERE price > 50")
        ok = plan["has_seq_scan"] == True
        print(f"  simple WHERE -> SEQ_SCAN: {'PASS' if ok else 'FAIL'}")
        score += ok

        ok = len(plan["physical_operators"]) > 0
        print(f"  operators extracted: {'PASS' if ok else 'FAIL'}")
        score += ok

    except Exception as e:
        print(f"  ERROR: {e}")
    finally:
        con.close()

    return score, 4

print("="*60)
print("Exercise 6: Real Query Plan Analysis")
print("="*60)
s, t = check_real_plans()
print(f"\n  Score: {s}/{t}\n")


# =============================================================
# Exercise 7: Task Scheduling Simulation
# =============================================================

class Task:
    def __init__(self, task_id: int, event_id: int, pipeline_id: int):
        self.task_id = task_id
        self.event_id = event_id
        self.pipeline_id = pipeline_id
        self.completed = False

    def execute(self):
        self.completed = True


class Event:
    """
    An Event generates Tasks and tracks their completion.

    When ALL tasks of an event are completed, the event is "finished"
    and dependent events can be scheduled.
    """
    def __init__(self, event_id: int, pipeline_id: int, num_tasks: int):
        self.event_id = event_id
        self.pipeline_id = pipeline_id
        self.tasks = [Task(i, event_id, pipeline_id) for i in range(num_tasks)]
        self.dependencies: list["Event"] = []
        self.scheduled = False

    def add_dependency(self, event: "Event"):
        """This event depends on `event` -- cannot start until `event` is finished."""
        self.dependencies.append(event)

    def is_ready(self) -> bool:
        """
        An event is ready to schedule when ALL its dependencies are finished.
        An event with no dependencies is immediately ready.
        """
        # TODO
        return None  # TODO

    def is_finished(self) -> bool:
        """An event is finished when ALL its tasks are completed."""
        # TODO
        return None  # TODO


class Scheduler:
    """
    Simple task scheduler.

    Rules:
      - Events with no unfinished dependencies are "ready" and get scheduled
      - Scheduled events add their tasks to the task queue
      - Worker threads pick tasks from the queue and execute them
      - When all tasks of an event finish, check for newly-ready events
    """
    def __init__(self, events: list[Event]):
        self.events = events
        self.task_queue: list[Task] = []
        self.executed_order: list[int] = []  # event_ids in finish order

    def schedule_ready_events(self):
        """Find events that are ready and not yet scheduled, add their tasks to the queue."""
        for event in self.events:
            if not event.scheduled and event.is_ready():
                event.scheduled = True
                # TODO: add all tasks of this event to self.task_queue
                pass  # TODO

    def run(self) -> list[int]:
        """
        Execute all events by repeatedly:
          1. Schedule ready events
          2. Execute all tasks in the queue
          3. Track which events finished
          4. Repeat until all events are done

        Return the list of event_ids in the order they finished.
        """
        while True:
            self.schedule_ready_events()

            if not self.task_queue:
                break

            # Execute all queued tasks
            while self.task_queue:
                task = self.task_queue.pop(0)
                task.execute()

            # Check which events just finished
            for event in self.events:
                if event.is_finished() and event.event_id not in self.executed_order:
                    # TODO: record this event as finished
                    pass  # TODO

        return self.executed_order


def check_scheduler():
    score = 0

    # Build: Pipeline 0 (no deps) -> Pipeline 1 (depends on P0)
    # Each pipeline has 1 event with 2 tasks
    e0 = Event(0, pipeline_id=0, num_tasks=2)
    e1 = Event(1, pipeline_id=1, num_tasks=2)
    e1.add_dependency(e0)

    scheduler = Scheduler([e0, e1])
    order = scheduler.run()

    ok = order == [0, 1]
    print(f"  P0 finishes before P1: {'PASS' if ok else f'FAIL (got {order})'}")
    score += ok

    ok = all(t.completed for t in e0.tasks + e1.tasks)
    print(f"  all tasks completed: {'PASS' if ok else 'FAIL'}")
    score += ok

    # More complex: diamond dependency
    #   e0 -> e1
    #   e0 -> e2
    #   e1, e2 -> e3
    e0 = Event(0, 0, 1)
    e1 = Event(1, 1, 1)
    e2 = Event(2, 2, 1)
    e3 = Event(3, 3, 1)
    e1.add_dependency(e0)
    e2.add_dependency(e0)
    e3.add_dependency(e1)
    e3.add_dependency(e2)

    scheduler = Scheduler([e0, e1, e2, e3])
    order = scheduler.run()

    ok = order[0] == 0 and order[-1] == 3
    print(f"  diamond: e0 first, e3 last: {'PASS' if ok else f'FAIL (got {order})'}")
    score += ok

    ok = set(order) == {0, 1, 2, 3}
    print(f"  all 4 events executed: {'PASS' if ok else f'FAIL (got {order})'}")
    score += ok

    return score, 4

print("="*60)
print("Exercise 7: Task Scheduling Simulation")
print("="*60)
s, t = check_scheduler()
print(f"\n  Score: {s}/{t}\n")


print("="*60)
print("Done! Review any FAIL items and try again.")
print("="*60)
