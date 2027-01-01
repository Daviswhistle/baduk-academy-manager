"""로컬 브라우저 UI를 제공하는 표준 라이브러리 HTTP 서버."""

from __future__ import annotations

import argparse
import csv
import io
import json
import mimetypes
import socket
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .billing import STATUS_ABSENT, STATUS_PRESENT, BillingDateError, format_weekdays, stored_student_bill
from .db import AcademyRepository


if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ROOT = Path(sys._MEIPASS)
else:
    ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = ROOT / "web"


def month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def billing_state(repo: AcademyRepository, year: int, month: int) -> dict[str, object]:
    settings = repo.get_settings()
    students = [serialize_student(student) for student in repo.list_students(include_inactive=True)]
    active_students = [student for student in students if int(student["active"])]
    attendance = repo.attendance_for_month(year, month)
    attendance_details = repo.attendance_details_for_month(year, month)
    closures = repo.list_closures(year=year, month=month)
    student_events = repo.list_student_events(year=year, month=month)
    closure_dates = {row["closure_date"] for row in closures}
    rounding_unit = int(settings.get("rounding_unit", "10") or "10")

    billing_rows: list[dict[str, object]] = []
    for student in active_students:
        student_id = int(student["id"])
        result = stored_student_bill(
            student,
            attendance.get(student_id, {}),
            year=year,
            month=month,
            closure_dates=closure_dates,
            rounding_unit=rounding_unit,
        )
        row = {
            "student_id": student_id,
            "name": result.name,
            "guardian_name": student["guardian_name"],
            "phone": student["phone"],
            "class_weekdays": student["class_weekdays"],
            "class_weekdays_label": format_weekdays(student["class_weekdays"]) if student["class_weekdays"] else "",
            "enrollment_date": str(student.get("enrollment_date") or ""),
            "discharge_date": str(student.get("discharge_date") or ""),
            "expected_days": result.expected_days,
            "present_days": result.present_days,
            "missed_days": result.missed_days,
            "extra_days": result.extra_days,
            "monthly_fee": result.monthly_fee,
            "due_amount": result.due_amount,
            "alert": result.alert,
            "invalid_attendance_date": result.invalid_attendance_date,
        }
        billing_rows.append(row)

    complete = all(row["due_amount"] is not None for row in billing_rows)
    summary = {
        "total_due": sum(int(row["due_amount"]) for row in billing_rows) if complete else None,
        "deduction_count": sum(1 for row in billing_rows if row["alert"] == "공제 대상"),
        "unrecorded_count": sum(1 for row in billing_rows if row["alert"] == "출석 미입력"),
        "active_student_count": len(active_students),
    }

    return {
        "year": year,
        "month": month,
        "settings": settings,
        "students": students,
        "active_students": active_students,
        "closures": closures,
        "attendance": attendance,
        "attendance_details": attendance_details,
        "student_events": student_events,
        "billing": billing_rows,
        "summary": summary,
        "month_key": month_key(year, month),
    }


