"""
Script de migración segura desde Supabase (o respaldo SQLite local) hacia Neon PostgreSQL Serverless.

Uso:
    python backend/scripts/migrar_a_neon.py --target "postgresql://USER:PASS@HOST/neondb?sslmode=require"

Opcional:
    --source "postgresql://..."   (Si se omite, usa DATABASE_URL de backend/.env; si falla, usa SQLite local)
"""

import argparse
import os
import sqlite3
import sys
from dotenv import load_dotenv
import psycopg2
import psycopg2.extras

# Permitir importar utilidades del proyecto
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend.infra.db.database import DB_PATH, PostgresConnectionWrapper, ensure_schema

load_dotenv(os.path.join(ROOT_DIR, "backend", ".env"))


def fetch_source_data(source_url: str | None):
    """Lee las 5 tablas operativas + feedback desde Supabase (si está activo) o desde SQLite local."""
    conn = None
    origin_label = "SQLite local"
    if source_url and ("postgres://" in source_url or "postgresql://" in source_url):
        try:
            raw_pg = psycopg2.connect(source_url, cursor_factory=psycopg2.extras.DictCursor, connect_timeout=10)
            conn = PostgresConnectionWrapper(raw_pg)
            ensure_schema(conn)
            origin_label = "PostgreSQL origen (Supabase)"
        except Exception as e:
            print(f"[AVISO] No se pudo leer desde PostgreSQL origen ({e}). Se usará SQLite local.")

    if conn is None:
        if not os.path.exists(DB_PATH):
            raise RuntimeError(f"No existe base de datos origen accesible ni archivo SQLite en {DB_PATH}")
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        ensure_schema(conn)

    cur = conn.cursor()
    tables = {}

    cur.execute("SELECT id, codigo_estudiante, nombre_completo, password_hash, rol, institucion, fecha_registro, telefono_apoderado FROM usuarios ORDER BY id ASC")
    tables["usuarios"] = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, siglas, nombre, tipo FROM universidades ORDER BY id ASC")
    tables["universidades"] = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, cluster_id, area_nombre, nombre FROM carreras ORDER BY id ASC")
    tables["carreras"] = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, carrera_id, universidad_id, costo_promedio, matricula FROM oferta_universidad ORDER BY id ASC")
    tables["oferta_universidad"] = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, usuario_id, nombre_estudiante, fecha, cluster_predicho, area_recomendada, carrera_top, holland_code, respuestas_json, estado FROM evaluaciones ORDER BY id ASC")
    tables["evaluaciones"] = [dict(r) for r in cur.fetchall()]

    try:
        cur.execute("SELECT id, rol, calificacion_rendimiento, comentario, fecha FROM feedback_usuarios ORDER BY id ASC")
        tables["feedback_usuarios"] = [dict(r) for r in cur.fetchall()]
    except Exception:
        tables["feedback_usuarios"] = []

    conn.close()
    print(f"[OK] Origen leído correctamente desde: {origin_label}")
    for k, rows in tables.items():
        print(f"     - {k}: {len(rows)} registros")
    return tables


def push_to_neon(target_url: str, tables: dict):
    """Crea el esquema 3NF en Neon y vuelca los datos de forma idempotente, sincronizando las secuencias SERIAL."""
    raw_pg = psycopg2.connect(target_url, cursor_factory=psycopg2.extras.DictCursor, connect_timeout=15)
    pg_conn = PostgresConnectionWrapper(raw_pg)
    ensure_schema(pg_conn)

    cur = raw_pg.cursor()

    # Limpiar semilla automática si es una migración limpia para preservar los IDs exactos del origen
    cur.execute("DELETE FROM oferta_universidad")
    cur.execute("DELETE FROM evaluaciones")
    cur.execute("DELETE FROM carreras")
    cur.execute("DELETE FROM universidades")
    cur.execute("DELETE FROM usuarios")
    cur.execute("DELETE FROM feedback_usuarios")

    for r in tables["usuarios"]:
        cur.execute(
            """
            INSERT INTO usuarios (id, codigo_estudiante, nombre_completo, password_hash, rol, institucion, fecha_registro, telefono_apoderado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (codigo_estudiante) DO UPDATE SET
                nombre_completo = EXCLUDED.nombre_completo,
                password_hash = EXCLUDED.password_hash,
                rol = EXCLUDED.rol,
                institucion = EXCLUDED.institucion,
                telefono_apoderado = EXCLUDED.telefono_apoderado
            """,
            (r["id"], r["codigo_estudiante"], r["nombre_completo"], r["password_hash"], r["rol"], r["institucion"], r["fecha_registro"], r["telefono_apoderado"])
        )

    for r in tables["universidades"]:
        cur.execute(
            """
            INSERT INTO universidades (id, siglas, nombre, tipo)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (siglas) DO UPDATE SET
                nombre = EXCLUDED.nombre,
                tipo = EXCLUDED.tipo
            """,
            (r["id"], r["siglas"], r["nombre"], r["tipo"])
        )

    for r in tables["carreras"]:
        cur.execute(
            """
            INSERT INTO carreras (id, cluster_id, area_nombre, nombre)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (r["id"], r["cluster_id"], r["area_nombre"], r["nombre"])
        )

    for r in tables["oferta_universidad"]:
        cur.execute(
            """
            INSERT INTO oferta_universidad (id, carrera_id, universidad_id, costo_promedio, matricula)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (carrera_id, universidad_id) DO UPDATE SET
                costo_promedio = EXCLUDED.costo_promedio,
                matricula = EXCLUDED.matricula
            """,
            (r["id"], r["carrera_id"], r["universidad_id"], r["costo_promedio"], r["matricula"])
        )

    for r in tables["evaluaciones"]:
        cur.execute(
            """
            INSERT INTO evaluaciones (id, usuario_id, nombre_estudiante, fecha, cluster_predicho, area_recomendada, carrera_top, holland_code, respuestas_json, estado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (r["id"], r["usuario_id"], r["nombre_estudiante"], r["fecha"], r["cluster_predicho"], r["area_recomendada"], r["carrera_top"], r["holland_code"], r["respuestas_json"], r["estado"])
        )

    for r in tables["feedback_usuarios"]:
        cur.execute(
            """
            INSERT INTO feedback_usuarios (id, rol, calificacion_rendimiento, comentario, fecha)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (r["id"], r["rol"], r["calificacion_rendimiento"], r["comentario"], r["fecha"])
        )

    # Sincronizar secuencias SERIAL para evitar colisiones en futuros INSERTs
    for table_name in ("usuarios", "universidades", "carreras", "oferta_universidad", "evaluaciones", "feedback_usuarios"):
        cur.execute(
            f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), COALESCE((SELECT MAX(id) FROM {table_name}), 1), true)"
        )

    raw_pg.commit()
    raw_pg.close()
    print("[EXITO] Migración a Neon PostgreSQL completada y secuencias sincronizadas.")


def main():
    parser = argparse.ArgumentParser(description="Migrar datos de Camino Vocacional a Neon PostgreSQL.")
    parser.add_argument("--source", default=os.getenv("DATABASE_URL"), help="URL PostgreSQL origen (opcional)")
    parser.add_argument("--target", required=True, help="URL PostgreSQL destino de Neon (sslmode=require)")
    args = parser.parse_args()

    tables = fetch_source_data(args.source)
    push_to_neon(args.target, tables)


if __name__ == "__main__":
    main()
