"""Copy committed source revisions and archive typed Parquet by ingestion date."""

import hashlib
import os
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from psycopg import sql

SOURCE_TABLES = (
    "TB_CLIENTES_CORE", "TB_PRODUCTOS_CAT", "TB_MOV_FINANCIEROS",
    "TB_OBLIGACIONES", "TB_SUCURSALES_RED", "TB_COMISIONES_LOG",
)
ARROW_TYPES = {
    16: pa.bool_(), 20: pa.int64(), 23: pa.int32(), 25: pa.string(),
    1082: pa.date32(), 1083: pa.time64("us"), 1184: pa.timestamp("us", tz="UTC"),
    2950: pa.string(),
}


def arrow_field(column):
    if column.type_code == 1700:
        dtype = pa.decimal128(column.precision, column.scale)
    else:
        dtype = ARROW_TYPES[column.type_code]
    return pa.field(column.name, dtype)


def archive_table(conn, table, revision_low, revision_high, target_dir):
    column_query = sql.SQL("SELECT * FROM origen.{} LIMIT 0").format(sql.Identifier(table))
    original = conn.execute(column_query).description
    schema = pa.schema([arrow_field(c) for c in original] + [
        pa.field("ingestado_en", pa.timestamp("us", tz="UTC")),
        pa.field("sistema_origen", pa.string()), pa.field("lote", pa.string()),
    ])
    query = sql.SQL("""
        SELECT r.*, b.ingestado_en, b.sistema_origen, b.lote::text
        FROM bronze.cambios b
        CROSS JOIN LATERAL jsonb_populate_record(NULL::origen.{}, b.imagen) r
        WHERE b.tabla = %s AND b.revision > %s AND b.revision <= %s
        ORDER BY b.revision
    """).format(sql.Identifier(table))
    final = target_dir / f"{table}.parquet"
    staged = final.with_suffix(".tmp")
    try:
        with conn.cursor(name="archivo_bronze") as rows:
            rows.execute(query, (table, revision_low, revision_high))
            first = rows.fetchmany(10_000)
            if not first:
                return None
            target_dir.mkdir(parents=True, exist_ok=True)
            count = 0
            with pq.ParquetWriter(staged, schema, compression="snappy") as writer:
                while first:
                    columns = [pa.array(values, type=field.type)
                               for values, field in zip(zip(*first), schema, strict=True)]
                    writer.write_table(pa.Table.from_arrays(columns, schema=schema))
                    count += len(first)
                    first = rows.fetchmany(10_000)
        os.replace(staged, final)
        with final.open("rb") as content:
            digest = hashlib.file_digest(content, "sha256").hexdigest()
        return final, count, final.stat().st_size, digest
    finally:
        staged.unlink(missing_ok=True)


def ingest(conn, run_id, started, archive_dir: Path):
    clock = time.monotonic()
    # Only capture the boundary under the source lock. Its committed rows are append-only.
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(721, 104)")
        existing = conn.execute("SELECT filas FROM operacion.ingesta WHERE lote=%s", (run_id,)).fetchone()
        if existing:
            return existing[0]
        low = conn.execute("SELECT coalesce(max(cursor_final),0) FROM operacion.ingesta").fetchone()[0]
        high = conn.execute("SELECT coalesce(max(revision),0) FROM origen.cambios").fetchone()[0]
        if high < low:
            raise RuntimeError(f"Source cursor {high} precedes persisted cursor {low}")
        if low and not conn.execute("""
            SELECT EXISTS (
                SELECT FROM origen.cambios o JOIN bronze.cambios b USING(revision)
                WHERE o.revision=%s AND (o.tabla,o.clave,o.operacion,o.imagen)=
                                        (b.tabla,b.clave,b.operacion,b.imagen)
            )
        """, (low,)).fetchone()[0]:
            raise RuntimeError(f"Source no longer matches committed revision {low}")
    with conn.transaction():
        count = conn.execute("""
            INSERT INTO bronze.cambios
            SELECT revision, tabla, clave, operacion, imagen, %s, 'finbank_postgresql', %s
            FROM origen.cambios WHERE revision > %s AND revision <= %s
        """, (started, run_id, low, high)).rowcount
        # Checkpoint is visible only after file writes, in the same transaction as the rows.
        partition = archive_dir / f"anio={started:%Y}" / f"mes={started:%m}" / f"dia={started:%d}"
        target = partition / f"lote={run_id}"
        files = [item for name in SOURCE_TABLES
                 if (item := archive_table(conn, name, low, high, target))] if count else []
        if sum(rows for _, rows, _, _ in files) != count:
            raise RuntimeError(f"Bronze SQL {count} and Parquet row counts differ.")
        written = sum(size for _, _, size, _ in files)
        conn.execute("INSERT INTO operacion.ingesta VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (run_id, started, low, high, count, written, time.monotonic() - clock))
        with conn.cursor() as cursor:
            cursor.executemany("INSERT INTO operacion.archivos_bronze VALUES (%s,%s,%s,%s,%s)",
                               [(run_id, path.relative_to(archive_dir).as_posix(), rows, size, digest)
                                for path, rows, size, digest in files])
    return count
