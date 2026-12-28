"""Local persistence for NasrAlgo.

The database is deliberately kept outside the installation directory so a
desktop update never overwrites classroom work.
"""
import json
import os
import sqlite3
import hashlib
import secrets
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


def data_dir() -> Path:
    root = os.environ.get("NASRALGO_DATA_DIR") or os.environ.get("LOCALAPPDATA")
    base = Path(root) if root else Path.home() / ".nasralgo"
    folder = base / "NasrAlgo"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def db_path() -> Path:
    return data_dir() / "nasralgo.db"


def settings_path() -> Path:
    """Configuration local to this Windows profile, never the install folder."""
    return data_dir() / "settings.json"


def _settings() -> dict:
    path = settings_path()
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def teacher_pin_is_configured() -> bool:
    return bool(os.environ.get('NASRALGO_TEACHER_PIN') or _settings().get('teacher_pin_hash'))


def set_teacher_pin(pin: str) -> None:
    """Store only a salted derived value; an environment PIN still takes priority."""
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), salt.encode('ascii'), 200_000).hex()
    settings = _settings()
    settings.update({'teacher_pin_salt': salt, 'teacher_pin_hash': derived})
    settings_path().write_text(json.dumps(settings), encoding='utf-8')


def export_root() -> Path:
    configured = _settings().get('export_directory')
    root = Path(configured) if configured else Path(os.environ.get('USERPROFILE') or Path.home()) / 'Documents' / 'controle_pratique_algorithmique'
    root.mkdir(parents=True, exist_ok=True)
    return root


def export_directory() -> str:
    return str(export_root())


def set_export_directory(value: str) -> str:
    folder = Path(value).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    settings = _settings(); settings['export_directory'] = str(folder)
    settings_path().write_text(json.dumps(settings), encoding='utf-8')
    return str(folder)


def verify_teacher_pin(candidate: str | None) -> bool:
    configured = os.environ.get('NASRALGO_TEACHER_PIN')
    if configured is not None:
        return bool(candidate) and secrets.compare_digest(candidate, configured)
    settings = _settings()
    salt, expected = settings.get('teacher_pin_salt'), settings.get('teacher_pin_hash')
    if not candidate or not salt or not expected:
        return False
    actual = hashlib.pbkdf2_hmac('sha256', candidate.encode('utf-8'), salt.encode('ascii'), 200_000).hex()
    return secrets.compare_digest(actual, expected)

@contextmanager
def db():
    connection = sqlite3.connect(db_path())
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS evaluations (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
          exercises TEXT NOT NULL, duration_minutes INTEGER NOT NULL,
          start_mode TEXT NOT NULL, resumable INTEGER NOT NULL,
          expiry_action TEXT NOT NULL, criteria TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evaluation_sessions (
          id TEXT PRIMARY KEY, evaluation_id TEXT NOT NULL, student_id TEXT NOT NULL,
          started_at TEXT, deadline_at TEXT, status TEXT NOT NULL, work TEXT NOT NULL,
          updated_at TEXT NOT NULL, submitted_at TEXT, submission_kind TEXT,
          snapshot TEXT, UNIQUE(evaluation_id, student_id)
        );
        CREATE TABLE IF NOT EXISTS grades (
          session_id TEXT PRIMARY KEY, criterion_scores TEXT NOT NULL,
          criterion_comments TEXT NOT NULL, general_feedback TEXT NOT NULL,
          saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS grade_history (
          id TEXT PRIMARY KEY, session_id TEXT NOT NULL, criterion_scores TEXT NOT NULL,
          criterion_comments TEXT NOT NULL, general_feedback TEXT NOT NULL, saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rubrics (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, max_points REAL NOT NULL,
          criteria TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assessment_events (
          id TEXT PRIMARY KEY, evaluation_id TEXT NOT NULL, event_type TEXT NOT NULL,
          details TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS automated_assessments (
          session_id TEXT PRIMARY KEY, result TEXT NOT NULL, assessed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evaluation_groups (
          id TEXT PRIMARY KEY, evaluation_id TEXT NOT NULL, name TEXT NOT NULL,
          members TEXT NOT NULL, work TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'active',
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          UNIQUE(evaluation_id, name)
        );
        """)
        # Additive migrations keep evaluations created by earlier versions usable.
        existing = {row['name'] for row in con.execute('PRAGMA table_info(evaluations)')}
        for name, definition in (
          ('status', "TEXT NOT NULL DEFAULT 'draft'"),
          ('class_name', "TEXT NOT NULL DEFAULT ''"),
          ('subject', "TEXT NOT NULL DEFAULT ''"),
          ('chapter', "TEXT NOT NULL DEFAULT ''"),
          ('group_size', "INTEGER NOT NULL DEFAULT 1"),
          ('rubric_snapshot', "TEXT"),
          ('functional_tests', "TEXT NOT NULL DEFAULT '[]'"),
          ('allowed_classes', "TEXT NOT NULL DEFAULT '[]'"),
        ):
            if name not in existing:
                con.execute(f'ALTER TABLE evaluations ADD COLUMN {name} {definition}')
        session_columns = {row['name'] for row in con.execute('PRAGMA table_info(evaluation_sessions)')}
        for name, definition in (
          ('class_name', "TEXT NOT NULL DEFAULT ''"),
          ('member_numbers', "TEXT NOT NULL DEFAULT '[]'"),
        ):
            if name not in session_columns:
                con.execute(f'ALTER TABLE evaluation_sessions ADD COLUMN {name} {definition}')


def as_dict(row):
    item = dict(row)
    for key in ("exercises", "criteria", "work", "snapshot", "criterion_scores", "criterion_comments", "rubric_snapshot", "functional_tests", "allowed_classes", "member_numbers", "details", "members", "result"):
        if key in item and item[key] is not None:
            item[key] = json.loads(item[key])
    for key in ("resumable",):
        if key in item:
            item[key] = bool(item[key])
    return item


def new_id():
    return str(uuid4())


def dump(value):
    return json.dumps(value, ensure_ascii=False)
