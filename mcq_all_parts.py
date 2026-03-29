"""
DuckDB Internals - Mixed MCQ (Parts 1, 2 & 3)
================================================
40 questions covering File Format, Table Storage, and Execution Layer.
Questions are shuffled each run. Tracks score and shows weak areas at the end.

Usage:
    python mcq_all_parts.py          # All 40 questions (shuffled)
    python mcq_all_parts.py 20       # Random subset of 20
    python mcq_all_parts.py --part 1 # Only Part 1 questions
    python mcq_all_parts.py --part 2 # Only Part 2 questions
    python mcq_all_parts.py --part 3 # Only Part 3 questions
"""

import random
import sys

# ─────────────────────────────────────────────
# Each question: (part, topic, question, choices, correct_index, explanation)
# ─────────────────────────────────────────────

QUESTIONS = [
    # ═══════════════════════════════════════════
    # PART 1 — File Format
    # ═══════════════════════════════════════════
    (
        1, "Header Structure",
        "What are the magic bytes at the start of a DuckDB file?",
        ["A) DBCK", "B) DUCK", "C) DKDB", "D) QUAK"],
        1,
        "The magic bytes are 'DUCK' (4 bytes), located at offset 8-11 in the Main Header."
    ),
    (
        1, "Header Structure",
        "How many header blocks does a DuckDB file contain and what are their sizes?",
        [
            "A) 2 blocks, each 4 KB",
            "B) 3 blocks: one 4 KB Main Header + two 4 KB Database Headers",
            "C) 3 blocks, each 256 KB",
            "D) 1 block of 12 KB"
        ],
        1,
        "There are 3 header blocks totaling 12 KB: Main Header (4 KB) + Database Header 0 (4 KB) + Database Header 1 (4 KB)."
    ),
    (
        1, "Header Rotation",
        "How does DuckDB determine which Database Header (h1 or h2) is the active one?",
        [
            "A) The one with the lower checksum",
            "B) Always h2 after initialization",
            "C) The one with the higher iteration value",
            "D) The one written most recently to the WAL"
        ],
        2,
        "The 'iteration' field is compared between h1 and h2. The header with the higher iteration is the active one."
    ),
    (
        1, "Meta Blocks",
        "How many meta blocks fit inside a single 256-KB data block?",
        ["A) 32", "B) 128", "C) 64", "D) 256"],
        2,
        "64 meta blocks per data block. Size = AlignFloor((256KB - 8B) / 64) = 4088 bytes each."
    ),
    (
        1, "Meta Blocks",
        "What is the usable content size of a single meta block (excluding the next-pointer)?",
        ["A) 4096 bytes", "B) 4088 bytes", "C) 4080 bytes", "D) 4000 bytes"],
        2,
        "Meta block = 4088 bytes total. First 8 bytes are the next-pointer, leaving 4080 bytes of usable content."
    ),
    (
        1, "Meta Block Pointer",
        "A MetaBlockPointer is a 64-bit value. How is it encoded?",
        [
            "A) Upper 32 bits = block_id, lower 32 bits = offset",
            "B) Upper 8 bits = meta block index, lower 56 bits = block_id",
            "C) Upper 56 bits = block_id, lower 8 bits = meta block index",
            "D) All 64 bits represent the byte offset in the file"
        ],
        1,
        "Upper 8 bits encode the index (0-63) of the meta block within the data block, lower 56 bits encode the block_id."
    ),
    (
        1, "Meta Block Chaining",
        "What value in the first 8 bytes of a meta block indicates the end of a chain?",
        ["A) 0", "B) 0xFFFF", "C) -1 (all bits set)", "D) The block's own ID"],
        2,
        "A value of -1 (INVALID_BLOCK) in the next-pointer field marks the end of a meta block chain."
    ),
    (
        1, "Catalog Serialization",
        "In DuckDB's binary serialization format, how is the end of an object marked?",
        ["A) A null byte (0x00)", "B) 0xFFFF (2 bytes)", "C) 0xFF (1 byte)", "D) A length-prefixed terminator"],
        1,
        "OnObjectEnd writes 0xFFFF (2 bytes) to mark the end of a serialized object."
    ),
    (
        1, "Free List",
        "When does DuckDB write the free list to disk?",
        [
            "A) After every INSERT statement",
            "B) During WriteHeader(), after the WAL checkpoint mark",
            "C) Before writing any catalog metadata",
            "D) Only during VACUUM"
        ],
        1,
        "Free list is persisted during WriteHeader(), which happens after the catalog metadata is flushed and the WAL checkpoint mark is written."
    ),
    (
        1, "Free List Pre-allocation",
        "Why does GetFreeListBlocks() need an iterative loop to pre-calculate meta blocks?",
        [
            "A) To ensure all blocks are zeroed first",
            "B) Because allocating meta blocks for the free list changes the free list itself",
            "C) To handle concurrent writers",
            "D) To compute checksums in advance"
        ],
        1,
        "Writing the free list requires meta blocks, which themselves consume blocks. The iterative loop accounts for this self-referential dependency."
    ),
    (
        1, "Crash Recovery",
        "How does the two-header rotation mechanism ensure crash safety?",
        [
            "A) Both headers are always identical",
            "B) 4 KB atomic write guarantee means a header write either fully succeeds or fully fails",
            "C) The WAL replays both headers on crash",
            "D) Checksums are validated on every read"
        ],
        1,
        "The 4 KB header fits within the OS atomic write guarantee. A crash during rotation leaves the old header intact."
    ),
    (
        1, "Block Management",
        "In MarkBlocksAsModified(), how are meta block free states tracked?",
        [
            "A) A linked list of free block IDs",
            "B) A bitwise integer where each bit represents a meta block (set = free)",
            "C) A hash map of block_id to boolean",
            "D) An array of 64 booleans"
        ],
        1,
        "A bitwise integer tracks meta block states. Bitwise OR merges old and current free states across checkpoints."
    ),

    # ═══════════════════════════════════════════
    # PART 2 — Table Storage
    # ═══════════════════════════════════════════
    (
        2, "4-Layer Hierarchy",
        "What are the 4 layers of DuckDB's storage hierarchy (top to bottom)?",
        [
            "A) Database → Schema → Table → Column",
            "B) Table → Row Group → Column Data → Column Segment",
            "C) File → Block → Page → Tuple",
            "D) Catalog → DataTable → RowGroupCollection → SegmentTree"
        ],
        1,
        "Table (catalog) → Row Group (horizontal partition) → Column Data (vertical partition) → Column Segment (256-KB data blocks)."
    ),
    (
        2, "Row Groups",
        "What is the default maximum number of rows per Row Group in DuckDB?",
        ["A) 65,536", "B) 100,000", "C) 122,880", "D) 262,144"],
        2,
        "Default row group size is 122,880 rows (= 60 * STANDARD_VECTOR_SIZE where vector_size = 2048)."
    ),
    (
        2, "Column Data Subclasses",
        "Which of the following is NOT a subclass of ColumnData?",
        [
            "A) StandardColumnData",
            "B) ValidityColumnData",
            "C) ListColumnData",
            "D) CompressedColumnData"
        ],
        3,
        "The three subclasses are StandardColumnData, ValidityColumnData, and ListColumnData. There is no CompressedColumnData class."
    ),
    (
        2, "Validity Column",
        "Where is the ValidityColumnData stored relative to a column's data?",
        [
            "A) In a separate table-level validity bitmap",
            "B) Embedded inside each StandardColumnData",
            "C) In the Row Group header",
            "D) In the catalog metadata"
        ],
        1,
        "Each StandardColumnData contains an embedded ValidityColumnData for NULL tracking. It's not separate — it's nested inside."
    ),
    (
        2, "Segment Tree",
        "DuckDB's SegmentTree is implemented as:",
        [
            "A) A balanced binary tree (AVL/Red-Black)",
            "B) A B+ tree with leaf pointers",
            "C) An ordered array enabling binary search",
            "D) A hash table with chaining"
        ],
        2,
        "Despite the name, SegmentTree is an ordered array of segments that supports binary search by Row ID, not an actual tree."
    ),
    (
        2, "Lazy Loading",
        "Which SegmentTree supports lazy loading and which does not?",
        [
            "A) Both support lazy loading",
            "B) ColumnSegmentTree supports it, RowGroupSegmentTree does not",
            "C) RowGroupSegmentTree supports it, ColumnSegmentTree does not",
            "D) Neither supports lazy loading"
        ],
        2,
        "RowGroupSegmentTree = SegmentTree<RowGroup, true> (lazy). ColumnSegmentTree = SegmentTree<ColumnSegment> (loads all at init)."
    ),
    (
        2, "Block Allocation",
        "When is a column segment given its own dedicated 256-KB block vs sharing a partial block?",
        [
            "A) Always gets its own block",
            "B) Shares when < 50% of block size",
            "C) Gets own block when > 80% of 256 KB; shares otherwise",
            "D) Gets own block when > 90% of 256 KB"
        ],
        2,
        "If segment size > 80% of 256 KB → allocate a new dedicated block. Otherwise → fit into a partial block managed by PartialBlockManager."
    ),
    (
        2, "Constant Segments",
        "What happens when all values in a column segment are identical?",
        [
            "A) The segment is compressed with RLE",
            "B) The segment is stored as a constant — no data block is allocated",
            "C) The segment uses dictionary encoding with 1 entry",
            "D) The segment is still stored normally but flagged"
        ],
        1,
        "Constant segments need no data block at all. They store the value in statistics only. block_id = INVALID_BLOCK (-1)."
    ),
    (
        2, "Checkpoint States",
        "What is the correct nesting order of checkpoint state objects (outermost to innermost)?",
        [
            "A) ColumnCheckpointState → RowGroupWriteData → CollectionCheckpointState",
            "B) CollectionCheckpointState → ColumnCheckpointState → RowGroupWriteData",
            "C) CollectionCheckpointState → RowGroupWriteData → ColumnCheckpointState → DataPointer",
            "D) RowGroupWriteData → CollectionCheckpointState → ColumnCheckpointState"
        ],
        2,
        "CollectionCheckpointState (collection) contains RowGroupWriteData (per RG), which contains ColumnCheckpointState (per column), which contains DataPointers (per segment)."
    ),
    (
        2, "Checkpoint Phases",
        "What are the 4 phases of the checkpoint write process in order?",
        [
            "A) Serialize → Compress → Write → Flush",
            "B) WriteToDisk → RowGroup::Checkpoint → FinalizeTable → FlushPartialBlocks",
            "C) AllocateBlocks → WriteData → WriteMetadata → WriteHeader",
            "D) DropSegments → ScanSegments → FinalizeCompress → WriteHeader"
        ],
        1,
        "Phase 1: WriteToDisk (DataPointers). Phase 2: RowGroup::Checkpoint (metadata). Phase 3: FinalizeTable (RowGroupPointers). Phase 4: FlushPartialBlocks."
    ),
    (
        2, "Storage Locations",
        "How many distinct storage locations on disk does the checkpoint process write to?",
        ["A) 2", "B) 3", "C) 4", "D) 5"],
        2,
        "4 locations: (1) Catalog meta blocks (metadata_writer), (2) Table meta blocks (table_metadata_writer), (3) Version info meta blocks, (4) Data blocks (256-KB)."
    ),
    (
        2, "MetadataWriters",
        "During checkpoint, how many MetadataWriter instances are used and what do they handle?",
        [
            "A) One writer for everything",
            "B) Two: metadata_writer (catalog) and table_metadata_writer (table structural metadata)",
            "C) Three: one per storage layer",
            "D) One per row group"
        ],
        1,
        "Two MetadataWriters: metadata_writer handles catalog entries, table_metadata_writer handles the detailed table/RG/column metadata."
    ),
    (
        2, "DataPointer Fields",
        "Which of these is NOT a field in a DataPointer?",
        [
            "A) row_start",
            "B) compression_type",
            "C) block_pointer (block_id + offset)",
            "D) column_name"
        ],
        3,
        "DataPointer contains: row_start, tuple_count, block_pointer, compression_type, statistics, segment_state. No column_name."
    ),
    (
        2, "DELETE Behavior",
        "When you DELETE rows in DuckDB, where is the deletion tracked?",
        [
            "A) The data blocks are immediately rewritten without the deleted rows",
            "B) In version info (separate meta block list per row group), not in data blocks",
            "C) In the free list",
            "D) In the catalog metadata"
        ],
        1,
        "Deletes are tracked in version info stored in a separate meta block list per row group. Data blocks are NOT modified. VACUUM rewrites them."
    ),
    (
        2, "UPDATE Behavior",
        "How does DuckDB implement an UPDATE internally?",
        [
            "A) In-place modification of the data block",
            "B) Copy-on-write of the entire row group",
            "C) DELETE the old row + INSERT the new row",
            "D) Append a delta record to the WAL"
        ],
        2,
        "UPDATE = DELETE (mark in version info) + INSERT (new row). The old data remains until VACUUM."
    ),
    (
        2, "DataPointer Serialization",
        "What property ID is used for the block_pointer field when serializing a DataPointer?",
        ["A) 100", "B) 101", "C) 102", "D) 103"],
        2,
        "Property IDs: 100=row_start, 101=tuple_count, 102=block_pointer, 103=compression_type, 104=statistics, 105=segment_state."
    ),
    (
        2, "Read Path",
        "When lazily loading a RowGroup's column data, what is the call chain?",
        [
            "A) Catalog::Read → DataTable::Scan → ColumnData::Fetch",
            "B) RowGroup::GetColumn → ColumnData::Deserialize → ColumnData::InitializeColumn → ColumnData::AppendSegment",
            "C) SegmentTree::Search → ColumnSegment::Load → Block::Read",
            "D) MetadataReader::Read → RowGroupPointer::Decode → DataPointer::Decode"
        ],
        1,
        "Lazy loading chain: RowGroup::GetColumn() → ColumnData::Deserialize() → InitializeColumn() → AppendSegment()."
    ),

    # ═══════════════════════════════════════════
    # PART 3 — Execution Layer
    # ═══════════════════════════════════════════
    (
        3, "Query Pipeline",
        "What is the correct order of DuckDB's query processing stages?",
        [
            "A) Parser → Binder → Planner → Transformer → Optimizer → Executor",
            "B) Parser → Transformer → Binder → Planner → Optimizer → PhysicalPlanGenerator → Executor",
            "C) Lexer → Parser → Binder → Optimizer → PhysicalPlanGenerator → Executor",
            "D) Parser → Transformer → Planner → Binder → Optimizer → Executor"
        ],
        1,
        "Parser → Transformer → Binder → Planner → Optimizer → PhysicalPlanGenerator → Executor. 7 stages total."
    ),
    (
        3, "Parser",
        "Which parser does DuckDB reuse for SQL parsing?",
        [
            "A) ANTLR4 grammar",
            "B) PostgreSQL's libpg_query parser",
            "C) SQLite's tokenizer",
            "D) A custom recursive descent parser"
        ],
        1,
        "DuckDB uses PostgreSQL's parser (third_party/libpg_query). It produces a PG-format AST that the Transformer converts to DuckDB's format."
    ),
    (
        3, "Transformer",
        "What are the 4 base AST classes that the Transformer produces?",
        [
            "A) Statement, Expression, Table, Column",
            "B) SQLStatement, QueryNode, TableRef, ParsedExpression",
            "C) SelectNode, FromClause, WhereClause, ProjectionList",
            "D) BoundStatement, BoundQuery, BoundTable, BoundExpression"
        ],
        1,
        "The 4 DuckDB AST base classes: SQLStatement, QueryNode, TableRef, ParsedExpression."
    ),
    (
        3, "Binder",
        "What does the Binder do that the Parser/Transformer cannot?",
        [
            "A) Check SQL syntax",
            "B) Resolve table/column names against the Catalog and validate they exist",
            "C) Choose physical operators",
            "D) Determine pipeline breakers"
        ],
        1,
        "The Binder resolves names against the Catalog (validates tables, columns, functions exist and gets their types). Parser only checks syntax."
    ),
    (
        3, "Planner Internals",
        "What is unusual about the relationship between Planner and Binder?",
        [
            "A) The Planner runs before the Binder",
            "B) Planner::CreatePlan calls Binder::Bind, and then Binder::Bind calls Binder::CreatePlan",
            "C) They share the same class",
            "D) The Planner bypasses the Binder for DDL statements"
        ],
        1,
        "Planner::CreatePlan calls Binder::Bind first, then after binding is complete, Binder::Bind delegates plan creation back via Binder::CreatePlan."
    ),
    (
        3, "Logical vs Physical",
        "What is the key difference between a logical operator and a physical operator?",
        [
            "A) Logical operators run faster",
            "B) Physical operators are always parallelized",
            "C) A logical operator says WHAT to compute; a physical operator says HOW",
            "D) Logical operators handle joins; physical operators handle scans"
        ],
        2,
        "Logical = relational algebra (what data satisfies this condition). Physical = actual algorithm (full scan + filter, or index scan, etc.)."
    ),
    (
        3, "Physical Plan Choices",
        "An equality JOIN (=) maps to which physical operator?",
        [
            "A) NESTED_LOOP_JOIN",
            "B) HASH_JOIN",
            "C) CROSS_PRODUCT",
            "D) MERGE_JOIN"
        ],
        1,
        "Equality joins use HASH_JOIN. Inequality joins (>) use NESTED_LOOP_JOIN. No condition = CROSS_PRODUCT."
    ),
    (
        3, "Pipeline Breakers",
        "Which operator is a pipeline breaker and why?",
        [
            "A) SEQ_SCAN — it must read the whole table first",
            "B) FILTER — it needs all rows to compute selectivity",
            "C) HASH_GROUP_BY — it must see ALL rows before producing any output",
            "D) PROJECTION — it must validate all column types first"
        ],
        2,
        "A pipeline breaker must consume ALL input before producing ANY output. HASH_GROUP_BY, ORDER BY, HASH_JOIN (build side) are breakers. SEQ_SCAN and FILTER stream data."
    ),
    (
        3, "Pipeline Events",
        "How many Event types does each Pipeline correspond to?",
        [
            "A) 2: Start and End",
            "B) 3: Initialize, Execute, Finalize",
            "C) 4: PipelineInitializeEvent, PipelineEvent, PipelineFinishEvent, PipelineCompleteEvent",
            "D) 1 Event per operator in the pipeline"
        ],
        2,
        "Each Pipeline has 4 Events: Initialize → Execute (main) → Finish → Complete. This is because start/end need global thread synchronization."
    ),
    (
        3, "Task Scheduling",
        "How do client threads and worker threads differ in task fetching?",
        [
            "A) They are identical",
            "B) Client threads fetch only their own tasks; worker threads fetch any available task",
            "C) Worker threads have higher priority",
            "D) Client threads cannot execute tasks"
        ],
        1,
        "Client threads fetch only tasks they generated. Background worker threads fetch any available task from the queue."
    ),
    (
        3, "BuildPipelines",
        "How are physical plans divided into multiple Pipelines?",
        [
            "A) One pipeline per table referenced",
            "B) The optimizer marks pipeline boundaries",
            "C) All physical operators implement BuildPipelines(); calling the top-level operator's BuildPipelines() divides the plan",
            "D) The executor splits them based on available threads"
        ],
        2,
        "All physical operators implement BuildPipelines(). Calling the top-level operator's BuildPipelines() recursively divides the entire plan into pipelines."
    ),
    (
        3, "Optimizer",
        "Which of these is a function of DuckDB's Optimizer class?",
        [
            "A) Optimizer::Parse()",
            "B) Optimizer::Bind()",
            "C) Optimizer::RunBuiltInOptimizers()",
            "D) Optimizer::CreatePhysicalPlan()"
        ],
        2,
        "Key Optimizer functions: Optimize(), RunBuiltInOptimizers(), RunOptimizer(OptimizerType, callback), OptimizerDisabled()."
    ),
    (
        3, "TOP_N Optimization",
        "What optimization does DuckDB apply to ORDER BY + LIMIT?",
        [
            "A) Partial sort of the first N rows only",
            "B) Merges them into a single TOP_N operator, avoiding full sort",
            "C) Uses an index scan instead",
            "D) Parallelizes the sort across all threads"
        ],
        1,
        "ORDER BY + LIMIT is merged into TOP_N, which maintains only the top N rows without sorting the entire dataset."
    ),
]


