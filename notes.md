# DuckDB Internals - Table Storage Format (Notes)

Based on: "DuckDB Internals - Part 2: Table Storage Format" (DuckDB v1.3.1)

---

## The File Structure

When DuckDB opens a file, it reads a chain of pointers:

```
Header -> Catalog -> table_pointer -> RowGroupPointers -> DataPointers -> Data Blocks
```

### Header
- First bytes of the .duckdb file
- Contains magic bytes, version info ("v1.5.1"), and a pointer to the Catalog
- It's the entry point — without it, DuckDB can't find anything

---

## Full Catalog Hierarchy

The catalog is the **data dictionary** — it stores what exists in the database, not the actual data.

```
AttachedDatabase   (one .duckdb file)
  └── Catalog      (the data dictionary)
        └── Schema (like a "database" in MySQL, default is "main")
              └── DuckTableEntry  (one per table)
                    └── DataTable  (the actual data structure)
```

- **AttachedDatabase** corresponds to a single database file
- **Catalog** manages all CatalogEntry objects in memory
- **Schema** groups tables, indexes, functions (similar to a MySQL database)
- **DuckTableEntry** is the catalog entry for a table; its key member is a pointer to **DataTable**

For a table, the catalog stores:
- Table name, schema
- Column definitions (names + types)
- Constraints
- `table_pointer` -> points to where the actual row data lives
- `total_rows`

Analogy: the table of contents in a book. It doesn't contain the chapters, just tells you what chapters exist and where to find them.

---

## The 4-Layer Storage Hierarchy

```
Table
  +-- Row Groups          (horizontal split of rows, ~122,880 rows each)
        +-- Column Data   (vertical split, one per column + one validity per column)
              +-- Segments (one 256-KB block-sized chunk of one column)
```

### Layer 1: Table
- Represented as `DuckTableEntry` -> contains pointer to `DataTable`
- `DataTable` contains a `RowGroupCollection`
- `RowGroupCollection` uses a `RowGroupSegmentTree` to manage row groups

### Layer 2: Row Groups
- Table is split horizontally into chunks of **up to 122,880 rows** (120 x 1024)
- Last row group is often smaller (e.g., 54,240 rows for a 300K row table)
- Managed by a `RowGroupSegmentTree` (sorted array + binary search)
- Supports **lazy loading** -- row group metadata is loaded from disk on demand
- Why 122,880? Balance between memory usage during scans and manageable chunk size

### Layer 3: Column Data

Each row group is split vertically -- one `ColumnData` per column.

**ColumnData subclass hierarchy:**
- `ColumnData` (base class)
  - `StandardColumnData` -- the normal case. **Contains** a `ValidityColumnData` inside it
  - `ValidityColumnData` -- tracks NULLs as a bitmap, has its own separate segments
  - `ListColumnData` -- for LIST/ARRAY types

So a table with 5 columns has 10 ColumnData objects per row group (5 StandardColumnData + 5 embedded ValidityColumnData).

The validity column is not just metadata -- it has its own Column Data and Column Segments, just like a real column.

### Layer 4: Column Segments
- Each ColumnData is split into segments that fit in 256-KB blocks
- Number of segments depends on data type size:
  - INTEGER (4B): 262,144 / 4 = 65,536 rows per segment
  - DOUBLE (8B): 262,144 / 8 = 32,768 rows per segment
  - VARCHAR (variable): depends on string length + compression
- Managed by a `ColumnSegmentTree` (sorted array + binary search, NO lazy loading)
- Each segment has a `DataPointer` with: row_start, tuple_count, block_pointer, compression_type, statistics, segment_state

---

## Why 256 KB Per Block?

It's a design tradeoff:
- **Too small** (4 KB like Postgres): too many blocks, too many I/O operations
- **Too large** (64 MB): wastes space, loads too much for small queries
- **256 KB**: fits in CPU cache, aligns with OS read-ahead and SSD pages, good for columnar scans

| System | Block/Page Size | Design |
|--------|----------------|--------|
| DuckDB | 256 KB | Columnar analytics |
| Parquet | ~1 MB | Columnar files |
| PostgreSQL | 8 KB | Row-oriented OLTP |
| SQLite | 4 KB | Embedded row-oriented |

---

## Segment Trees (Binary Search)

Both horizontal splits use a "Segment Tree" -- actually a **sorted array** with binary search.

### SegmentBase<T>

Both `RowGroup` and `ColumnSegment` inherit from `SegmentBase<T>`, which has two key fields:
- `start`: The starting Row ID of the segment
- `count`: The number of rows in the segment

### Template-based lazy loading

Lazy loading is controlled by a **template parameter** `SUPPORTS_LAZY_LOADING`:

```cpp
template <class T, bool SUPPORTS_LAZY_LOADING = false>
class SegmentTree { ... };

// RowGroupSegmentTree: lazy loading ON -- implements LoadSegment()
class RowGroupSegmentTree : public SegmentTree<RowGroup, true> { ... };

// ColumnSegmentTree: lazy loading OFF -- all metadata loaded on init
class ColumnSegmentTree : public SegmentTree<ColumnSegment> {};
```

When `SUPPORTS_LAZY_LOADING = true`, the tree calls `LoadSegment()` on demand during binary search. When false, all nodes must be present at initialization (loaded via `ColumnData::Deserialize() -> InitializeColumn() -> AppendSegment()`).

### Binary search code (TryGetSegmentIndex)

```cpp
bool TryGetSegmentIndex(SegmentLock &l, idx_t row_number, idx_t &result) {
    // In lazy loading mode, loads SegmentNodes until row_number is covered.
    idx_t lower = 0;
    idx_t upper = nodes.size() - 1;
    while (lower <= upper) {
        idx_t index = (lower + upper) / 2;
        auto &entry = nodes[index];
        if (row_number < entry.row_start) {
            upper = index - 1;
        } else if (row_number >= entry.row_start + entry.node->count) {
            lower = index + 1;
        } else {
            result = index;
            return true;
        }
    }
    return false;
}
```

### Finding row 200,000 in a 300K table:

**Step 1: RowGroupSegmentTree** -- which row group?
```
[RG0: 0-122,879] [RG1: 122,880-245,759] [RG2: 245,760-299,999]
Binary search -> RG1
```

**Step 2: ColumnSegmentTree** -- which block on disk?
```
[Seg0: 122,880-160,767 -> Block 4] [Seg1: 160,768-198,655 -> Block 5]
[Seg2: 198,656-236,543 -> Block 6] [Seg3: 236,544-245,759 -> Block 8]
Binary search -> Seg2 -> Block 6
```

Two binary searches: row number -> exact bytes on disk.

### Key difference:

| | RowGroupSegmentTree | ColumnSegmentTree |
|--|--|--|
| Lazy loading | Yes (load on demand) | No (load all at init) |
| Why | Could have 8,000+ row groups | Only 4-5 segments max |
| Scope | Whole table | One column, one row group |

### Why both levels?
- ColumnSegmentTree is **per RowGroup, per column**
- You need the RowGroupSegmentTree first to know **which** ColumnSegmentTree to look in
- One RowGroup search gives access to ALL columns for that row range
- Lazy loading works at the RowGroup level -- load one row group's metadata at a time

---

## Validity Segments (NULL Tracking)

Every column has a companion **validity segment** -- a bitmap (1 bit per row):
- `1` = has value
- `0` = NULL

### Three cases:

| Situation | block_id | Storage cost |
|-----------|----------|-------------|
| Zero NULLs (all 1s) | -1 (CONSTANT) | **0 bytes** |
| All NULLs (all 0s) | -1 (CONSTANT) | **0 bytes** |
| Some NULLs (mixed) | real block | **1 bit per row** |

`block_id = -1` means `INVALID_BLOCK` -- no block exists on disk. DuckDB just remembers "all valid" or "all null" as a statistic in the metadata.

This also applies to any column where all values are identical (e.g., all rows = 42).

---

## Compression

DuckDB picks the best compression **per segment** during checkpoint.

| Type | When used | Example |
|------|-----------|---------|
| Constant | All values identical | All NULLs, all 42, all-valid bitmap |
| BitPacking | Small integers, booleans | id (1,2,3...), active (true/false) |
| Dictionary | Few distinct strings | Low-cardinality VARCHAR |
| RLE (Run-Length) | Many consecutive repeats | Same value for 1000 rows |
| FSST | General string compression | Variable-length strings |
| ALP/ALPRD | Floating point | Random doubles |
| Uncompressed | Nothing works well | Already random/incompressible |

---

## Block Sharing (Partial Blocks)

From `PartialBlockManager`:
- Segment size **> 80% of 256 KB** -> gets its **own block**
- Segment size **<= 80% of 256 KB** -> packed into a **shared block** with other small segments

Example: 5 small leftover segments from different columns packed into Block 16:
```
Block 16 (256 KB):
  [repeated_int 2KB] [low_card 10KB] [monotonic 5KB] [sequential 3KB] [random 40KB] [empty...]
```

Without sharing: 5 blocks x 256 KB = 1.25 MB wasted.
With sharing: 1 block = 256 KB total.

The `offset` field in the DataPointer tells DuckDB where inside a shared block each segment starts.

---

## The Checkpoint Process (Ctrl+S)

Checkpoint = saving everything from memory to the file. Data flows **bottom-up** (lower levels return pointers to upper levels).

### Two MetadataWriter Instances

