"""
Part 1 - Demo 03: Catalog Serialization
=========================================
The Catalog is DuckDB's data dictionary. It stores all schemas, tables,
views, sequences, etc. During checkpoint, the catalog is serialized into
a Meta Block chain.

Serialization format (BinarySerializer):
- Each property starts with a 2-byte field ID
- Strings: 1-byte length (if < 255) then UTF-8 bytes
- Lists: 1-byte count, then each element
- Objects end with 0xFFFF marker
- Nullable pointers: 1-byte (0x00=null, 0x01=non-null) then value

This script reads the raw catalog bytes from a DuckDB file and
decodes them manually to show exactly how the binary format works.
"""
import duckdb
import struct
import os
import tempfile


FILE_HEADER_SIZE = 4096
BLOCK_SIZE = 262144
DATA_START_OFFSET = 3 * FILE_HEADER_SIZE
CHECKSUM_SIZE = 8
METADATA_BLOCK_COUNT = 64
INVALID_BLOCK = 0xFFFFFFFFFFFFFFFF

# CatalogType enum values from DuckDB source
CATALOG_TYPES = {
    0: "INVALID",
    1: "TABLE_ENTRY",
    2: "SCHEMA_ENTRY",
    3: "VIEW_ENTRY",
    4: "INDEX_ENTRY",
    5: "PREPARED_STATEMENT",
    6: "SEQUENCE_ENTRY",
    7: "COLLATION_ENTRY",
    8: "TYPE_ENTRY",
    9: "DATABASE_ENTRY",
    10: "TABLE_FUNCTION_ENTRY",
    11: "SCALAR_FUNCTION_ENTRY",
    12: "AGGREGATE_FUNCTION_ENTRY",
    13: "PRAGMA_FUNCTION_ENTRY",
    14: "COPY_FUNCTION_ENTRY",
    15: "MACRO_ENTRY",
    16: "TABLE_MACRO_ENTRY",
    17: "SECRET_ENTRY",
    18: "DEPENDENCY_ENTRY",
    19: "SECRET_TYPE_ENTRY",
    20: "SECRET_FUNCTION_ENTRY",
}


