import sqlite3
import os
import json
import hashlib
import threading
import time
from datetime import datetime
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"))
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), ".env"))

DATABASE_URL = os.getenv("DATABASE_URL")

try:
    import psycopg2
    import psycopg2.extras
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, "camino_vocacional.db")
DATA_JSON_PATH = os.path.join(os.path.dirname(DB_DIR), "data", "data_oferta_educativa.json")

SALT = "CaminoVocacional_2026_SaltSecure"

def hash_password(password: str) -> str:
    return hashlib.sha256(f"{SALT}_{password}".encode('utf-8')).hexdigest()

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return hash_password(plain_password) == hashed_password

# Excepción de integridad unificada
DBIntegrityError = (sqlite3.IntegrityError, psycopg2.IntegrityError) if PSYCOPG2_AVAILABLE else sqlite3.IntegrityError

class PostgresCursorWrapper:
    """Cursor que traduce ? a %s y provee lastrowid idéntico a SQLite"""
    def __init__(self, raw_cursor):
        self.raw_cursor = raw_cursor
        self.lastrowid = None

    def execute(self, query, params=None):
        clean_query = query.replace("?", "%s")
        # Si es un INSERT sin RETURNING y sin ON CONFLICT, agregar RETURNING id para capturar lastrowid
        is_insert = clean_query.strip().upper().startswith("INSERT INTO")
        if is_insert and "RETURNING" not in clean_query.upper() and "ON CONFLICT" not in clean_query.upper():
            clean_query += " RETURNING id"
            if params:
                self.raw_cursor.execute(clean_query, params)
            else:
                self.raw_cursor.execute(clean_query)
            try:
                res = self.raw_cursor.fetchone()
                if res:
                    self.lastrowid = res[0]
            except Exception:
                pass
        else:
            if params:
                self.raw_cursor.execute(clean_query, params)
            else:
                self.raw_cursor.execute(clean_query)
        return self

    def fetchone(self):
        return self.raw_cursor.fetchone()

    def fetchall(self):
        return self.raw_cursor.fetchall()

    def close(self):
        return self.raw_cursor.close()

    def __getattr__(self, name):
        return getattr(self.raw_cursor, name)

class PostgresConnectionWrapper:
    """Conexión que envuelve los cursores para comportamiento transparente"""
    is_postgres = True

    def __init__(self, raw_conn):
        self.raw_conn = raw_conn

    def cursor(self):
        return PostgresCursorWrapper(self.raw_conn.cursor())

    def commit(self):
        return self.raw_conn.commit()

    def rollback(self):
        return self.raw_conn.rollback()

    def close(self):
        return self.raw_conn.close()

    def __getattr__(self, name):
        return getattr(self.raw_conn, name)


_schema_initialized_modes = set()
_schema_lock = threading.Lock()
_snapshot_lock = threading.Lock()
_last_snapshot_ts = 0.0
_last_pg_failure_ts = 0.0
_PG_COOLDOWN_SECONDS = 60.0
_last_db_mode = "unknown"


def is_postgres_connection(conn) -> bool:
    return isinstance(conn, PostgresConnectionWrapper)


def get_last_db_mode() -> str:
    return _last_db_mode