During checkpoint, DuckDB creates two separate `MetadataWriter` objects:
- **`metadata_writer`** -- writes catalog entries (table name, columns, table_pointer)
- **`table_metadata_writer`** -- writes table structural metadata (row groups, column data, segments)

This distinction is important and a common source of confusion. Both write to meta block lists, but to different ones.

```cpp
void SingleFileCheckpointWriter::CreateCheckpoint() {
    metadata_writer = make_uniq<MetadataWriter>(metadata_manager);
    table_metadata_writer = make_uniq<MetadataWriter>(metadata_manager);
    // ...
}
```

### Full Checkpoint Call Stack

```
SingleFileCheckpointWriter::WriteTable
+-- TableDataWriter::WriteTableData
|   +-- DataTable::Checkpoint
|       +-- RowGroupCollection::Checkpoint
|       |   +-- CheckpointTask::ExecuteTask
|       |   |   +-- RowGroup::WriteToDisk
|       |   |       +-- StandardColumnData::Checkpoint
|       |   |           +-- ColumnDataCheckpointer::WriteToDisk   <-- Phase 1
|       |   |               +-- DropSegments (mark old blocks for free list)
|       |   |               +-- ScanSegments (read in 2048-row chunks, apply updates)
|       |   |               +-- FinalizeCompress (flush last segment)
|       |   +-- RowGroup::Checkpoint                              <-- Phase 2
|       +-- SingleFileTableDataWriter::FinalizeTable              <-- Phase 3
+-- PartialBlockManager::FlushPartialBlocks                       <-- Phase 4
```

### Checkpoint State Classes (Bottom-Up Data Flow)

To pass serialization results from bottom to top, DuckDB uses state classes:

```
CollectionCheckpointState          (whole table)
  +-- RowGroupWriteData[]          (one per row group)
        +-- ColumnCheckpointState[]  (one per column)
              +-- DataPointer[]      (one per segment)
```

- **ColumnCheckpointState** collects `DataPointer` objects for one column's segments
- **RowGroupWriteData** collects `ColumnCheckpointState` for all columns in a row group
- **CollectionCheckpointState** collects `RowGroupWriteData` for all row groups

### Phase 1: WriteToDisk (ColumnDataCheckpointer)

Entry point: `ColumnDataCheckpointer::WriteToDisk`

**Step 1 -- DropSegments:** Mark all data blocks of old column segments as modified. They get added to the free list for reuse.

**Step 2 -- Detect compression:** Select the best compression algorithm per segment.

**Step 3 -- ScanSegments:** Iterate through existing segments, reading in **chunks of 2048 rows**. During scan, committed updates are applied via `UpdateSegment::FetchCommittedRange`. Data is appended to new column segments. When a segment fills up, a new one is allocated with a temporary 256-KB in-memory block.

**Step 4 -- Finalize:** Flush the last segment.

```cpp
void ColumnDataCheckpointer::WriteToDisk() {
    DropSegments();           // 1. Free old blocks
    // ... detect compression  // 2. Pick algorithm
    ScanSegments(callback);   // 3. Read chunks, apply updates, compress
    function->compress_finalize(); // 4. Flush last segment
}
```

### FlushSegmentInternal (the core of Phase 1)

When a segment is full or at the end, `ColumnCheckpointState::FlushSegmentInternal` runs:

1. **Merge statistics** into the parent Column Data's global stats
2. **Constant detection:** If all values are identical -> `block_id = INVALID_BLOCK`, store only stats (no data block). This covers:
   - Validity column that is all NULL or all not-NULL
   - Numeric column where every row has the same value
3. **For non-constant segments, allocate block space:**
   - Size > 80% of 256 KB -> gets its **own** 256-KB block
   - Size <= 80% -> packed into an existing partial block (or a new one)
4. **Flush or register:** Full blocks flush to file immediately. Partial blocks are registered with `PartialBlockManager` and flushed later in `FlushPartialBlocks`.
5. **Construct DataPointer** with: row_start, tuple_count, block_pointer, compression_type, statistics, segment_state

### Phase 2: RowGroup::Checkpoint

For each row group:
1. **Merge** all column stats into the table's global statistics
2. For each column: get a **MetaBlockPointer** from `table_metadata_writer`, add it to `RowGroupPointer.data_pointers`, then serialize the column's `DataPointer` array into the meta block list
3. Serialize **version info** (deleted row tracking) into a separate meta block list, store pointers in `RowGroupPointer.deletes_pointers`
4. Return the `RowGroupPointer`

### Column Data metadata structure (PersistentColumnData)

Each column's metadata is serialized as:
```
PersistentColumnData:
  +-- data_pointers[]     (one DataPointer per segment)
  +-- validity            (another PersistentColumnData for the validity column)
  +-- child_columns[]     (for LIST/ARRAY types)
```