def meta_block_size() -> int:
    return ((BLOCK_SIZE - CHECKSUM_SIZE) // METADATA_BLOCK_COUNT // 8) * 8


def decode_meta_block_pointer(raw: int) -> tuple:
    if raw == INVALID_BLOCK:
        return (-1, -1)
    return (raw & 0x00FFFFFFFFFFFFFF, (raw >> 56) & 0xFF)


def file_offset_of_meta_block(block_id: int, index: int) -> int:
    return DATA_START_OFFSET + block_id * BLOCK_SIZE + CHECKSUM_SIZE + index * meta_block_size()


def read_catalog_bytes(filepath: str) -> bytes:
    """Read the full catalog meta block chain as a contiguous byte stream."""
    # Get active header
    with open(filepath, "rb") as f:
        f.seek(FILE_HEADER_SIZE)
        h0 = f.read(FILE_HEADER_SIZE)
        h1 = f.read(FILE_HEADER_SIZE)

    iter0 = struct.unpack_from("<Q", h0, 8)[0]
    iter1 = struct.unpack_from("<Q", h1, 8)[0]
    active = h0 if iter0 >= iter1 else h1
    meta_ptr = struct.unpack_from("<Q", active, 16)[0]
    block_id, index = decode_meta_block_pointer(meta_ptr)

    # Walk chain, concatenate content (skip 8B next-pointer per meta block)
    mbs = meta_block_size()
    content_size = mbs - 8
    result = bytearray()

    with open(filepath, "rb") as f:
        while block_id != -1:
            offset = file_offset_of_meta_block(block_id, index)
            f.seek(offset)
            data = f.read(mbs)
            next_ptr = struct.unpack_from("<Q", data, 0)[0]
            result.extend(data[8:])  # content after the next-pointer
            block_id, index = decode_meta_block_pointer(next_ptr)

    return bytes(result)


class CatalogDecoder:
    """Minimal binary deserializer matching DuckDB's BinarySerializer format."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read_uint8(self) -> int:
        val = self.data[self.pos]
        self.pos += 1
        return val

    def read_uint16(self) -> int:
        val = struct.unpack_from("<H", self.data, self.pos)[0]
        self.pos += 2
        return val

    def read_uint32(self) -> int:
        val = struct.unpack_from("<I", self.data, self.pos)[0]
        self.pos += 4
        return val

    def read_uint64(self) -> int:
        val = struct.unpack_from("<Q", self.data, self.pos)[0]
        self.pos += 8
        return val

    def read_string(self) -> str:
        length = self.read_uint8()
        if length == 0xFF:
            length = self.read_uint32()
        s = self.data[self.pos:self.pos + length].decode("utf-8", errors="replace")
        self.pos += length
        return s

    def read_field_id(self) -> int:
        return self.read_uint16()

    def peek_uint16(self) -> int:
        return struct.unpack_from("<H", self.data, self.pos)[0]

    def skip_to_next_entry(self):
        """
        Scan forward to find the next catalog entry boundary.
        Each entry starts with field_id=99 (bytes 0x63 0x00) followed by
        a valid CatalogType byte (1-20). We scan for this 3-byte pattern.
        If we hit end-of-data, we stop.
        """
        # Move past current entry's first bytes to avoid re-matching
        self.pos += 1
        while self.pos < len(self.data) - 2:
            # Look for field_id = 99 (0x0063 LE) followed by valid type
            if self.data[self.pos] == 0x63 and self.data[self.pos + 1] == 0x00:
                cat_type = self.data[self.pos + 2]
                if 1 <= cat_type <= 20:
                    return True
            self.pos += 1
        return False


def decode_catalog(data: bytes):
    """Decode the catalog entry list at a high level."""
    dec = CatalogDecoder(data)

    # Top-level: field_id=100 ("catalog_entries"), then list length
    field_id = dec.read_field_id()
    assert field_id == 100, f"Expected field 100, got {field_id}"
    list_len = dec.read_uint8()
    print(f"  Catalog entries list: field_id={field_id}, count={list_len}")

    entries = []
    for i in range(list_len):
        entry_start = dec.pos
        if dec.pos >= len(dec.data) - 2:
            break
        # Each entry starts with field_id=99 ("catalog_type") + type byte
        fid = dec.read_field_id()
        if fid == 0xFFFF:  # end of serialization
            break
        if fid != 99:
            break
        cat_type = dec.read_uint8()
        type_name = CATALOG_TYPES.get(cat_type, f"UNKNOWN({cat_type})")

        # Try to extract the name from the CreateInfo serialization
        # All entry types share: field 100 (type), 101 (catalog), 102 (schema)
        # then type-specific fields. We try to read the common CreateInfo fields.
        name = "?"
        try:
            saved_pos = dec.pos
            fid2 = dec.read_field_id()  # 100 = property wrapping the info object
            nullable = dec.read_uint8()  # 0x01 = non-null
            if nullable == 0x01:
                fid_type = dec.read_field_id()   # 100 = "type"
                _ = dec.read_uint8()              # catalog type
                # Next fields vary: 101="catalog" (optional), 102="schema"
                next_fid = dec.read_field_id()
                if next_fid == 101:               # catalog name
                    _ = dec.read_string()
                    next_fid = dec.read_field_id()
                if next_fid == 102:               # schema name
                    schema_name = dec.read_string()
                    if cat_type == 2:  # SCHEMA_ENTRY: schema IS the name
                        name = schema_name
                    else:
                        # For other types, read more to find the actual object name
                        # e.g. field 200="table", field 200="sequence_name", etc.
                        pass
            dec.pos = saved_pos  # restore so skip works from same point
        except (IndexError, struct.error):
            dec.pos = saved_pos

        entries.append({
            "index": i,
            "type": type_name,
            "type_id": cat_type,
            "name": name,
            "offset": entry_start,
        })

        # Skip to the start of the next entry
        if i < list_len - 1:
            if not dec.skip_to_next_entry():
                break

    return entries


def main():
    print("=" * 70)
    print("CATALOG SERIALIZATION DEMO")
    print("=" * 70)

    db_path = os.path.join(tempfile.gettempdir(), "part1_demo_catalog.duckdb")
    if os.path.exists(db_path):
        os.remove(db_path)

    con = duckdb.connect(db_path)
    con.execute("CREATE SCHEMA myschema")
    con.execute("CREATE TABLE t1 (id INTEGER, name VARCHAR)")
    con.execute("CREATE TABLE myschema.t2 (x DOUBLE, y DOUBLE)")
    con.execute("CREATE SEQUENCE myseq START 1")
    con.execute("INSERT INTO t1 VALUES (1, 'test')")
    con.execute("CHECKPOINT")
    con.close()

    # Read raw catalog bytes
    raw = read_catalog_bytes(db_path)
    print(f"\n  Raw catalog bytes: {len(raw):,} bytes")
    print(f"  First 64 bytes (hex):")
    for offset in range(0, min(64, len(raw)), 16):
        hex_part = " ".join(f"{b:02x}" for b in raw[offset:offset + 16])
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in raw[offset:offset + 16])
        print(f"    {offset:04x}: {hex_part:<48s} |{ascii_part}|")

    # Decode catalog entries
    print(f"\n--- Decoded Catalog Entries ---")
    entries = decode_catalog(raw)
    for e in entries:
        name_str = f" ({e['name']})" if e["name"] != "?" else ""
        print(f"  [{e['index']}] {e['type']}{name_str} at byte offset {e['offset']}")

    # Verify with DuckDB's own catalog query
    print(f"\n--- Verification via DuckDB SQL ---")
    con = duckdb.connect(db_path, read_only=True)
    schemas = con.execute("SELECT schema_name FROM information_schema.schemata ORDER BY schema_name").fetchall()
    tables = con.execute("SELECT table_schema, table_name FROM information_schema.tables ORDER BY table_schema, table_name").fetchall()
    sequences = con.execute("SELECT sequence_name FROM duckdb_sequences()").fetchall()
    con.close()

    print(f"  Schemas:   {[s[0] for s in schemas]}")
    print(f"  Tables:    {[f'{t[0]}.{t[1]}' for t in tables]}")
    print(f"  Sequences: {[s[0] for s in sequences]}")

    # Show the serialization format breakdown
    print(f"\n--- Binary Format Breakdown ---")
    print(f"  Field ID:     2 bytes (little-endian uint16)")
    print(f"  String:       1 byte length + N bytes UTF-8 (or 0xFF + 4-byte length)")
    print(f"  List:         1 byte count + N elements")
    print(f"  Object end:   0xFFFF marker")
    print(f"  Nullable:     1 byte (0x00=null, 0x01=present)")
    print(f"  CatalogType:  1 byte enum (2=SCHEMA, 1=TABLE, 6=SEQUENCE...)")


if __name__ == "__main__":
    main()