def _parse_soles(value, default_val=0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if not value:
        return default_val
    cleaned = str(value).replace("S/", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return default_val


def _infer_cluster_id(area_name: str) -> int:
    area = (area_name or "").lower()
    if any(k in area for k in ["salud", "medic", "enferm", "psicol", "biolog"]):
        return 1
    if any(k in area for k in ["ingenier", "tecnolog", "sistem", "arquitect", "civil", "mecán", "mecan", "industr"]):
        return 2
    if any(k in area for k in ["negoc", "admin", "contab", "econom", "market", "derech", "gesti"]):
        return 3
    return 4


def _seed_minimal_if_empty(conn):
    """Inicializa cuentas base y oferta desde JSON si la BD está completamente vacía (útil en contingencia)."""
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM usuarios")
    user_count = cur.fetchone()[0]
    if user_count == 0:
        seed_users = [
            ("admin", "Administrador Institucional", hash_password("admin"), "admin", "Colegio San Marcelo", None),
            ("EST-101", "Mateo Chávez", hash_password("123456"), "estudiante", "Colegio San Marcelo", None),
        ]
        for u in seed_users:
            try:
                cur.execute(
                    """
                    INSERT INTO usuarios (codigo_estudiante, nombre_completo, password_hash, rol, institucion, telefono_apoderado)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    u
                )
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
        conn.commit()

    cur.execute("SELECT COUNT(*) FROM carreras")
    career_count = cur.fetchone()[0]
    if career_count == 0 and os.path.exists(DATA_JSON_PATH):
        try:
            with open(DATA_JSON_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            univ_ids = {}
            for item in data.get("carreras", []):
                nombre_carrera = item.get("nombre_mostrar")
                area_nombre = item.get("id_modelo", "General")
                if not nombre_carrera:
                    continue
                cluster_id = _infer_cluster_id(area_nombre)
                cur.execute(
                    "INSERT INTO carreras (cluster_id, area_nombre, nombre) VALUES (?, ?, ?)",
                    (cluster_id, area_nombre, nombre_carrera)
                )
                carrera_id = cur.lastrowid
                for univ in item.get("universidades", []):
                    siglas = (univ.get("nombre") or "").strip().upper()
                    if not siglas:
                        continue
                    if siglas not in univ_ids:
                        cur.execute("SELECT id FROM universidades WHERE siglas = ?", (siglas,))
                        row = cur.fetchone()
                        if row:
                            univ_ids[siglas] = row[0]
                        else:
                            cur.execute(
                                "INSERT INTO universidades (siglas, nombre, tipo) VALUES (?, ?, ?)",
                                (siglas, siglas, univ.get("tipo", "Privada"))
                            )
                            univ_ids[siglas] = cur.lastrowid
                    cur.execute(
                        """
                        INSERT INTO oferta_universidad (carrera_id, universidad_id, costo_promedio, matricula)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(carrera_id, universidad_id) DO NOTHING
                        """,
                        (
                            carrera_id,
                            univ_ids[siglas],
                            _parse_soles(univ.get("costo_promedio"), 0.0),
                            _parse_soles(univ.get("matricula"), 300.0),
                        )
                    )
            conn.commit()
        except Exception as e:
            print("Aviso al sembrar catálogo base:", e)
            try:
                conn.rollback()
            except Exception:
                pass


def ensure_schema(conn):
    mode = "postgres" if is_postgres_connection(conn) else "sqlite"
    if mode in _schema_initialized_modes:
        return

    with _schema_lock:
        if mode in _schema_initialized_modes:
            return
        pk_def = "SERIAL PRIMARY KEY" if mode == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        ddl_statements = [
            f"""
            CREATE TABLE IF NOT EXISTS usuarios (
                id {pk_def},
                codigo_estudiante TEXT UNIQUE NOT NULL,
                nombre_completo TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                rol TEXT NOT NULL,
                institucion TEXT DEFAULT 'Colegio San Marcelo',
                fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                telefono_apoderado TEXT
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS evaluaciones (
                id {pk_def},
                usuario_id INTEGER,
                nombre_estudiante TEXT NOT NULL,
                fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                cluster_predicho INTEGER,
                area_recomendada TEXT,
                carrera_top TEXT,
                holland_code TEXT,
                respuestas_json TEXT,
                estado TEXT DEFAULT 'Completado'
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS universidades (
                id {pk_def},
                siglas TEXT UNIQUE NOT NULL,
                nombre TEXT NOT NULL,
                tipo TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS carreras (
                id {pk_def},
                cluster_id INTEGER NOT NULL,
                area_nombre TEXT NOT NULL,
                nombre TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS oferta_universidad (
                id {pk_def},
                carrera_id INTEGER NOT NULL,
                universidad_id INTEGER NOT NULL,
                costo_promedio REAL DEFAULT 0.0,
                matricula REAL DEFAULT 350.0,
                UNIQUE(carrera_id, universidad_id)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS feedback_usuarios (
                id {pk_def},
                rol TEXT DEFAULT 'estudiante',
                calificacion_rendimiento INTEGER NOT NULL,
                comentario TEXT,
                fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """,
        ]
        try:
            cur = conn.cursor()
            for stmt in ddl_statements:
                cur.execute(stmt)
            conn.commit()

            # Migración segura de columna telefono_apoderado en instalaciones antiguas
            try:
                if mode == "postgres":
                    cur.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS telefono_apoderado TEXT")
                else:
                    cur.execute("ALTER TABLE usuarios ADD COLUMN telefono_apoderado TEXT")
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass

            _seed_minimal_if_empty(conn)
            _schema_initialized_modes.add(mode)
        except Exception as e:
            print(f"Aviso en ensure_schema ({mode}):", e)
            try:
                conn.rollback()
            except Exception:
                pass


def sync_sqlite_snapshot(force: bool = False):
    """Copia los datos más recientes desde PostgreSQL (Neon/Supabase) al espejo local SQLite para respaldo ante caídas."""
    global _last_snapshot_ts
    if not (DATABASE_URL and PSYCOPG2_AVAILABLE and ("postgres://" in DATABASE_URL or "postgresql://" in DATABASE_URL)):
        return False

    now = time.time()
    if not force and (now - _last_snapshot_ts) < 30:
        return False

    if not _snapshot_lock.acquire(blocking=False):
        return False

    pg_conn = None
    sq_conn = None
    try:
        raw_pg = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.DictCursor, connect_timeout=8)
        pg_conn = PostgresConnectionWrapper(raw_pg)
        ensure_schema(pg_conn)

        sq_conn = sqlite3.connect(DB_PATH, timeout=10)
        sq_conn.row_factory = sqlite3.Row
        ensure_schema(sq_conn)

        pg_cur = pg_conn.cursor()
        sq_cur = sq_conn.cursor()

        # 1. Usuarios
        pg_cur.execute("""
            SELECT id, codigo_estudiante, nombre_completo, password_hash, rol, institucion, fecha_registro, telefono_apoderado
            FROM usuarios
        """)
        usuarios = pg_cur.fetchall()

        # 2. Universidades
        pg_cur.execute("SELECT id, siglas, nombre, tipo FROM universidades")
        universidades = pg_cur.fetchall()

        # 3. Carreras
        pg_cur.execute("SELECT id, cluster_id, area_nombre, nombre FROM carreras")
        carreras = pg_cur.fetchall()

        # 4. Oferta universitaria
        pg_cur.execute("SELECT id, carrera_id, universidad_id, costo_promedio, matricula FROM oferta_universidad")
        ofertas = pg_cur.fetchall()

        # 5. Evaluaciones recientes (últimas 200)
        pg_cur.execute("""
            SELECT id, usuario_id, nombre_estudiante, fecha, cluster_predicho, area_recomendada,
                   carrera_top, holland_code, respuestas_json, estado
            FROM evaluaciones
            ORDER BY id DESC
            LIMIT 200
        """)
        evaluaciones = pg_cur.fetchall()

        # Transacción atómica en espejo SQLite
        sq_cur.execute("DELETE FROM oferta_universidad")
        sq_cur.execute("DELETE FROM evaluaciones")
        sq_cur.execute("DELETE FROM carreras")
        sq_cur.execute("DELETE FROM universidades")
        sq_cur.execute("DELETE FROM usuarios")

        for r in usuarios:
            sq_cur.execute(
                """
                INSERT INTO usuarios (id, codigo_estudiante, nombre_completo, password_hash, rol, institucion, fecha_registro, telefono_apoderado)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (r["id"], r["codigo_estudiante"], r["nombre_completo"], r["password_hash"], r["rol"], r["institucion"], str(r["fecha_registro"]) if r["fecha_registro"] else None, r["telefono_apoderado"])
            )

        for r in universidades:
            sq_cur.execute(
                "INSERT INTO universidades (id, siglas, nombre, tipo) VALUES (?, ?, ?, ?)",
                (r["id"], r["siglas"], r["nombre"], r["tipo"])
            )

        for r in carreras:
            sq_cur.execute(
                "INSERT INTO carreras (id, cluster_id, area_nombre, nombre) VALUES (?, ?, ?, ?)",
                (r["id"], r["cluster_id"], r["area_nombre"], r["nombre"])
            )

        for r in ofertas:
            sq_cur.execute(
                "INSERT INTO oferta_universidad (id, carrera_id, universidad_id, costo_promedio, matricula) VALUES (?, ?, ?, ?, ?)",
                (r["id"], r["carrera_id"], r["universidad_id"], r["costo_promedio"], r["matricula"])
            )

        for r in evaluaciones:
            sq_cur.execute(
                """
                INSERT INTO evaluaciones (id, usuario_id, nombre_estudiante, fecha, cluster_predicho, area_recomendada, carrera_top, holland_code, respuestas_json, estado)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (r["id"], r["usuario_id"], r["nombre_estudiante"], str(r["fecha"]) if r["fecha"] else None, r["cluster_predicho"], r["area_recomendada"], r["carrera_top"], r["holland_code"], r["respuestas_json"], r["estado"])
            )

        sq_conn.commit()
        _last_snapshot_ts = time.time()
        return True
    except Exception as e:
        print("Aviso al sincronizar snapshot SQLite:", e)
        return False
    finally:
        if pg_conn:
            try:
                pg_conn.close()
            except Exception:
                pass
        if sq_conn:
            try:
                sq_conn.close()
            except Exception:
                pass
        _snapshot_lock.release()


def trigger_background_snapshot(force: bool = False):
    """Lanza la sincronización del espejo local SQLite en segundo plano sin bloquear peticiones HTTP."""
    t = threading.Thread(target=sync_sqlite_snapshot, kwargs={"force": force}, daemon=True)
    t.start()


def get_db_connection():
    """Retorna conexión a PostgreSQL (Neon/Supabase) si DATABASE_URL responde, o SQLite local con esquema garantizado."""
    global _last_db_mode, _last_pg_failure_ts
    conn = None
    now = time.time()
    pg_configured = bool(DATABASE_URL and PSYCOPG2_AVAILABLE and ("postgres://" in DATABASE_URL or "postgresql://" in DATABASE_URL))

    if pg_configured and (now - _last_pg_failure_ts) >= _PG_COOLDOWN_SECONDS:
        try:
            raw_conn = psycopg2.connect(
                DATABASE_URL,
                cursor_factory=psycopg2.extras.DictCursor,
                connect_timeout=8
            )
            conn = PostgresConnectionWrapper(raw_conn)
            _last_db_mode = "postgres"
            _last_pg_failure_ts = 0.0
        except Exception as e:
            _last_pg_failure_ts = now
            print("Aviso: no se pudo conectar a PostgreSQL en la nube, activando SQLite fallback (cooldown 60s):", e)

    if conn is None:
        raw_sqlite = sqlite3.connect(DB_PATH, timeout=15)
        raw_sqlite.row_factory = sqlite3.Row
        try:
            raw_sqlite.execute("PRAGMA journal_mode=WAL")
            raw_sqlite.execute("PRAGMA busy_timeout=5000")
        except Exception:
            pass
        conn = raw_sqlite
        _last_db_mode = "sqlite_fallback"

    ensure_schema(conn)
    return conn


def is_using_supabase():
    return bool(DATABASE_URL and PSYCOPG2_AVAILABLE and ("postgres://" in DATABASE_URL or "postgresql://" in DATABASE_URL))