### DataPointer serialization fields

```cpp
void DataPointer::Serialize(Serializer &serializer) const {
    serializer.WritePropertyWithDefault<uint64_t>(100, "row_start", row_start);
    serializer.WritePropertyWithDefault<uint64_t>(101, "tuple_count", tuple_count);
    serializer.WriteProperty<BlockPointer>(102, "block_pointer", block_pointer);
    serializer.WriteProperty<CompressionType>(103, "compression_type", compression_type);
    serializer.WriteProperty<BaseStatistics>(104, "statistics", statistics);
    serializer.WritePropertyWithDefault<unique_ptr<ColumnSegmentState>>(105, "segment_state", segment_state);
}
```

### RowGroupPointer serialization fields

```cpp
void RowGroup::Serialize(RowGroupPointer &pointer, Serializer &serializer) {
    serializer.WriteProperty(100, "row_start", pointer.row_start);
    serializer.WriteProperty(101, "tuple_count", pointer.tuple_count);
    serializer.WriteProperty(102, "data_pointers", pointer.data_pointers);
    serializer.WriteProperty(103, "delete_pointers", pointer.deletes_pointers);
}
```

### Phase 3: FinalizeTable

Entry point: `SingleFileTableDataWriter::FinalizeTable`

1. Get current **MetaBlockPointer** from `table_metadata_writer` -> becomes the `table_pointer`
2. Serialize **global table statistics** into `table_metadata_writer`'s meta block list
3. Serialize **row group count + all RowGroupPointers** into `table_metadata_writer`'s meta block list
4. Write `table_pointer`, `total_rows`, `index_pointers`, `index_storage_infos` into `metadata_writer`'s meta block list (the Catalog)

### Phase 4: Write Catalog (TableCatalogEntry)

The TableCatalogEntry is written in a **distributed** manner across multiple functions:

1. **Catalog type** (`TABLE_ENTRY`) -- from `CheckpointWriter::WriteEntry`
2. **DuckTableEntry** serialization -- from `SingleFileCheckpointWriter::WriteTable`:
   - Common CatalogEntry properties (schema name)
   - Table-specific info: table name, column definitions, constraints (via `CreateTableInfo::Serialize`)
3. **table_pointer + total_rows + index info** -- from `FinalizeTable` (written after all row group metadata is done)

```cpp
// Step 2: CreateTableInfo::Serialize
serializer.WritePropertyWithDefault<string>(200, "table", table);
serializer.WriteProperty<ColumnList>(201, "columns", columns);
serializer.WritePropertyWithDefault<vector<unique_ptr<Constraint>>>(202, "constraints", constraints);

// Step 3: FinalizeTable
serializer.WriteProperty(101, "table_pointer", pointer);
serializer.WriteProperty(102, "total_rows", total_rows);
serializer.WriteProperty(103, "index_pointers", compat_block_pointers);
serializer.WritePropertyWithDefault(104, "index_storage_infos", index_storage_infos);
```

### Reading back (top-down):
```
Header -> Catalog -> table_pointer -> RowGroupPointers -> Column metadata -> DataPointers -> Blocks
```

---

## 4 Storage Locations on Disk

| Location | What | Managed by |
|----------|------|-----------|
| Catalog meta blocks | Table name, columns, table_pointer | metadata_writer |
| Table meta blocks | RowGroupPointers, Column metadata, stats | table_metadata_writer |
| Version info blocks | Deleted row tracking (per row group) | Separate meta block list |
| Data blocks (256 KB) | Actual column data | PartialBlockManager |

---

## Version Info and Deletes

- Each RowGroup has **version info** tracking deleted rows
- Stored in a separate meta block list
- After DELETE, rows are marked as deleted but storage may not shrink immediately
- `VACUUM` reclaims space by rewriting data without deleted rows
- Updates = DELETE old value + INSERT new value internally

---

## DDL vs DML

**DDL (Data Definition Language):** defines structure
```sql
CREATE TABLE, ALTER TABLE, DROP TABLE, CREATE INDEX
```
Writes to the **catalog metadata**.

**DML (Data Manipulation Language):** changes data
```sql
INSERT, UPDATE, DELETE, SELECT
```
Writes to **row groups, segments, data blocks, version info**.

---

## Query Processing Pipeline

```
SQL text
  -> Parser      (text -> syntax tree)
  -> Binder      (resolve names, check types, uses Catalog)
  -> Planner     (logical plan: SCAN -> FILTER -> PROJECT)
  -> Optimizer   (make it faster, use stats to skip blocks)
  -> Executor    (read blocks, decompress, return results)
```

The storage format (this article) is what the **executor reads from**.
The planner/optimizer are covered in Parts 3-4 of the article series.
