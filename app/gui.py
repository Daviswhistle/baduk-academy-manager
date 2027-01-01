"""Tkinter 기반 데스크톱 화면."""

from __future__ import annotations

import csv
import tempfile
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .billing import (
    STATUS_ABSENT,
    STATUS_PRESENT,
    BillingResult,
    stored_student_bill,
    format_weekdays,
    parse_weekdays,
)
from .db import AcademyRepository


STATUS_LABELS = {
    STATUS_PRESENT: "출석",
    STATUS_ABSENT: "결석",
}


def money(value: int) -> str:
    return f"{int(value):,}원"


def month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def validate_date(value: str) -> str:
    return datetime.strptime(value, "%Y-%m-%d").date().isoformat()


class AcademyApp:
    """학원 운영자가 쓰는 단일 창 애플리케이션."""

    def __init__(self, root: tk.Tk, repo: AcademyRepository) -> None:
        self.root = root
        self.repo = repo
        today = date.today()

        self.year_var = tk.IntVar(value=today.year)
        self.month_var = tk.IntVar(value=today.month)
        self.attendance_date_var = tk.StringVar(value=today.isoformat())
        self.show_inactive_var = tk.BooleanVar(value=False)
        self.selected_student_id: int | None = None
        self.billing_results: dict[int, BillingResult] = {}

        self.student_name_var = tk.StringVar()
        self.guardian_var = tk.StringVar()
        self.phone_var = tk.StringVar()
        self.monthly_fee_var = tk.StringVar(value="200000")
        self.scheduled_days_var = tk.StringVar(value="8")
        self.enrollment_date_var = tk.StringVar()
        self.discharge_date_var = tk.StringVar()
        self.student_active_var = tk.BooleanVar(value=True)
        self.weekday_vars = [tk.BooleanVar(value=False) for _ in range(7)]

        self.closure_date_var = tk.StringVar(value=today.isoformat())
        self.closure_label_var = tk.StringVar()

        settings = self.repo.get_settings()
        self.academy_name_var = tk.StringVar(value=settings.get("academy_name", "바둑학원"))
        self.rounding_unit_var = tk.StringVar(value=settings.get("rounding_unit", "10"))

        self.root.title("바둑학원 출석 청구 관리")
        self.root.geometry("1180x760")
        self.root.minsize(980, 640)
        self._configure_style()
        self._build()
        self.refresh_all()

    def _configure_style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", rowheight=28)
        style.configure("TButton", padding=(10, 6))
        style.configure("TLabel", padding=(0, 2))
        style.configure("Header.TLabel", font=("맑은 고딕", 12, "bold"))

    def _build(self) -> None:
        root_frame = ttk.Frame(self.root, padding=10)
        root_frame.pack(fill="both", expand=True)

        top = ttk.Frame(root_frame)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text="바둑학원 출석 청구 관리", style="Header.TLabel").pack(side="left")
        ttk.Label(top, text=f"데이터: {self.repo.db_path}").pack(side="right")

        self.notebook = ttk.Notebook(root_frame)
        self.notebook.pack(fill="both", expand=True)

        self._build_billing_tab()
        self._build_attendance_tab()
        self._build_students_tab()
        self._build_settings_tab()

    def _build_billing_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="월별 청구")

        controls = ttk.Frame(tab)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Label(controls, text="연도").pack(side="left")
        ttk.Spinbox(controls, from_=2020, to=2100, textvariable=self.year_var, width=7).pack(side="left", padx=(4, 10))
        ttk.Label(controls, text="월").pack(side="left")
        ttk.Spinbox(controls, from_=1, to=12, textvariable=self.month_var, width=5).pack(side="left", padx=(4, 10))
        ttk.Button(controls, text="새로고침", command=self.refresh_billing).pack(side="left", padx=2)
        ttk.Button(controls, text="CSV 내보내기", command=self.export_billing_csv).pack(side="left", padx=2)

        columns = (
            "name",
            "guardian",
            "phone",
            "expected",
            "present",
            "missed",
            "fee",
            "due",
            "alert",
        )
        self.billing_tree = ttk.Treeview(tab, columns=columns, show="headings", selectmode="browse")
        headings = {
            "name": "학생",
            "guardian": "보호자",
            "phone": "연락처",
            "expected": "기준",
            "present": "출석",
            "missed": "공제",
            "fee": "월수강료",
            "due": "청구액",
            "alert": "상태",
        }
        widths = {
            "name": 110,
            "guardian": 90,
            "phone": 125,
            "expected": 55,
            "present": 55,
            "missed": 55,
            "fee": 95,
            "due": 95,
            "alert": 100,
        }
        for column in columns:
            self.billing_tree.heading(column, text=headings[column])
            self.billing_tree.column(column, width=widths[column], anchor="center")
        self.billing_tree.pack(fill="both", expand=True)

    def _build_attendance_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="출석 입력")

        controls = ttk.Frame(tab)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Label(controls, text="날짜").pack(side="left")
        ttk.Entry(controls, textvariable=self.attendance_date_var, width=12).pack(side="left", padx=(4, 4))
        ttk.Button(controls, text="전날", command=lambda: self.shift_attendance_date(-1)).pack(side="left", padx=2)
        ttk.Button(controls, text="오늘", command=self.set_attendance_today).pack(side="left", padx=2)
        ttk.Button(controls, text="다음날", command=lambda: self.shift_attendance_date(1)).pack(side="left", padx=2)
        ttk.Button(controls, text="조회", command=self.refresh_attendance).pack(side="left", padx=2)
        ttk.Button(controls, text="선택 출석", command=lambda: self.set_selected_attendance(STATUS_PRESENT)).pack(side="left", padx=(14, 2))
        ttk.Button(controls, text="선택 결석", command=lambda: self.set_selected_attendance(STATUS_ABSENT)).pack(side="left", padx=2)
        ttk.Button(controls, text="기록 삭제", command=self.delete_selected_attendance).pack(side="left", padx=2)

        memo_frame = ttk.Frame(tab)
        memo_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(memo_frame, text="메모").pack(side="left")
        self.attendance_memo_var = tk.StringVar()
        ttk.Entry(memo_frame, textvariable=self.attendance_memo_var).pack(side="left", fill="x", expand=True, padx=(4, 0))

        columns = ("name", "guardian", "phone", "weekdays", "status", "memo")
        self.attendance_tree = ttk.Treeview(tab, columns=columns, show="headings", selectmode="extended")
        headings = {
            "name": "학생",
            "guardian": "보호자",
            "phone": "연락처",
            "weekdays": "요일",
            "status": "상태",
            "memo": "메모",
        }
        widths = {"name": 130, "guardian": 100, "phone": 130, "weekdays": 120, "status": 110, "memo": 320}
        for column in columns:
            self.attendance_tree.heading(column, text=headings[column])
            self.attendance_tree.column(column, width=widths[column], anchor="center")
        self.attendance_tree.pack(fill="both", expand=True)

    def _build_students_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="학생 관리")

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=2)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        list_frame = ttk.Frame(body)
        list_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        columns = ("name", "guardian", "phone", "fee", "scheduled", "weekdays", "active")
        self.student_tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        headings = {
            "name": "학생",
            "guardian": "보호자",
            "phone": "연락처",
            "fee": "월수강료",
            "scheduled": "월기준",
            "weekdays": "요일",
            "active": "상태",
        }
        widths = {"name": 120, "guardian": 90, "phone": 125, "fee": 95, "scheduled": 70, "weekdays": 110, "active": 70}
        for column in columns:
            self.student_tree.heading(column, text=headings[column])
            self.student_tree.column(column, width=widths[column], anchor="center")
        self.student_tree.pack(fill="both", expand=True)
        self.student_tree.bind("<<TreeviewSelect>>", self.on_student_selected)

        list_controls = ttk.Frame(list_frame)
        list_controls.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(
            list_controls,
            text="비활성 포함",
            variable=self.show_inactive_var,
            command=self.refresh_students,
        ).pack(side="left")
        ttk.Button(list_controls, text="새 학생", command=self.clear_student_form).pack(side="right")

        form = ttk.Frame(body)
        form.grid(row=0, column=1, sticky="nsew")
        form.columnconfigure(1, weight=1)

        row = 0
        for label, variable in (
            ("학생 이름", self.student_name_var),
            ("보호자", self.guardian_var),
            ("연락처", self.phone_var),
            ("월수강료", self.monthly_fee_var),
            ("월 기준일수", self.scheduled_days_var),
            ("입원일 (YYYY-MM-DD)", self.enrollment_date_var),
            ("퇴원일 (YYYY-MM-DD)", self.discharge_date_var),
        ):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Entry(form, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3)
            row += 1

        ttk.Label(form, text="수업 요일").grid(row=row, column=0, sticky="nw", pady=3)
        weekday_frame = ttk.Frame(form)
        weekday_frame.grid(row=row, column=1, sticky="w", pady=3)
        for index, label in enumerate(("월", "화", "수", "목", "금", "토", "일")):
            ttk.Checkbutton(weekday_frame, text=label, variable=self.weekday_vars[index]).pack(side="left")
        row += 1

        ttk.Label(form, text="메모").grid(row=row, column=0, sticky="nw", pady=3)
        self.student_memo = tk.Text(form, height=6, wrap="word")
        self.student_memo.grid(row=row, column=1, sticky="nsew", pady=3)
        form.rowconfigure(row, weight=1)
        row += 1

        ttk.Checkbutton(form, text="활성", variable=self.student_active_var).grid(row=row, column=1, sticky="w", pady=3)
        row += 1

        buttons = ttk.Frame(form)
        buttons.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(buttons, text="저장", command=self.save_student).pack(side="left")
        ttk.Button(buttons, text="비활성 처리", command=lambda: self.set_selected_student_active(False)).pack(side="left", padx=4)
        ttk.Button(buttons, text="활성 복구", command=lambda: self.set_selected_student_active(True)).pack(side="left", padx=4)
        ttk.Button(buttons, text="삭제", command=self.delete_selected_student).pack(side="left", padx=4)

    def _build_settings_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="설정/백업")
        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(1, weight=1)

        settings_frame = ttk.LabelFrame(tab, text="기본 설정", padding=8)
        settings_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 8))
        settings_frame.columnconfigure(1, weight=1)
        ttk.Label(settings_frame, text="학원명").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(settings_frame, textvariable=self.academy_name_var).grid(row=0, column=1, sticky="ew", pady=3)
        ttk.Label(settings_frame, text="반올림 단위").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Combobox(
            settings_frame,
            textvariable=self.rounding_unit_var,
            values=("1", "10", "100", "1000"),
            width=8,
            state="readonly",
        ).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Button(settings_frame, text="설정 저장", command=self.save_settings).grid(row=2, column=1, sticky="w", pady=(8, 0))

        closure_frame = ttk.LabelFrame(tab, text="휴원일", padding=8)
        closure_frame.grid(row=0, column=1, rowspan=2, sticky="nsew")
        closure_frame.columnconfigure(0, weight=1)
        closure_frame.rowconfigure(2, weight=1)

        closure_controls = ttk.Frame(closure_frame)
        closure_controls.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(closure_controls, text="날짜").pack(side="left")
        ttk.Entry(closure_controls, textvariable=self.closure_date_var, width=12).pack(side="left", padx=(4, 8))
        ttk.Label(closure_controls, text="사유").pack(side="left")
        ttk.Entry(closure_controls, textvariable=self.closure_label_var, width=18).pack(side="left", padx=(4, 8))
        ttk.Button(closure_controls, text="저장", command=self.save_closure).pack(side="left", padx=2)
        ttk.Button(closure_controls, text="삭제", command=self.delete_selected_closure).pack(side="left", padx=2)

        columns = ("date", "label")
        self.closure_tree = ttk.Treeview(closure_frame, columns=columns, show="headings", selectmode="browse")
        self.closure_tree.heading("date", text="날짜")
        self.closure_tree.heading("label", text="사유")
        self.closure_tree.column("date", width=120, anchor="center")
        self.closure_tree.column("label", width=220, anchor="w")
        self.closure_tree.grid(row=2, column=0, sticky="nsew")

        backup_frame = ttk.LabelFrame(tab, text="데이터", padding=8)
        backup_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        ttk.Button(backup_frame, text="백업 저장", command=self.backup_data).pack(anchor="w", pady=3)
        ttk.Button(backup_frame, text="백업 복원", command=self.restore_data).pack(anchor="w", pady=3)
        ttk.Button(backup_frame, text="DB 폴더 열기", command=self.open_data_folder).pack(anchor="w", pady=3)

    def refresh_all(self) -> None:
        self.refresh_students()
        self.refresh_attendance()
        self.refresh_closures()
        self.refresh_billing()

    def refresh_students(self) -> None:
        self.student_tree.delete(*self.student_tree.get_children())
        for student in self.repo.list_students(include_inactive=self.show_inactive_var.get()):
            weekdays = format_weekdays(student["class_weekdays"]) if student["class_weekdays"] else ""
            self.student_tree.insert(
                "",
                "end",
                iid=str(student["id"]),
                values=(
                    student["name"],
                    student["guardian_name"],
                    student["phone"],
                    money(student["monthly_fee"]),
                    student["scheduled_days"],
                    weekdays,
                    "활성" if student["active"] else "비활성",
                ),
            )

    def clear_student_form(self) -> None:
        self.selected_student_id = None
        self.student_name_var.set("")
        self.guardian_var.set("")
        self.phone_var.set("")
        self.monthly_fee_var.set("200000")
        self.scheduled_days_var.set("8")
        self.enrollment_date_var.set("")
        self.discharge_date_var.set("")
        self.student_active_var.set(True)
        for var in self.weekday_vars:
            var.set(False)
        self.student_memo.delete("1.0", "end")
        self.student_tree.selection_remove(self.student_tree.selection())

    def on_student_selected(self, _event: tk.Event) -> None:
        selection = self.student_tree.selection()
        if not selection:
            return
        student_id = int(selection[0])
        students = {
            int(student["id"]): student
            for student in self.repo.list_students(include_inactive=True)
        }
        student = students.get(student_id)
        if not student:
            return

        self.selected_student_id = student_id
        self.student_name_var.set(student["name"])
        self.guardian_var.set(student["guardian_name"])
        self.phone_var.set(student["phone"])
        self.monthly_fee_var.set(str(student["monthly_fee"]))
        self.scheduled_days_var.set(str(student["scheduled_days"]))
        self.enrollment_date_var.set(student["enrollment_date"])
        self.discharge_date_var.set(student["discharge_date"])
        self.student_active_var.set(bool(student["active"]))
        selected_weekdays = set(parse_weekdays(student["class_weekdays"]))
        for index, var in enumerate(self.weekday_vars):
            var.set(index in selected_weekdays)
        self.student_memo.delete("1.0", "end")
        self.student_memo.insert("1.0", student["memo"])

    def save_student(self) -> None:
        try:
            weekdays = ",".join(str(index) for index, var in enumerate(self.weekday_vars) if var.get())
            self.repo.save_student(
                {
                    "id": self.selected_student_id,
                    "name": self.student_name_var.get(),
                    "guardian_name": self.guardian_var.get(),
                    "phone": self.phone_var.get(),
                    "monthly_fee": int(self.monthly_fee_var.get() or 0),
                    "scheduled_days": int(self.scheduled_days_var.get() or 0),
                    "class_weekdays": weekdays,
                    "enrollment_date": self.enrollment_date_var.get(),
                    "discharge_date": self.discharge_date_var.get(),
                    "active": 1 if self.student_active_var.get() else 0,
                    "memo": self.student_memo.get("1.0", "end").strip(),
                }
            )
        except Exception as exc:
            messagebox.showerror("저장 실패", str(exc))
            return

        self.clear_student_form()
        self.refresh_students()
        self.refresh_attendance()
        self.refresh_billing()

    def set_selected_student_active(self, active: bool) -> None:
        if self.selected_student_id is None:
            messagebox.showinfo("선택 필요", "학생을 선택하세요.")
            return
        self.repo.set_student_active(self.selected_student_id, active)
        self.refresh_students()
        self.refresh_attendance()
        self.refresh_billing()

    def delete_selected_student(self) -> None:
        if self.selected_student_id is None:
            messagebox.showinfo("선택 필요", "학생을 선택하세요.")
            return
        if not messagebox.askyesno("삭제 확인", "학생과 연결된 출석, 이벤트 기록을 함께 삭제합니다. 계속할까요?"):
            return
        self.repo.delete_student(self.selected_student_id)
        self.clear_student_form()
        self.refresh_students()
        self.refresh_attendance()
        self.refresh_billing()

    def set_attendance_today(self) -> None:
        self.attendance_date_var.set(date.today().isoformat())
        self.refresh_attendance()

    def shift_attendance_date(self, days: int) -> None:
        try:
            current = datetime.strptime(self.attendance_date_var.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("날짜 오류", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
            return
        self.attendance_date_var.set((current + timedelta(days=days)).isoformat())
        self.refresh_attendance()

    def refresh_attendance(self) -> None:
        try:
            attendance_date = validate_date(self.attendance_date_var.get())
        except ValueError:
            messagebox.showerror("날짜 오류", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
            return

        records = self.repo.attendance_for_date(attendance_date)
        self.attendance_tree.delete(*self.attendance_tree.get_children())
        for student in self.repo.list_students():
            record = records.get(int(student["id"]))
            status = STATUS_LABELS.get(record["status"], "") if record else ""
            memo = record["memo"] if record else ""
            self.attendance_tree.insert(
                "",
                "end",
                iid=str(student["id"]),
                values=(
                    student["name"],
                    student["guardian_name"],
                    student["phone"],
                    format_weekdays(student["class_weekdays"]) if student["class_weekdays"] else "",
                    status,
                    memo,
                ),
            )

    def set_selected_attendance(self, status: str) -> None:
        selection = self.attendance_tree.selection()
        if not selection:
            messagebox.showinfo("선택 필요", "학생을 선택하세요.")
            return
        try:
            attendance_date = validate_date(self.attendance_date_var.get())
        except ValueError:
            messagebox.showerror("날짜 오류", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
            return

        memo = self.attendance_memo_var.get().strip()
        for item in selection:
            self.repo.set_attendance(int(item), attendance_date, status, memo)
        self.refresh_attendance()
        self.refresh_billing()

    def delete_selected_attendance(self) -> None:
        selection = self.attendance_tree.selection()
        if not selection:
            messagebox.showinfo("선택 필요", "학생을 선택하세요.")
            return
        try:
            attendance_date = validate_date(self.attendance_date_var.get())
        except ValueError:
            messagebox.showerror("날짜 오류", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
            return
        for item in selection:
            self.repo.delete_attendance(int(item), attendance_date)
        self.refresh_attendance()
        self.refresh_billing()

    def _current_billing_context(self) -> tuple[int, int, str, int]:
        year = int(self.year_var.get())
        month = int(self.month_var.get())
        key = month_key(year, month)
        try:
            rounding_unit = int(self.rounding_unit_var.get() or "10")
        except ValueError:
            rounding_unit = 10
        return year, month, key, rounding_unit

    def refresh_billing(self) -> None:
        year, month, _key, rounding_unit = self._current_billing_context()
        students = self.repo.list_students()
        attendance = self.repo.attendance_for_month(year, month)
        closures = {row["closure_date"] for row in self.repo.list_closures(year=year, month=month)}

        self.billing_results.clear()
        self.billing_tree.delete(*self.billing_tree.get_children())
        for student in students:
            result = stored_student_bill(
                student,
                attendance.get(int(student["id"]), {}),
                year=year,
                month=month,
                closure_dates=closures,
                rounding_unit=rounding_unit,
            )
            self.billing_results[result.student_id] = result
            self.billing_tree.insert(
                "",
                "end",
                iid=str(result.student_id),
                values=(
                    student["name"],
                    student["guardian_name"],
                    student["phone"],
                    result.expected_days if result.expected_days is not None else "—",
                    result.present_days if result.present_days is not None else "—",
                    result.missed_days if result.missed_days is not None else "—",
                    money(result.monthly_fee),
                    money(result.due_amount) if result.due_amount is not None else "날짜 확인",
                    "웹에서 출석일 수정" if result.invalid_attendance_date else result.alert,
                ),
            )

    def selected_billing_result(self) -> BillingResult | None:
        selection = self.billing_tree.selection()
        if not selection:
            return None
        return self.billing_results.get(int(selection[0]))

    def export_billing_csv(self) -> None:
        year, month, key, _rounding_unit = self._current_billing_context()
        self.refresh_billing()
        if any(row.due_amount is None for row in self.billing_results.values()):
            messagebox.showerror("날짜 오류", "날짜를 수정한 뒤 내보내세요. 잘못된 출석일은 웹에서 수정할 수 있습니다.")
            return
        path = filedialog.asksaveasfilename(
            title="CSV 저장",
            defaultextension=".csv",
            initialfile=f"baduk_billing_{key}.csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not path:
            return

        students = {int(student["id"]): student for student in self.repo.list_students()}
        with open(path, "w", newline="", encoding="utf-8-sig") as csv_file:
            writer = csv.writer(csv_file)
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
            for student_id, result in self.billing_results.items():
                student = students.get(student_id, {})
                writer.writerow(
                    [
                        f"{year:04d}-{month:02d}",
                        result.name,
                        student.get("guardian_name", ""),
                        student.get("phone", ""),
                        result.expected_days,
                        result.present_days,
                        result.missed_days,
                        result.monthly_fee,
                        result.due_amount,
                        result.alert,
                    ]
                )
        messagebox.showinfo("저장 완료", "CSV 파일을 저장했습니다.")

    def save_settings(self) -> None:
        try:
            int(self.rounding_unit_var.get())
        except ValueError:
            messagebox.showerror("설정 오류", "반올림 단위는 숫자여야 합니다.")
            return
        self.repo.save_settings(
            {
                "academy_name": self.academy_name_var.get().strip() or "바둑학원",
                "rounding_unit": self.rounding_unit_var.get(),
            }
        )
        self.refresh_billing()
        messagebox.showinfo("저장 완료", "설정을 저장했습니다.")

    def refresh_closures(self) -> None:
        self.closure_tree.delete(*self.closure_tree.get_children())
        for row in self.repo.list_closures():
            self.closure_tree.insert(
                "",
                "end",
                iid=row["closure_date"],
                values=(row["closure_date"], row["label"]),
            )

    def save_closure(self) -> None:
        try:
            closure_date = validate_date(self.closure_date_var.get())
        except ValueError:
            messagebox.showerror("날짜 오류", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
            return
        self.repo.save_closure(closure_date, self.closure_label_var.get())
        self.refresh_closures()
        self.refresh_billing()

    def delete_selected_closure(self) -> None:
        selection = self.closure_tree.selection()
        if not selection:
            messagebox.showinfo("선택 필요", "휴원일을 선택하세요.")
            return
        self.repo.delete_closure(selection[0])
        self.refresh_closures()
        self.refresh_billing()

    def backup_data(self) -> None:
        path = filedialog.asksaveasfilename(
            title="백업 저장",
            defaultextension=".json",
            initialfile=f"baduk_academy_backup_{date.today().isoformat()}.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        self.repo.export_backup(path)
        messagebox.showinfo("백업 완료", "백업 파일을 저장했습니다.")

    def restore_data(self) -> None:
        path = filedialog.askopenfilename(
            title="백업 복원",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        if not messagebox.askyesno("복원 확인", "현재 데이터를 백업 파일 내용으로 바꿉니다. 계속할까요?"):
            return
        try:
            self.repo.import_backup(path)
        except Exception as exc:
            messagebox.showerror("복원 실패", str(exc))
            return
        self.refresh_all()
        messagebox.showinfo("복원 완료", "백업 데이터를 복원했습니다.")

    def open_data_folder(self) -> None:
        folder = self.repo.db_path.parent
        try:
            if hasattr(os_startfile := __import__("os"), "startfile"):
                os_startfile.startfile(folder)
            else:
                tmp = tempfile.NamedTemporaryFile(delete=True)
                tmp.close()
                messagebox.showinfo("DB 폴더", str(folder))
        except Exception:
            messagebox.showinfo("DB 폴더", str(folder))
