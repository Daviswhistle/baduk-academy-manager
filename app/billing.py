"""출석 일수 기반 청구 금액 계산 로직."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP


STATUS_PRESENT = "present"
STATUS_ABSENT = "absent"
LEGACY_STATUS_MAKEUP = "makeup"

PRESENT_ATTENDANCE_STATUSES = {STATUS_PRESENT, LEGACY_STATUS_MAKEUP}

WEEKDAY_LABELS = ("월", "화", "수", "목", "금", "토", "일")
WEEKDAY_ALIASES = {
    "월": 0,
    "mon": 0,
    "monday": 0,
    "화": 1,
    "tue": 1,
    "tuesday": 1,
    "수": 2,
    "wed": 2,
    "wednesday": 2,
    "목": 3,
    "thu": 3,
    "thursday": 3,
    "금": 4,
    "fri": 4,
    "friday": 4,
    "토": 5,
    "sat": 5,
    "saturday": 5,
    "일": 6,
    "sun": 6,
    "sunday": 6,
}


@dataclass(frozen=True)
class BillingInput:
    student_id: int
    name: str
    monthly_fee: int
    scheduled_days: int
    class_weekdays: str = ""
    enrollment_date: str = ""
    discharge_date: str = ""
    attendance_by_date: dict[str, str] | None = None


@dataclass(frozen=True)
class BillingResult:
    student_id: int
    name: str
    expected_days: int | None
    present_days: int | None
    missed_days: int | None
    extra_days: int | None
    monthly_fee: int
    due_amount: int | None
    alert: str
    invalid_attendance_date: str | None = None


class BillingDateError(ValueError):
    def __init__(self, message: str, attendance_date: str | None = None):
        super().__init__(message)
        self.attendance_date = attendance_date


def calendar_date(value: str) -> date | None:
    """월별 조회 및 달력의 키와 동일한 YYYY-MM-DD 표기만 날짜로 인정한다."""
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return day if value == day.isoformat() else None


def parse_attendance_date(value: str) -> date:
    day = calendar_date(value)
    if day is None:
        raise BillingDateError("출석일을 YYYY-MM-DD 형식의 올바른 날짜로 입력하세요.", value)
    return day


def registration_period(enrollment: str | None, discharge: str | None) -> tuple[date | None, date | None]:
    start = calendar_date(enrollment) if enrollment else None
    end = calendar_date(discharge) if discharge else None
    if enrollment and start is None:
        raise BillingDateError("입원일을 YYYY-MM-DD 형식의 올바른 날짜로 입력하세요.")
    if discharge and end is None:
        raise BillingDateError("퇴원일을 YYYY-MM-DD 형식의 올바른 날짜로 입력하세요.")
    if start and end and start > end:
        raise BillingDateError("퇴원일이 입원일보다 빠릅니다.")
    return start, end


def parse_weekdays(value: str | None) -> list[int]:
    """한국어 요일, 영문 요일, 숫자 표기를 월요일 0 기준 정수 목록으로 바꾼다."""
    if not value:
        return []

    normalized = (
        value.lower()
        .replace(",", " ")
        .replace("/", " ")
        .replace("|", " ")
        .replace("요일", "")
    )

    tokens = normalized.split()
    if not tokens and value:
        tokens = list(value.replace("요일", ""))

    weekdays: list[int] = []
    for token in tokens:
        if token in WEEKDAY_ALIASES:
            day = WEEKDAY_ALIASES[token]
        elif token.isdigit():
            raw = int(token)
            if raw < 0 or raw > 6:
                raise ValueError("요일 숫자는 월요일 0부터 일요일 6 사이여야 합니다.")
            day = raw
        else:
            # "월수금"처럼 붙여 쓴 값을 허용한다.
            split_days = [WEEKDAY_ALIASES[ch] for ch in token if ch in WEEKDAY_ALIASES]
            if not split_days or len(split_days) != len(token):
                raise ValueError(f"알 수 없는 요일 표기입니다: {token}")
            for split_day in split_days:
                if split_day not in weekdays:
                    weekdays.append(split_day)
            continue

        if day not in weekdays:
            weekdays.append(day)

    return sorted(weekdays)


def format_weekdays(value: str | None) -> str:
    """저장된 요일 값을 화면에 보여줄 한국어 표기로 정리한다."""
    return ",".join(WEEKDAY_LABELS[day] for day in parse_weekdays(value))


def iter_month_dates(year: int, month: int) -> list[date]:
    """지정 월의 모든 날짜를 반환한다."""
    last_day = monthrange(year, month)[1]
    start = date(year, month, 1)
    return [start + timedelta(days=offset) for offset in range(last_day)]


def expected_class_dates(
    year: int,
    month: int,
    class_weekdays: str | None,
    closure_dates: set[str] | None = None,
    enrollment_date: str | None = None,
    discharge_date: str | None = None,
) -> list[date]:
    """요일 스케줄이 있는 학생의 해당 월 예정 수업일을 계산한다.

    입원일(enrollment_date)이 있으면 그 날짜 이후부터,
    퇴원일(discharge_date)이 있으면 그 날짜 이전까지만 수업일로 계산한다.
    """
    enroll_d, discharge_d = registration_period(enrollment_date, discharge_date)
    days = _registered_dates(iter_month_dates(year, month), enroll_d, discharge_d)
    return _class_dates(days, class_weekdays, closure_dates)


def _registered_dates(days: list[date], start: date | None, end: date | None) -> list[date]:
    return [day for day in days if (not start or day >= start) and (not end or day <= end)]


def _class_dates(days: list[date], class_weekdays: str | None, closure_dates: set[str] | None) -> list[date]:
    weekdays = set(parse_weekdays(class_weekdays))
    closures = closure_dates or set()
    return [day for day in days if day.weekday() in weekdays and day.isoformat() not in closures]


def round_currency(amount: Decimal, unit: int) -> int:
    """청구 금액을 지정 단위로 반올림한다."""
    if unit <= 1:
        return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    rounded_units = (amount / Decimal(unit)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(rounded_units * unit)


def calculate_student_bill(
    bill_input: BillingInput,
    *,
    year: int,
    month: int,
    closure_dates: set[str] | None = None,
    rounding_unit: int = 10,
) -> BillingResult:
    """한 학생의 월 청구 금액을 계산한다.

    요일 스케줄이 있으면 해당 월의 실제 예정 수업일을 기준으로 삼고, 없으면
    학생 정보에 저장된 월 기준 일수를 사용한다. 이때 학생의 입원일과 퇴원일
    범위 내의 수업일만 분모(예정일수) 및 분자(출석일수) 계산에 반영한다.
    요일 스케줄이 없고 월 기준 일수만 기입된 경우에는 월중 등록 기간 비율에 비례해 기준 일수를 보정한다.
    """
    attendance_by_date = bill_input.attendance_by_date or {}
    month_prefix = f"{year:04d}-{month:02d}-"
    enroll_d, discharge_d = registration_period(bill_input.enrollment_date, bill_input.discharge_date)

    # 등록 기간 내의 날짜 비율 계산 (일할 계산 보정용)
    month_dates = iter_month_dates(year, month)
    total_days_count = len(month_dates)
    registered_dates = _registered_dates(month_dates, enroll_d, discharge_d)
    registered_days_count = len(registered_dates)
    expected_dates = _class_dates(registered_dates, bill_input.class_weekdays, closure_dates)
    if expected_dates:
        expected_days = len(expected_dates)
    else:
        raw_scheduled = max(0, bill_input.scheduled_days)
        # 입원일/퇴원일이 등록되어 해당 월 일부만 수강한 경우 기준 수업일을 일할 비례 보정
        if (enroll_d or discharge_d) and registered_days_count < total_days_count:
            ratio = Decimal(registered_days_count) / Decimal(total_days_count)
            expected_days = int((Decimal(raw_scheduled) * ratio).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        else:
            expected_days = raw_scheduled

    # 실제 등록 기간 내에 등원한 출석 기록만 집계
    present_days = 0
    recorded_days = 0
    for day_str, status in attendance_by_date.items():
        if not day_str.startswith(month_prefix):
            continue
        day_d = parse_attendance_date(day_str)
        recorded_days += 1
        if status in PRESENT_ATTENDANCE_STATUSES and day_d in registered_dates:
            present_days += 1

    if expected_days <= 0:
        due_amount = 0
        missed_days = 0
        extra_days = present_days
        alert = "기준일수 없음"
    else:
        billed_attendance_days = min(present_days, expected_days)
        missed_days = max(expected_days - billed_attendance_days, 0)
        extra_days = max(present_days - expected_days, 0)
        due = Decimal(max(0, bill_input.monthly_fee)) * Decimal(billed_attendance_days)
        due_amount = round_currency(due / Decimal(expected_days), rounding_unit)

        if recorded_days == 0:
            alert = "출석 미입력"
        elif missed_days > 0:
            alert = "공제 대상"
        elif extra_days > 0:
            alert = "초과 출석"
        else:
            alert = ""

    return BillingResult(
        student_id=bill_input.student_id,
        name=bill_input.name,
        expected_days=expected_days,
        present_days=present_days,
        missed_days=missed_days,
        extra_days=extra_days,
        monthly_fee=max(0, bill_input.monthly_fee),
        due_amount=due_amount,
        alert=alert,
    )


def stored_student_bill(
    student: dict,
    attendance: dict[str, str],
    *,
    year: int,
    month: int,
    closure_dates: set[str],
    rounding_unit: int,
) -> BillingResult:
    """잘못된 과거 자료가 있어도 나머지 학생의 계산과 편집은 유지한다."""
    data = BillingInput(
        student_id=int(student["id"]),
        name=student["name"],
        monthly_fee=int(student["monthly_fee"]),
        scheduled_days=int(student["scheduled_days"]),
        class_weekdays=student["class_weekdays"],
        enrollment_date=student["enrollment_date"],
        discharge_date=student["discharge_date"],
        attendance_by_date=attendance,
    )
    try:
        return calculate_student_bill(
            data, year=year, month=month, closure_dates=closure_dates, rounding_unit=rounding_unit
        )
    except BillingDateError as exc:
        return BillingResult(
            student_id=data.student_id, name=data.name, monthly_fee=data.monthly_fee,
            expected_days=None, present_days=None, missed_days=None, extra_days=None,
            due_amount=None, alert=str(exc), invalid_attendance_date=exc.attendance_date,
        )
