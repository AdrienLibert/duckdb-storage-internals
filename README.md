# DuckDB Internals - Interactive Demos

Based on the Alibaba article series on DuckDB internals (v1.3.1):

- [Part 1: File Format Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-1-file-format-overview_602511)
- [Part 2: Table Storage Format](https://www.alibabacloud.com/blog/duckdb-internals---part-2-table-storage-format_602657)
- [Part 3: Execution Layer Overview](https://www.alibabacloud.com/blog/duckdb-internals---part-3-execution-layer-overview_602660)

## Prerequisites

```bash
pip install duckdb
```

## Scripts

Run them **in order** for the best learning experience:

### 1. `01_four_layer_hierarchy.py` - The 4-Layer Storage Hierarchy
Creates a real DuckDB table with 300K rows and inspects all 4 layers:
- **Table** (catalog metadata)
- **Row Groups** (horizontal partitioning, ~122K rows each)
- **Column Data** (vertical partitioning per column + validity)
- **Column Segments** (actual 256-KB data blocks)

```bash
python 01_four_layer_hierarchy.py
```

### 2. `02_segment_tree_simulation.py` - Segment Tree (Binary Search)
Pure Python simulation of DuckDB's SegmentTree:
- Binary search for Row IDs (O(log n))
- ColumnSegmentTree (no lazy loading)
- RowGroupSegmentTree (with lazy loading)
- Performance comparison with 1 billion rows

```bash
python 02_segment_tree_simulation.py
```

### 3. `03_column_storage_and_compression.py` - Compression & Blocks
Demonstrates storage-level details:
- Segment sizes by data type (INTEGER vs VARCHAR vs DOUBLE)
- **Constant segments** (all-same values, no block needed)
- Compression types (BitPacking, Dictionary, RLE, FSST)
- **Partial block sharing** (small segments packed together)

```bash
python 03_column_storage_and_compression.py
```

### 4. `04_checkpoint_write_process.py` - Checkpoint Simulation
Full Python simulation of the checkpoint write process:
- Phase 1: `WriteToDisk` (generate DataPointers per segment)
- Phase 2: `RowGroup::Checkpoint` (serialize metadata)
- Phase 3: `FinalizeTable` (serialize RowGroupPointers)
- Phase 4: `FlushPartialBlocks`
- Shows the 4 storage locations from the article

```bash
python 04_checkpoint_write_process.py
```

### 5. `05_version_info_and_deletes.py` - Deletes & Updates
Shows how DuckDB handles modifications:
- Storage before/after deletes
- Updates as delete + insert
- File size changes through operations
- Block reuse and VACUUM

```bash
python 05_version_info_and_deletes.py
```

### 6. `06_inspect_real_file.py` - File Inspector Tool
Interactive tool to inspect any DuckDB file:
- File header, table catalog, row groups, segments
- Compression stats, block usage analysis

```bash
python 06_inspect_real_file.py              # Uses demo.duckdb from script 1
python 06_inspect_real_file.py mydata.duckdb  # Or any DuckDB file
```

## Key Concepts Map

```
Article Concept          -> Demo Script
─────────────────────────────────────────
4-layer hierarchy        -> 01
SegmentTree binary search -> 02
Lazy loading             -> 02
Compression types        -> 03
Constant segments        -> 03
Partial block sharing    -> 03
Checkpoint write process -> 04
DataPointer / metadata   -> 04
Version info / deletes   -> 05
File inspection          -> 06
```
