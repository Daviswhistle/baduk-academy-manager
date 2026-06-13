import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.billing import STATUS_PRESENT
from app.db import AcademyRepository
from app.server import billing_state


class ServerStateTest(unittest.TestCase):
    def test_state_contains_billing_summary_and_weekday_labels(self):
        with TemporaryDirectory() as tmp:
            repo = AcademyRepository(Path(tmp) / "server.sqlite3")
            student_id = repo.save_student(
                {
                    "name": "김학생",
                    "guardian_name": "보호자",
                    "phone": "010",
                    "monthly_fee": 200_000,
                    "scheduled_days": 8,
                    "class_weekdays": "0,2",
                    "active": 1,
                    "memo": "",
                }
            )
            repo.set_attendance(student_id, "2026-06-01", STATUS_PRESENT, "정규 출석")
            repo.save_student_event(
                {
                    "student_id": student_id,
                    "event_date": "2026-06-03",
                    "event_type": "promotion",
                    "title": "1단 승단",
                    "memo": "원내 승단 심사",
                }
            )

            state = billing_state(repo, 2026, 6)

            self.assertEqual(state["students"][0]["class_weekdays_label"], "월,수")
            self.assertEqual(state["attendance_details"][student_id]["2026-06-01"]["memo"], "정규 출석")
            self.assertEqual(state["student_events"][0]["title"], "1단 승단")
            self.assertEqual(state["billing"][0]["present_days"], 1)
            self.assertNotIn("paid_amount", state["billing"][0])
            self.assertEqual(state["summary"]["total_due"], 22_220)
            self.assertEqual(state["summary"]["active_student_count"], 1)

    def test_backup_restore_includes_student_events(self):
        with TemporaryDirectory() as tmp:
            repo = AcademyRepository(Path(tmp) / "source.sqlite3")
            student_id = repo.save_student(
                {
                    "name": "박학생",
                    "guardian_name": "",
                    "phone": "",
                    "monthly_fee": 200_000,
                    "scheduled_days": 8,
                    "class_weekdays": "",
                    "active": 1,
                    "memo": "",
                }
            )
            repo.save_student_event(
                {
                    "student_id": student_id,
                    "event_date": "2026-06-10",
                    "event_type": "tournament",
                    "title": "시 대표 선발전",
                    "memo": "오후 참가",
                }
            )

            backup = repo.to_backup_dict()
            restored = AcademyRepository(Path(tmp) / "restored.sqlite3")
            restored.restore_backup_dict(backup)

            events = restored.list_student_events(year=2026, month=6, student_id=student_id)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["title"], "시 대표 선발전")

    def test_delete_student_removes_attendance_and_events(self):
        with TemporaryDirectory() as tmp:
            repo = AcademyRepository(Path(tmp) / "delete.sqlite3")
            student_id = repo.save_student(
                {
                    "name": "최학생",
                    "guardian_name": "",
                    "phone": "",
                    "monthly_fee": 200_000,
                    "scheduled_days": 8,
                    "class_weekdays": "",
                    "active": 1,
                    "memo": "",
                }
            )
            repo.set_attendance(student_id, "2026-06-01", STATUS_PRESENT, "")
            repo.save_student_event(
                {
                    "student_id": student_id,
                    "event_date": "2026-06-01",
                    "event_type": "note",
                    "title": "메모",
                    "memo": "",
                }
            )

            repo.delete_student(student_id)

            self.assertEqual(repo.list_students(include_inactive=True), [])
            self.assertEqual(repo.attendance_for_month(2026, 6), {})
            self.assertEqual(repo.list_student_events(year=2026, month=6), [])

    def test_restore_backup_rollback_on_failure(self):
        with TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "rollback.sqlite3"
            repo = AcademyRepository(db_file)
            
            # 원본 학생 등록
            repo.save_student(
                {
                    "name": "오리지널학생",
                    "guardian_name": "보호자",
                    "phone": "010",
                    "monthly_fee": 150_000,
                    "scheduled_days": 8,
                    "class_weekdays": "",
                    "active": 1,
                    "memo": "",
                }
            )
            
            # 잘못된 백업 파일 본체 (고의적으로 쿼리 실패 유발하도록 구성)
            malformed_backup = {
                "tables": {
                    "students": [
                        # id 필드가 문자열이거나 유효하지 않은 컬럼명을 포함
                        {"name": "새로운학생", "invalid_column": "error"}
                    ]
                }
            }
            
            # 복원 중 OperationalError/ValueError가 나는지 확인
            with self.assertRaises(Exception):
                repo.restore_backup_dict(malformed_backup)
                
            # 예외 발생 이후에도 원본 데이터가 롤백되어 멀쩡히 존재하는지 확인
            students = repo.list_students(include_inactive=True)
            self.assertEqual(len(students), 1)
            self.assertEqual(students[0]["name"], "오리지널학생")


if __name__ == "__main__":
    unittest.main()