def billing_csv(repo: AcademyRepository, year: int, month: int) -> bytes:
    state = billing_state(repo, year, month)
    if state["summary"]["total_due"] is None:
        raise BillingDateError("청구 목록의 날짜 오류를 수정한 뒤 내보내세요.")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "월",
            "학생",
            "보호자",
            "연락처",
            "기준일수",
            "출석일수",
            "공제일수",
            "월수강료",
            "청구액",
            "상태",
        ]
    )
    for row in state["billing"]:
        writer.writerow(
            [
                state["month_key"],
                row["name"],
                row["guardian_name"],
                row["phone"],
                row["expected_days"],
                row["present_days"],
                row["missed_days"],
                row["monthly_fee"],
                row["due_amount"],
                row["alert"],
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def serialize_student(student: dict[str, object]) -> dict[str, object]:
    serialized = dict(student)
    class_weekdays = str(serialized.get("class_weekdays") or "")
    serialized["class_weekdays_label"] = format_weekdays(class_weekdays) if class_weekdays else ""
    return serialized


class AcademyHandler(BaseHTTPRequestHandler):
    repo: AcademyRepository

    def log_message(self, format: str, *args: object) -> None:
        sys.stderr.write("[baduk] " + format % args + "\n")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.handle_api_get(parsed)
            return
        self.serve_static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.handle_api_post(parsed)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.handle_api_delete(parsed)

    def read_json(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def handle_api_get(self, parsed) -> None:
        query = parse_qs(parsed.query)
        year = int(query.get("year", ["0"])[0] or "0")
        month = int(query.get("month", ["0"])[0] or "0")

        if parsed.path == "/api/state":
            self.send_json(billing_state(self.repo, year, month))
            return
        if parsed.path == "/api/export/billing.csv":
            try:
                body = billing_csv(self.repo, year, month)
            except BillingDateError as exc:
                self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self.send_bytes(body, "text/csv; charset=utf-8", f"baduk_billing_{year:04d}-{month:02d}.csv")
            return
        if parsed.path == "/api/backup.json":
            from datetime import date
            body = json.dumps(self.repo.to_backup_dict(), ensure_ascii=False, indent=2).encode("utf-8")
            filename = f"baduk_academy_backup_{date.today().isoformat()}.json"
            self.send_bytes(body, "application/json; charset=utf-8", filename)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def handle_api_post(self, parsed) -> None:
        try:
            payload = self.read_json()
            if parsed.path == "/api/students":
                student_id = self.repo.save_student(payload)
                self.send_json({"ok": True, "student_id": student_id})
                return
            if parsed.path == "/api/students/active":
                self.repo.set_student_active(int(payload["student_id"]), bool(payload["active"]))
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/attendance":
                date_value = str(payload["date"])
                status = str(payload["status"])
                if status not in {STATUS_PRESENT, STATUS_ABSENT}:
                    raise ValueError("출석 상태는 출석 또는 결석만 저장할 수 있습니다.")
                memo = str(payload.get("memo", ""))
                for student_id in payload.get("student_ids", []):
                    self.repo.set_attendance(int(student_id), date_value, status, memo)
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/attendance/date":
                self.repo.correct_attendance_date(int(payload["student_id"]), payload["original"], payload["date"])
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/settings":
                self.repo.save_settings({key: str(value) for key, value in payload.items()})
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/closures":
                self.repo.save_closure(str(payload["closure_date"]), str(payload.get("label", "")))
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/student-events":
                event_id = self.repo.save_student_event(payload)
                self.send_json({"ok": True, "event_id": event_id})
                return
            if parsed.path == "/api/restore":
                self.repo.restore_backup_dict(payload)
                self.send_json({"ok": True})
                return
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def handle_api_delete(self, parsed) -> None:
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/api/attendance":
                self.repo.delete_attendance(int(query["student_id"][0]), query["date"][0])
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/students":
                self.repo.delete_student(int(query["id"][0]))
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/closures":
                self.repo.delete_closure(query["date"][0])
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/student-events":
                self.repo.delete_student_event(int(query["id"][0]))
                self.send_json({"ok": True})
                return
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def serve_static(self, request_path: str) -> None:
        relative = "index.html" if request_path in ("", "/") else request_path.lstrip("/")
        path = (WEB_ROOT / relative).resolve()
        if WEB_ROOT not in path.parents and path != WEB_ROOT:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_bytes(body, content_type)


def choose_port(preferred_port: int) -> int:
    for port in range(preferred_port, preferred_port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("사용 가능한 로컬 포트를 찾지 못했습니다.")


def main() -> None:
    parser = argparse.ArgumentParser(description="바둑학원 출석 청구 관리 웹 UI")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=str, default=None)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    port = choose_port(args.port)
    handler = type("BoundAcademyHandler", (AcademyHandler,), {})
    handler.repo = AcademyRepository(args.db)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"바둑학원 출석 청구 관리: {url}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
