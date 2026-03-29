# DuckDB Internals - Interactive Learning

Hands-on Python demos, exercises, and quizzes to learn DuckDB's internal architecture from the ground up. Based on the Alibaba article series (DuckDB v1.3.1):

- [Part 1: File Format Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-1-file-format-overview_602511)
- [Part 2: Table Storage Format](https://www.alibabacloud.com/blog/duckdb-internals---part-2-table-storage-format_602657)
- [Part 3: Execution Layer Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-3-execution-layer-overview_602660)

## Prerequisites

```bash
pip install duckdb
```

## Project Structure

```
duckdb-storage-internals/
├── part1_file_format/           # 5 scripts - binary file structure
├── part2_table_storage/         # 7 scripts - storage hierarchy & checkpoint
├── part3_execution_layer/       # 5 scripts - query execution & optimization
├── exercise_part1_file_format.py    # Hands-on exercise (fill-in-the-blank)
├── exercise_part2_table_storage.py  # Hands-on exercise (fill-in-the-blank)
├── exercise_part3_execution_layer.py# Hands-on exercise (fill-in-the-blank)
├── mcq_all_parts.py             # 42-question interactive quiz
├── notes.md                     # Comprehensive technical reference
└── README.md
```

## Demo Scripts

### Part 1: File Format

| # | Script | Topics |
|---|--------|--------|
| 01 | `01_header_blocks.py` | Magic bytes, header rotation, active header detection |
| 02 | `02_meta_blocks.py` | Meta block math (64 per block, 4088B each), chain traversal |
| 03 | `03_catalog_serialization.py` | Binary serialization format, field IDs, entry decoding |
| 04 | `04_free_list.py` | Block reuse, free list format, VACUUM effects |
| 05 | `05_full_file_format_inspection.py` | Complete file layout, visual block map |

```bash
python part1_file_format/01_header_blocks.py
```

### Part 2: Table Storage

| # | Script | Topics |
|---|--------|--------|
| 01 | `01_four_layer_hierarchy.py` | Table -> Row Group -> Column Data -> Column Segment |
| 02 | `02_segment_tree_simulation.py` | Binary search, lazy loading, 1B row benchmark |
| 03 | `03_column_storage_and_compression.py` | Compression types, constant segments, partial blocks |
| 04 | `04_checkpoint_write_process.py` | Full checkpoint simulation (WriteToDisk -> FinalizeTable) |
| 05 | `05_version_info_and_deletes.py` | DELETE as version info, UPDATE = DELETE + INSERT, VACUUM |
| 06 | `06_inspect_real_file.py` | Interactive inspector for any .duckdb file |
| 07 | `07_full_storage_flow_test.py` | End-to-end integration covering all concepts |

```bash
python part2_table_storage/01_four_layer_hierarchy.py
```

### Part 3: Execution Layer

| # | Script | Topics |
|---|--------|--------|
| 01 | `01_query_pipeline_overview.py` | 7-stage pipeline: Parser -> ... -> Executor |
| 02 | `02_logical_vs_physical_plan.py` | HASH_JOIN vs NESTED_LOOP_JOIN, TOP_N, SEMI_JOIN |
| 03 | `03_optimizer_effects.py` | Filter pushdown, projection pushdown, constant folding |
| 04 | `04_pipeline_execution.py` | Pipeline breakers, Events, Tasks, parallelism |
| 05 | `05_full_execution_trace.py` | Complete trace from SQL text to query result |

```bash
python part3_execution_layer/01_query_pipeline_overview.py
```

## Exercises

Fill-in-the-blank Python exercises with automated PASS/FAIL checking:

```bash
python exercise_part1_file_format.py      # Parse real .duckdb files from scratch
python exercise_part2_table_storage.py    # Build segment trees, checkpoint logic, block allocation
python exercise_part3_execution_layer.py  # Map operators, split pipelines, simulate scheduling
```

## MCQ Quiz

42 questions covering all 3 parts, shuffled each run:

```bash
python mcq_all_parts.py             # All 42 questions
python mcq_all_parts.py 20          # Random subset of 20
python mcq_all_parts.py --part 1    # Only Part 1 (file format)
python mcq_all_parts.py --part 2    # Only Part 2 (table storage)
python mcq_all_parts.py --part 3    # Only Part 3 (execution layer)
```

Tracks score per part and highlights weak areas at the end.

## Key Concepts Map

```
Article Concept              Demo Script          Exercise
------------------------------------------------------------
Header blocks & rotation     Part 1 / 01          Ex 1 - #2, #3
Meta block chains            Part 1 / 02          Ex 1 - #4, #5
Catalog serialization        Part 1 / 03          Ex 1 - #5
Free list                    Part 1 / 04          -
4-layer hierarchy            Part 2 / 01          Ex 2 - #1
Segment tree binary search   Part 2 / 02          Ex 2 - #2
Compression & constants      Part 2 / 03          Ex 2 - #4
Checkpoint write process     Part 2 / 04          Ex 2 - #5
Version info & deletes       Part 2 / 05          -
Block allocation (80%)       Part 2 / 03, 04      Ex 2 - #3
Query pipeline stages        Part 3 / 01          Ex 3 - #1
Logical vs physical plans    Part 3 / 02          Ex 3 - #2
Optimizer transformations    Part 3 / 03          Ex 3 - #5
Pipeline breakers & events   Part 3 / 04          Ex 3 - #3, #4
Task scheduling              Part 3 / 04          Ex 3 - #7
```
