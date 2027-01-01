"""SQLite 저장소와 데이터 백업/복원 기능."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from collections.abc import Iterator
from typing import Any

from .billing import calendar_date, parse_attendance_date, registration_period


APP_DIR_NAME = "BadukAcademyManager"
DB_FILE_NAME = "baduk_academy.sqlite3"
STATUS_PRESENT = "present"
LEGACY_STATUS_MAKEUP = "makeup"


def default_db_path() -> Path:
    """운영체제별 사용자 데이터 폴더에 DB 파일 경로를 만든다."""
    explicit = os.environ.get("BADUK_DB_PATH")
    if explicit:
        return Path(explicit).expanduser()

    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_DIR_NAME / DB_FILE_NAME

    return Path.home() / ".baduk_academy_manager" / DB_FILE_NAME


def normalize_attendance_status(status: str) -> str:
    """현재 화면에서 쓰는 출석 상태로 정리한다.

    이전 버전은 수업 종류를 나누는 별도 상태를 저장했다. 지금은 원장
    관점에서 실제로 온 날만 출석으로 다루므로, 기존 DB와 백업의 해당
    기록은 출석 기록으로 읽어 청구 계산과 달력 표시가 어긋나지 않게 한다.
    """
    return STATUS_PRESENT if status == LEGACY_STATUS_MAKEUP else status


class AcademyRepository:
    """학원 운영 데이터에 접근하는 작은 저장소 계층."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """SQLite 연결을 열고 작업 종료 시 반드시 닫는다.

        sqlite3.Connection 자체의 컨텍스트 매니저는 트랜잭션만 처리하고
        연결을 닫지 않는다. Windows에서는 열린 연결이 DB 파일 삭제,
        백업 복원, 테스트 임시 파일 정리를 막을 수 있으므로 저장소
        계층에서 close까지 책임진다.
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    guardian_name TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    monthly_fee INTEGER NOT NULL DEFAULT 0,
                    scheduled_days INTEGER NOT NULL DEFAULT 0,
                    class_weekdays TEXT NOT NULL DEFAULT '',
                    enrollment_date TEXT NOT NULL DEFAULT '',
                    discharge_date TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    memo TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                    attendance_date TEXT NOT NULL,
                    status TEXT NOT NULL,
                    memo TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(student_id, attendance_date)
                );

                CREATE TABLE IF NOT EXISTS closures (
                    closure_date TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS student_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                    event_date TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'note',
                    title TEXT NOT NULL,
                    memo TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_attendance_date
                    ON attendance(attendance_date);
                CREATE INDEX IF NOT EXISTS idx_attendance_student_date
                    ON attendance(student_id, attendance_date);
                CREATE INDEX IF NOT EXISTS idx_student_events_date
                    ON student_events(event_date);
                CREATE INDEX IF NOT EXISTS idx_student_events_student_date
                    ON student_events(student_id, event_date);
                """
            )
            columns = {row["name"].lower() for row in conn.execute("PRAGMA table_info(students)")}
            for col in ("enrollment_date", "discharge_date"):
                if col not in columns:
                    conn.execute(f"ALTER TABLE students ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            self._ensure_default_settings(conn)

    def _ensure_default_settings(self, conn: sqlite3.Connection) -> None:
        defaults = {
            "academy_name": "바둑학원",
            "rounding_unit": "10",
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                (key, value),
            )

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    @staticmethod
    def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
        return [dict(row) for row in cursor.fetchall()]

    def list_students(self, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM students"
        params: tuple[Any, ...] = ()
        if not include_inactive:
            query += " WHERE active = 1"
        query += " ORDER BY active DESC, name COLLATE NOCASE"
        with self.connect() as conn:
            return self._rows(conn.execute(query, params))

    def save_student(self, student: dict[str, Any]) -> int:
        now = self._now()
        values = {
            "name": student.get("name", "").strip(),
            "guardian_name": student.get("guardian_name", "").strip(),
            "phone": student.get("phone", "").strip(),
            "monthly_fee": int(student.get("monthly_fee") or 0),
            "scheduled_days": int(student.get("scheduled_days") or 0),
            "class_weekdays": student.get("class_weekdays", "").strip(),
            "enrollment_date": student.get("enrollment_date", "").strip(),
            "discharge_date": student.get("discharge_date", "").strip(),
            "active": int(student.get("active", 1)),
            "memo": student.get("memo", "").strip(),
        }
        if not values["name"]:
            raise ValueError("학생 이름은 필수입니다.")

        registration_period(values["enrollment_date"], values["discharge_date"])

        student_id = student.get("id")
        with self.connect() as conn:
            if student_id:
                conn.execute(
                    """
                    UPDATE students
                       SET name = :name,
                           guardian_name = :guardian_name,
                           phone = :phone,
                           monthly_fee = :monthly_fee,
                           scheduled_days = :scheduled_days,
                           class_weekdays = :class_weekdays,
                           enrollment_date = :enrollment_date,
                           discharge_date = :discharge_date,
                           active = :active,
                           memo = :memo,
                           updated_at = :updated_at
                     WHERE id = :id
                    """,
                    {**values, "updated_at": now, "id": int(student_id)},
                )
                return int(student_id)

            cursor = conn.execute(
                """
                INSERT INTO students(
                    name, guardian_name, phone, monthly_fee, scheduled_days,
                    class_weekdays, enrollment_date, discharge_date, active, memo, created_at, updated_at
                )
                VALUES(
                    :name, :guardian_name, :phone, :monthly_fee, :scheduled_days,
                    :class_weekdays, :enrollment_date, :discharge_date, :active, :memo, :created_at, :updated_at
                )
                """,
                {**values, "created_at": now, "updated_at": now},
            )
            return int(cursor.lastrowid)

    def set_student_active(self, student_id: int, active: bool) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE students SET active = ?, updated_at = ? WHERE id = ?",
                (1 if active else 0, self._now(), student_id),
            )

    def delete_student(self, student_id: int) -> None:
        """학생과 그 학생에게 연결된 출석, 이벤트 기록을 함께 삭제한다."""
        with self.connect() as conn:
            conn.execute("DELETE FROM students WHERE id = ?", (int(student_id),))

    def attendance_for_date(self, attendance_date: str) -> dict[int, dict[str, Any]]:
        with self.connect() as conn:
            rows = self._rows(
                conn.execute(
                    "SELECT * FROM attendance WHERE attendance_date = ?",
                    (attendance_date,),
                )
            )
        records: dict[int, dict[str, Any]] = {}
        for row in rows:
            record = dict(row)
            record["status"] = normalize_attendance_status(str(record["status"]))
            records[int(record["student_id"])] = record
        return records

    def attendance_for_month(self, year: int, month: int) -> dict[int, dict[str, str]]:
        prefix = f"{year:04d}-{month:02d}-"
        with self.connect() as conn:
            rows = self._rows(
                conn.execute(
                    """
                    SELECT student_id, attendance_date, status
                      FROM attendance
                     WHERE attendance_date LIKE ?
                    """,
                    (f"{prefix}%",),
                )
            )

        grouped: dict[int, dict[str, str]] = {}
        for row in rows:
            grouped.setdefault(int(row["student_id"]), {})[row["attendance_date"]] = normalize_attendance_status(
                str(row["status"])
            )
        return grouped

    def attendance_details_for_month(self, year: int, month: int) -> dict[int, dict[str, dict[str, Any]]]:
        """캘린더 화면에서 사용할 월별 출석 상태와 메모를 학생별로 묶는다."""
        prefix = f"{year:04d}-{month:02d}-"
        with self.connect() as conn:
            rows = self._rows(
                conn.execute(
                    """
                    SELECT student_id, attendance_date, status, memo
                      FROM attendance
                     WHERE attendance_date LIKE ?
                    """,
                    (f"{prefix}%",),
                )
            )

        grouped: dict[int, dict[str, dict[str, Any]]] = {}
        for row in rows:
            student_id = int(row["student_id"])
            grouped.setdefault(student_id, {})[row["attendance_date"]] = {
                "status": normalize_attendance_status(str(row["status"])),
                "memo": row["memo"],
            }
        return grouped

    def set_attendance(
        self,
        student_id: int,
        attendance_date: str,
        status: str,
        memo: str = "",
    ) -> None:
        parse_attendance_date(attendance_date)
        now = self._now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO attendance(
                    student_id, attendance_date, status, memo, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, attendance_date) DO UPDATE SET
                    status = excluded.status,
                    memo = excluded.memo,
                    updated_at = excluded.updated_at
                """,
                (student_id, attendance_date, status, memo.strip(), now, now),
            )

    def correct_attendance_date(self, student_id: int, original: str, corrected: str) -> None:
        if not isinstance(original, str) or calendar_date(original) is not None:
            raise ValueError("잘못된 출석일만 수정할 수 있습니다.")
        parse_attendance_date(corrected)
        with self.connect() as conn:
            try:
                changed = conn.execute(
                    """UPDATE attendance SET attendance_date = ?, updated_at = ?
                       WHERE student_id = ? AND attendance_date = ?""",
                    (corrected, self._now(), student_id, original),
                )
            except sqlite3.IntegrityError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise
                raise ValueError("이 날짜에는 이미 출석 기록이 있습니다.") from exc
            if changed.rowcount != 1:
                raise ValueError("기존 출석 기록이 없습니다. 새로고침 후 확인해 주세요.")

    def delete_attendance(self, student_id: int, attendance_date: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "DELETE FROM attendance WHERE student_id = ? AND attendance_date = ?",
                (student_id, attendance_date),
            )

    def list_closures(self, *, year: int | None = None, month: int | None = None) -> list[dict[str, str]]:
        query = "SELECT closure_date, label FROM closures"
        params: tuple[Any, ...] = ()
        if year and month:
            query += " WHERE closure_date LIKE ?"
            params = (f"{year:04d}-{month:02d}-%",)
        query += " ORDER BY closure_date"
        with self.connect() as conn:
            return self._rows(conn.execute(query, params))

    def save_closure(self, closure_date: str, label: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO closures(closure_date, label) VALUES(?, ?)
                ON CONFLICT(closure_date) DO UPDATE SET label = excluded.label
                """,
                (closure_date, label.strip()),
            )

    def delete_closure(self, closure_date: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM closures WHERE closure_date = ?", (closure_date,))

    def list_student_events(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        student_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """학생별 캘린더에 표시할 승단, 대회, 상담 같은 이벤트를 조회한다."""
        query = "SELECT * FROM student_events"
        conditions: list[str] = []
        params: list[Any] = []
        if year and month:
            conditions.append("event_date LIKE ?")
            params.append(f"{year:04d}-{month:02d}-%")
        if student_id:
            conditions.append("student_id = ?")
            params.append(int(student_id))
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY event_date, id"
        with self.connect() as conn:
            return self._rows(conn.execute(query, tuple(params)))

    def save_student_event(self, event: dict[str, Any]) -> int:
        """학생 이벤트를 새로 저장하거나 기존 이벤트를 수정한다."""
        now = self._now()
        values = {
            "student_id": int(event.get("student_id") or 0),
            "event_date": str(event.get("event_date") or "").strip(),
            "event_type": str(event.get("event_type") or "note").strip() or "note",
            "title": str(event.get("title") or "").strip(),
            "memo": str(event.get("memo") or "").strip(),
        }
        if values["student_id"] <= 0:
            raise ValueError("학생 선택은 필수입니다.")
        if not values["event_date"]:
            raise ValueError("이벤트 날짜는 필수입니다.")
        if not values["title"]:
            raise ValueError("이벤트 제목은 필수입니다.")

        event_id = event.get("id")
        with self.connect() as conn:
            if event_id:
                conn.execute(
                    """
                    UPDATE student_events
                       SET student_id = :student_id,
                           event_date = :event_date,
                           event_type = :event_type,
                           title = :title,
                           memo = :memo,
                           updated_at = :updated_at
                     WHERE id = :id
                    """,
                    {**values, "updated_at": now, "id": int(event_id)},
                )
                return int(event_id)

            cursor = conn.execute(
                """
                INSERT INTO student_events(
                    student_id, event_date, event_type, title, memo, created_at, updated_at
                )
                VALUES(
                    :student_id, :event_date, :event_type, :title, :memo, :created_at, :updated_at
                )
                """,
                {**values, "created_at": now, "updated_at": now},
            )
            return int(cursor.lastrowid)

    def delete_student_event(self, event_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM student_events WHERE id = ?", (int(event_id),))

    def get_settings(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = self._rows(conn.execute("SELECT key, value FROM settings"))
        return {row["key"]: row["value"] for row in rows}

    def save_settings(self, settings: dict[str, str]) -> None:
        with self.connect() as conn:
            for key, value in settings.items():
                conn.execute(
                    """
                    INSERT INTO settings(key, value) VALUES(?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, str(value)),
                )

    def export_backup(self, path: str | Path) -> None:
        data = self.to_backup_dict()
        Path(path).write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def import_backup(self, path: str | Path) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.restore_backup_dict(data)

    def to_backup_dict(self) -> dict[str, Any]:
        tables = ["students", "attendance", "student_events", "closures", "settings"]
        payload: dict[str, Any] = {
            "app": APP_DIR_NAME,
            "exported_at": self._now(),
            "tables": {},
        }
        with self.connect() as conn:
            for table in tables:
                payload["tables"][table] = self._rows(conn.execute(f"SELECT * FROM {table}"))
        return payload

    def restore_backup_dict(self, payload: dict[str, Any]) -> None:
        tables = payload.get("tables")
        if not isinstance(tables, dict):
            raise ValueError("백업 파일 형식이 올바르지 않습니다.")

        expected_tables = ["students", "attendance", "student_events", "closures", "settings"]
        
        # 1. 안전한 데이터 복원을 위해 물리 DB 백업 파일 임시 생성
        backup_path = self.db_path.with_suffix(".sqlite3.bak")
        has_original = self.db_path.exists()
        if has_original:
            try:
                shutil.copy2(self.db_path, backup_path)
            except Exception as e:
                raise RuntimeError(f"복원 준비 단계에서 임시 백업본 생성 실패: {str(e)}")

        try:
            # 2. 데이터베이스 비우고 테이블 복원 작업 시작
            with self.connect() as conn:
                for table in reversed(expected_tables):
                    conn.execute(f"DELETE FROM {table}")

                for table in expected_tables:
                    rows = tables.get(table, [])
                    if not rows:
                        continue
                    for row in rows:
                        columns = list(row.keys())
                        placeholders = ", ".join("?" for _ in columns)
                        column_sql = ", ".join(columns)
                        conn.execute(
                            f"INSERT INTO {table}({column_sql}) VALUES({placeholders})",
                            [row[column] for column in columns],
                        )
                self._ensure_default_settings(conn)
            
            # 성공했다면 백업용 임시 파일 삭제
            if backup_path.exists():
                backup_path.unlink()

        except Exception as exc:
            # 3. 오류 발생 시 원본 DB 백업본으로 강제 복원 및 복구
            if has_original and backup_path.exists():
                try:
                    shutil.copy2(backup_path, self.db_path)
                    backup_path.unlink()
                except Exception as rollback_err:
                    raise RuntimeError(f"복원 실패 후 데이터베이스 원상 복구 도중 심각한 에러 발생: {str(rollback_err)}") from exc
            raise ValueError(f"데이터 복원 도중 오류가 발생하여 이전 상태로 복구했습니다: {str(exc)}") from exc
