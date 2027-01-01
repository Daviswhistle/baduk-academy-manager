import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.billing import BillingInput, calculate_student_bill, expected_class_dates
from app.db import AcademyRepository
from app.server import billing_csv, billing_state


class BillingDateTest(unittest.TestCase):
    def test_invalid_boundaries_never_become_a_full_month(self):
        for dates in (
            {"enrollment_date": "2027-02-29"},
            {"discharge_date": "bad"},
            {"enrollment_date": "2027-01-15", "discharge_date": "2027-01-14"},
        ):
            with self.subTest(dates=dates):
                with self.assertRaises(ValueError):
                    expected_class_dates(2027, 1, "월", **dates)
                for weekdays in ("", "월"):
                    with self.assertRaises(ValueError):
                        calculate_student_bill(
                            BillingInput(1, "학생", 10000, 4, weekdays, **dates),
                            year=2027, month=1,
                        )

    def test_same_day_and_leap_day_are_inclusive(self):
        day = "2028-02-29"
        result = calculate_student_bill(
            BillingInput(1, "학생", 10000, 4, "화", day, day, {day: "present"}),
            year=2028, month=2,
        )
        self.assertEqual((result.expected_days, result.present_days, result.due_amount), (1, 1, 10000))

    def test_invalid_attendance_is_not_a_recorded_day(self):
        for status in ("present", "absent", "makeup"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "출석일"):
                calculate_student_bill(
                    BillingInput(1, "학생", 10000, 4, attendance_by_date={"2027-01-32": status}),
                    year=2027, month=1,
                )


class StoredDateTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = AcademyRepository(Path(tmp.name) / "test.sqlite3")
        self.student = {"name": "학생", "monthly_fee": 10000, "scheduled_days": 4, "class_weekdays": "월"}
        self.sid = self.repo.save_student(self.student)

    def test_invalid_saves_leave_data_intact(self):
        for field in ("enrollment_date", "discharge_date"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.repo.save_student({**self.student, "id": self.sid, field: "2027-01-32"})
        for day in ("", "2027-02-29", "20270115", "2027-01-1"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.repo.set_attendance(self.sid, day, "present")
        row = self.repo.list_students()[0]
        self.assertEqual((row["enrollment_date"], row["discharge_date"]), ("", ""))
        with self.repo.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 0)

    def test_bad_existing_boundary_blocks_total_and_export_until_repaired(self):
        self.repo.set_attendance(self.sid, "2027-01-04", "present")
        other = self.repo.save_student({**self.student, "name": "정상"})
        self.repo.set_attendance(other, "2027-01-04", "present")
        with self.repo.connect() as conn:
            conn.execute("UPDATE students SET discharge_date = 'bad' WHERE id = ?", (self.sid,))
        state = billing_state(self.repo, 2027, 1)
        rows = {row["student_id"]: row for row in state["billing"]}
        self.assertIsNone(rows[self.sid]["due_amount"])
        self.assertIn("퇴원일", rows[self.sid]["alert"])
        self.assertEqual(rows[other]["due_amount"], 2500)
        self.assertIsNone(state["summary"]["total_due"])
        with self.assertRaises(ValueError):
            billing_csv(self.repo, 2027, 1)
        self.assertEqual(rows[self.sid]["discharge_date"], "bad")
        self.repo.save_student({**self.student, "id": self.sid, "discharge_date": "2027-01-15"})
        self.assertEqual(billing_state(self.repo, 2027, 1)["summary"]["total_due"], 7500)
        self.assertIn("5000", billing_csv(self.repo, 2027, 1).decode("utf-8-sig"))

    def test_bad_attendance_can_be_corrected_without_overwriting_other_dates(self):
        invalid = "2027-01-32"
        with self.repo.connect() as conn:
            conn.execute(
                """INSERT INTO attendance(student_id, attendance_date, status, memo, created_at, updated_at)
                   VALUES(?, ?, 'present', '수업', '', '')""", (self.sid, invalid),
            )
        row = billing_state(self.repo, 2027, 1)["billing"][0]
        self.assertEqual(row["invalid_attendance_date"], invalid)
        self.assertIsNone(row["due_amount"])
        self.repo.set_attendance(self.sid, "2027-01-04", "absent")
        with self.assertRaises(ValueError):
            self.repo.correct_attendance_date(self.sid, invalid, "2027-01-04")
        with self.assertRaises(ValueError):
            self.repo.correct_attendance_date(self.sid, invalid, "2027-01-33")
        self.repo.correct_attendance_date(self.sid, invalid, "2027-01-11")
        state = billing_state(self.repo, 2027, 1)
        self.assertEqual(state["attendance"][self.sid], {"2027-01-04": "absent", "2027-01-11": "present"})
        self.assertEqual(state["attendance_details"][self.sid]["2027-01-11"]["memo"], "수업")
        self.assertEqual(state["summary"]["total_due"], 2500)
        with self.assertRaises(ValueError):
            self.repo.correct_attendance_date(self.sid, invalid, "2027-01-18")

    def test_correction_does_not_move_valid_records(self):
        self.repo.set_attendance(self.sid, "2027-01-04", "present")
        with self.assertRaisesRegex(ValueError, "잘못된 출석일만"):
            self.repo.correct_attendance_date(self.sid, "2027-01-04", "2027-01-11")
        self.assertEqual(self.repo.attendance_for_month(2027, 1)[self.sid], {"2027-01-04": "present"})
