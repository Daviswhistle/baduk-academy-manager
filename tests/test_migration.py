import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.db import AcademyRepository


class StudentMigrationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "legacy.sqlite3"
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(
                """CREATE TABLE students (
                    id INTEGER PRIMARY KEY, name TEXT, guardian_name TEXT, phone TEXT,
                    monthly_fee INTEGER, scheduled_days INTEGER, class_weekdays TEXT,
                    active INTEGER, memo TEXT, created_at TEXT, updated_at TEXT
                )"""
            )
            conn.execute("INSERT INTO students (id, name, active) VALUES (1, '김학생', 1)")
            conn.commit()

    def test_second_column_failure_rolls_back_and_allows_clean_restart(self):
        conn = sqlite3.connect(self.path)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 12)  # 기존 11개 열에 하나만 추가 가능
        with patch("app.db.sqlite3.connect", return_value=conn):
            with self.assertRaisesRegex(sqlite3.OperationalError, "too many columns"):
                AcademyRepository(self.path)

        with closing(sqlite3.connect(self.path)) as check:
            columns = {row[1] for row in check.execute("PRAGMA table_info(students)")}
            self.assertFalse(columns & {"enrollment_date", "discharge_date"})

        [student] = AcademyRepository(self.path).list_students()
        self.assertEqual(
            (student["name"], student["enrollment_date"], student["discharge_date"]),
            ("김학생", "", ""),
        )

    def test_partial_migration_preserves_saved_dates_on_reopen(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE students ADD COLUMN enrollment_date TEXT NOT NULL DEFAULT ''")
            conn.execute("UPDATE students SET enrollment_date = '2026-06-01'")
            conn.commit()

        AcademyRepository(self.path)
        [student] = AcademyRepository(self.path).list_students()
        self.assertEqual(student["enrollment_date"], "2026-06-01")
        self.assertEqual(student["discharge_date"], "")
