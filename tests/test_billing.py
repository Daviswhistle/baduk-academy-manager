import unittest

from app.billing import (
    STATUS_ABSENT,
    STATUS_PRESENT,
    BillingInput,
    calculate_student_bill,
    expected_class_dates,
    parse_weekdays,
)


class BillingTest(unittest.TestCase):
    def test_prorates_when_student_attends_less_than_scheduled(self):
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=8,
                attendance_by_date={
                    "2026-06-01": STATUS_PRESENT,
                    "2026-06-02": STATUS_PRESENT,
                    "2026-06-03": STATUS_PRESENT,
                    "2026-06-04": STATUS_PRESENT,
                    "2026-06-05": STATUS_PRESENT,
                    "2026-06-06": STATUS_PRESENT,
                },
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.expected_days, 8)
        self.assertEqual(result.present_days, 6)
        self.assertEqual(result.missed_days, 2)
        self.assertEqual(result.due_amount, 150_000)
        self.assertEqual(result.alert, "공제 대상")

    def test_rounds_fractional_won_to_configured_unit(self):
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=100_000,
                scheduled_days=3,
                attendance_by_date={
                    "2026-06-01": STATUS_PRESENT,
                    "2026-06-02": STATUS_PRESENT,
                    "2026-06-03": STATUS_ABSENT,
                },
            ),
            year=2026,
            month=6,
            rounding_unit=10,
        )

        self.assertEqual(result.due_amount, 66_670)

    def test_weekday_schedule_uses_actual_calendar_and_closures(self):
        class_dates = expected_class_dates(
            2026,
            6,
            "월,수",
            closure_dates={"2026-06-03"},
        )

        self.assertEqual(len(class_dates), 8)
        self.assertNotIn("2026-06-03", {day.isoformat() for day in class_dates})

    def test_extra_attendance_is_capped_at_expected_days(self):
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=2,
                attendance_by_date={
                    "2026-06-01": STATUS_PRESENT,
                    "2026-06-02": STATUS_PRESENT,
                    "2026-06-03": STATUS_PRESENT,
                },
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.present_days, 3)
        self.assertEqual(result.extra_days, 1)
        self.assertEqual(result.due_amount, 200_000)
        self.assertEqual(result.alert, "초과 출석")

    def test_legacy_makeup_status_is_treated_as_attendance(self):
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=2,
                attendance_by_date={
                    "2026-06-01": STATUS_PRESENT,
                    "2026-06-02": "makeup",
                },
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.present_days, 2)
        self.assertEqual(result.due_amount, 200_000)

    def test_parse_weekdays_accepts_compact_korean_text(self):
        self.assertEqual(parse_weekdays("월수금"), [0, 2, 4])

    def test_empty_month_is_flagged_as_unrecorded_attendance(self):
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=8,
                attendance_by_date={},
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.due_amount, 0)
        self.assertEqual(result.alert, "출석 미입력")

    def test_enrollment_and_discharge_prorates_expected_days_with_weekday_schedule(self):
        # 2026년 6월 (30일): 6월 15일에 입원한 경우 월수 스케줄
        # 15일 이후 월(15, 22, 29), 수(17, 24) -> 총 5일 예정
        # 입원 이전 날짜(6월 8일)의 출석 기록은 무시되어야 함.
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=8,
                class_weekdays="월,수",
                enrollment_date="2026-06-15",
                attendance_by_date={
                    "2026-06-08": STATUS_PRESENT, # 입원 전 출석 (무시되어야 함)
                    "2026-06-15": STATUS_PRESENT,
                    "2026-06-17": STATUS_PRESENT,
                    "2026-06-22": STATUS_PRESENT,
                },
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.expected_days, 5)
        self.assertEqual(result.present_days, 3)  # 6월 8일 출석은 빠짐
        self.assertEqual(result.missed_days, 2)   # 5 - 3 = 2
        self.assertEqual(result.due_amount, 120_000) # 200,000 * 3 / 5 = 120,000

    def test_enrollment_and_discharge_prorates_expected_days_without_weekday_schedule(self):
        # 2026년 6월 (30일): 요일 스케줄 없음, 월 기준 8일
        # 6월 16일에 입원한 경우 등록 일수는 15일 (16~30일)
        # expected_days = round(8 * 15 / 30) = 4일
        result = calculate_student_bill(
            BillingInput(
                student_id=1,
                name="김학생",
                monthly_fee=200_000,
                scheduled_days=8,
                enrollment_date="2026-06-16",
                attendance_by_date={
                    "2026-06-20": STATUS_PRESENT,
                    "2026-06-22": STATUS_PRESENT,
                },
            ),
            year=2026,
            month=6,
        )

        self.assertEqual(result.expected_days, 4)
        self.assertEqual(result.present_days, 2)
        self.assertEqual(result.due_amount, 100_000) # 200,000 * 2 / 4 = 100,000


if __name__ == "__main__":
    unittest.main()