def run_quiz(questions: list[tuple], count: int | None = None):
    """Run the interactive quiz."""
    pool = list(questions)
    random.shuffle(pool)
    if count is not None:
        pool = pool[:count]

    total = len(pool)
    correct = 0
    wrong_topics: list[tuple[int, str, str]] = []  # (part, topic, explanation)

    print(f"\n{'='*60}")
    print(f"  DuckDB Internals MCQ — {total} questions")
    print(f"{'='*60}\n")

    for i, (part, topic, question, choices, answer_idx, explanation) in enumerate(pool, 1):
        print(f"[Q{i}/{total}]  Part {part} | {topic}")
        print(f"  {question}\n")
        for c in choices:
            print(f"    {c}")

        while True:
            user = input("\n  Your answer (A/B/C/D): ").strip().upper()
            if user in ("A", "B", "C", "D"):
                break
            print("  Please enter A, B, C, or D.")

        user_idx = "ABCD".index(user)
        if user_idx == answer_idx:
            correct += 1
            print(f"  ✓ Correct!")
        else:
            print(f"  ✗ Wrong — correct answer: {'ABCD'[answer_idx]}")
            wrong_topics.append((part, topic, explanation))
        print(f"  → {explanation}")
        print(f"\n{'-'*60}\n")

    # ── Results ──
    pct = (correct / total) * 100 if total else 0
    print(f"{'='*60}")
    print(f"  SCORE: {correct}/{total} ({pct:.0f}%)")
    print(f"{'='*60}\n")

    if wrong_topics:
        print("  Areas to review:\n")
        for part, topic, expl in wrong_topics:
            print(f"    • Part {part} — {topic}")
        print()

        # Per-part breakdown
        part_wrong: dict[int, int] = {}
        part_total: dict[int, int] = {}
        for p, _, _, _, _, _ in pool:
            part_total[p] = part_total.get(p, 0) + 1
        for p, _, _ in wrong_topics:
            part_wrong[p] = part_wrong.get(p, 0) + 1

        print("  Per-part accuracy:")
        for p in sorted(part_total):
            w = part_wrong.get(p, 0)
            t = part_total[p]
            c = t - w
            print(f"    Part {p}: {c}/{t} ({(c/t)*100:.0f}%)")
        print()
    else:
        print("  Perfect score! 🎯\n")


def main():
    args = sys.argv[1:]
    part_filter = None
    count = None

    # Parse args
    if "--help" in args or "-h" in args:
        print(__doc__)
        sys.exit(0)

    i = 0
    while i < len(args):
        if args[i] == "--part" and i + 1 < len(args):
            part_filter = int(args[i + 1])
            i += 2
        else:
            try:
                count = int(args[i])
            except ValueError:
                print(f"Unknown argument: {args[i]}")
                sys.exit(1)
            i += 1

    pool = QUESTIONS
    if part_filter:
        pool = [q for q in pool if q[0] == part_filter]
        if not pool:
            print(f"No questions for Part {part_filter}")
            sys.exit(1)
        print(f"Filtering to Part {part_filter} ({len(pool)} questions)")

    if count and count > len(pool):
        count = len(pool)

    run_quiz(pool, count)


if __name__ == "__main__":
    main()
