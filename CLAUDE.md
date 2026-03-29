# DuckDB Storage Internals

Educational repository teaching DuckDB's internal architecture through interactive Python demonstrations. Based on the Alibaba article series (DuckDB v1.3.1).

## Source Articles

- [Part 1: File Format Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-1-file-format-overview_602511)
- [Part 2: Table Storage Format](https://www.alibabacloud.com/blog/duckdb-internals---part-2-table-storage-format_602657)
- [Part 3: Execution Layer Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-3-execution-layer-overview_602660)

## Project Structure

```
part1_file_format/       # Binary file structure (5 scripts)
part2_table_storage/     # Storage hierarchy & checkpoint (7 scripts)
part3_execution_layer/   # Query execution & optimization (5 scripts)
notes.md                 # Comprehensive technical reference (~18KB)
demo.duckdb              # Sample database for inspection
```

## Tech Stack

- Python 3.10
- DuckDB v1.5.1
- Virtual env: `.venv/`

## Running Scripts

```bash
python part1_file_format/01_header_blocks.py
python part2_table_storage/01_four_layer_hierarchy.py
python part3_execution_layer/01_query_pipeline_overview.py
```

Scripts are standalone and mostly use in-memory databases (`:memory:`). Some Part 1/2 scripts operate on `demo.duckdb`.

## Code Conventions

- Scripts are educational demos — heavy use of print statements and docstrings explaining concepts
- Python implementations mirror DuckDB's C++ code structure (same class names, same flow)
- Each script is self-contained with its own imports and setup
- Progressive complexity: Part 1 (file format) -> Part 2 (storage) -> Part 3 (execution)
- Numbered scripts within each part should be read/run in order

## Key Concepts Covered

- **Part 1:** Header blocks, meta-block chains, catalog serialization, free list, full file format
- **Part 2:** 4-layer hierarchy (Table -> RowGroup -> Column -> Segment), segment trees, compression (Constant/BitPacking/Dictionary/RLE/FSST/ALP), checkpoint write process, version info & deletes
- **Part 3:** Query pipeline (Parser -> Transformer -> Binder -> Planner -> Optimizer -> Physical Plan -> Executor), logical vs physical plans, optimizer transformations, pipeline execution model
