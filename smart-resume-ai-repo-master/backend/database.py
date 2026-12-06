"""
Smart Resume Builder — Database Layer (SQLite Local & PostgreSQL Production)
Affiliation: Hindustan College of Science & Technology, Farah, Mathura (AKTU)
Department: CSE - AIML
Features: Salted PBKDF2 Password Hashing, Session Management, Resume Versions,
          Job Application Tracking (CRM), Cover Letter Storage
"""

import sqlite3
import os
import hashlib
import secrets

DB_PATH = os.environ.get('DATABASE_PATH') or os.path.join(os.path.dirname(__file__), 'smart_resume.db')


def get_database_url() -> str:
    """Returns normalized PostgreSQL connection URI if configured, else empty string (uses SQLite)."""
    url = (os.environ.get('DATABASE_URL') or '').strip()
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    return url


def is_postgres_enabled() -> bool:
    url = get_database_url()
    return url.startswith('postgresql://')


class _PgCursorWrapper:
    """Adapts psycopg2 RealDictCursor to sqlite3-compatible '?' placeholders and lastrowid."""

    def __init__(self, pg_cursor):
        self._cursor = pg_cursor
        self.lastrowid = None

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def execute(self, sql, params=None):
        pg_sql = sql.replace('?', '%s')
        stripped = pg_sql.lstrip().upper()
        returning_id = stripped.startswith('INSERT INTO USERS') and 'RETURNING' not in stripped
        if returning_id:
            pg_sql = pg_sql.rstrip().rstrip(';') + ' RETURNING id'

        if params is not None:
            self._cursor.execute(pg_sql, params)
        else:
            self._cursor.execute(pg_sql)

        if returning_id:
            row = self._cursor.fetchone()
            self.lastrowid = row['id'] if row else None
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def close(self):
        self._cursor.close()


class _PgConnectionWrapper:
    """Adapts psycopg2 connection to match sqlite3 connection interface used by app routes."""

    def __init__(self, pg_conn):
        self._conn = pg_conn

    def cursor(self):
        import psycopg2.extras
        return _PgCursorWrapper(self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def get_db_connection():
    """Returns a database connection (PostgreSQL if DATABASE_URL is set, otherwise SQLite)."""
    db_url = get_database_url()
    if db_url.startswith('postgresql://'):
        import psycopg2
        conn = psycopg2.connect(db_url)
        return _PgConnectionWrapper(conn)

    db_dir = os.path.dirname(os.path.abspath(DB_PATH))
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str, salt: bytes = None) -> tuple[str, str]:
    """Generates a cryptographically secure PBKDF2-HMAC-SHA256 password hash with 100,000 iterations."""
    if salt is None:
        salt = secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100_000)
    return hashed.hex(), salt.hex()


def verify_password(password: str, stored_hash: str, stored_salt_hex: str = None) -> bool:
    """Verifies password using PBKDF2-HMAC-SHA256 or falls back to legacy SHA-256 for backward compatibility."""
    if stored_salt_hex:
        try:
            salt = bytes.fromhex(stored_salt_hex)
            computed = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100_000).hex()
            return secrets.compare_digest(computed, stored_hash)
        except Exception:
            return False
    # Legacy fallback for old un-salted passwords
    legacy_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
    return secrets.compare_digest(legacy_hash, stored_hash)


def init_db():
    """Initializes database schema and pre-seeds verified team accounts."""
    use_pg = is_postgres_enabled()
    conn = get_db_connection()
    cursor = conn.cursor()

    id_col_def = 'SERIAL PRIMARY KEY' if use_pg else 'INTEGER PRIMARY KEY AUTOINCREMENT'

    # 1. Users Table with Salt & Verification Columns
    cursor.execute(f'''
        CREATE TABLE IF NOT EXISTS users (
            id {id_col_def},
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            password_salt TEXT,
            name TEXT NOT NULL,
            institution TEXT DEFAULT 'Hindustan College of Science & Technology (AKTU)',
            is_verified INTEGER DEFAULT 0,
            verification_code TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Migrate missing columns on pre-existing schemas
    if use_pg:
        cursor.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'users'"
        )
        user_columns = [col['column_name'] for col in cursor.fetchall()]
    else:
        cursor.execute("PRAGMA table_info(users)")
        user_columns = [col[1] for col in cursor.fetchall()]

    if 'password_salt' not in user_columns:
        cursor.execute("ALTER TABLE users ADD COLUMN password_salt TEXT")
    if 'is_verified' not in user_columns:
        cursor.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER DEFAULT 0")
    if 'verification_code' not in user_columns:
        cursor.execute("ALTER TABLE users ADD COLUMN verification_code TEXT")

    # 2. Sessions Table for Secure Token-based Authentication
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    # 3. Resumes Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS resumes (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL,
            template TEXT DEFAULT 'tpl_modern',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    # 4. Job Applications Tracker (Mini Kanban CRM)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS applications (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            status TEXT DEFAULT 'applied',
            job_description TEXT,
            resume_id TEXT,
            applied_date TEXT,
            notes TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    # 5. Cover Letters Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cover_letters (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            resume_id TEXT,
            title TEXT NOT NULL,
            company TEXT,
            role TEXT,
            content TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    ''')

    # Pre-seed Project Team Accounts with Salted Hashes (verified for immediate sign-in)
    team_accounts = [
        ('aditya.patel@hcst.edu', 'Aditya Patel (Team Lead)', 'aiml2026'),
        ('aditya.saxena@hcst.edu', 'Aditya Saxena', 'aiml2026'),
        ('anuj.sharma@hcst.edu', 'Anuj Sharma', 'aiml2026'),
        ('himanshu.sen@hcst.edu', 'Himanshu Sen', 'aiml2026'),
        ('guest@hcst.edu', 'Guest Candidate', 'guest123')
    ]

    for email, name, pwd in team_accounts:
        cursor.execute('SELECT id, password_salt, is_verified FROM users WHERE email = ?', (email,))
        row = cursor.fetchone()
        h, salt = hash_password(pwd)
        if not row:
            cursor.execute(
                'INSERT INTO users (email, password_hash, password_salt, name, is_verified) VALUES (?, ?, ?, ?, 1)',
                (email, h, salt, name)
            )
        elif not row['password_salt'] or row['is_verified'] != 1:
            cursor.execute(
                'UPDATE users SET password_hash = ?, password_salt = ?, is_verified = 1 WHERE id = ?',
                (h, salt, row['id'])
            )

    conn.commit()
    conn.close()
    engine_label = "PostgreSQL (DATABASE_URL)" if use_pg else f"SQLite ({DB_PATH})"
    print(f"Database initialized successfully with enterprise security at: {engine_label}")


if __name__ == '__main__':
    init_db()
