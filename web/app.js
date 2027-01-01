const state = {
  year: new Date().getFullYear(),
  month: new Date().getMonth() + 1,
  data: null,
  selectedStudentId: null,
  calendarStudentId: null,
  calendarMode: "academy",
  selectedCalendarDate: null,
  view: "dashboard",
};

const ATTENDANCE_LABELS = {
  present: "출석",
  absent: "결석",
};

const EVENT_TYPE_LABELS = {
  promotion: "승단",
  tournament: "대회",
  consultation: "상담",
  note: "메모",
};

const params = new URLSearchParams(window.location.search);
if (params.has("year")) state.year = Number(params.get("year"));
if (params.has("month")) state.month = Number(params.get("month"));
if (params.has("view")) state.view = params.get("view");
if (params.has("calendarMode")) state.calendarMode = params.get("calendarMode");

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

function formatMoney(value) {
  if (value === null) return "날짜 확인";
  return `${Number(value || 0).toLocaleString("ko-KR")}원`;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("active");
  window.setTimeout(() => toast.classList.remove("active"), 1800);
}

function bindGoViewButtons(root = document) {
  root.querySelectorAll("[data-go-view]").forEach((button) => {
    if (button.dataset.viewBound) return;
    button.dataset.viewBound = "1";
    button.addEventListener("click", () => {
      if (button.dataset.calendarMode) {
        state.calendarMode = button.dataset.calendarMode;
      }
      if (button.dataset.calendarStudent) {
        state.calendarStudentId = Number(button.dataset.calendarStudent);
        state.calendarMode = "student";
      }
      switchView(button.dataset.goView);
    });
  });
}

function openStudentCalendar(studentId) {
  state.selectedStudentId = Number(studentId);
  state.calendarStudentId = Number(studentId);
  state.calendarMode = "student";
  switchView("calendar");
}

function pad2(value) {
  return String(value).padStart(2, "0");
}

function dateKey(year, month, day) {
  return `${year}-${pad2(month)}-${pad2(day)}`;
}

function currentMonthFirstDate() {
  return dateKey(state.year, state.month, 1);
}

function currentMonthTodayOrFirstDate() {
  const today = new Date();
  if (today.getFullYear() === state.year && today.getMonth() + 1 === state.month) {
    return dateKey(state.year, state.month, today.getDate());
  }
  return currentMonthFirstDate();
}

function daysInMonth(year, month) {
  return new Date(year, month, 0).getDate();
}

function attendanceDetail(studentId, date) {
  return state.data.attendance_details[String(studentId)]?.[date] || null;
}

function attendanceLabel(status) {
  return ATTENDANCE_LABELS[status] || "미기록";
}

function eventTypeLabel(type) {
  return EVENT_TYPE_LABELS[type] || "이벤트";
}

function calendarStudent() {
  return state.data.students.find((student) => student.id === state.calendarStudentId) || null;
}

function eventsForStudentDate(studentId, date) {
  return state.data.student_events.filter((event) => event.student_id === studentId && event.event_date === date);
}

function attendanceRowsForDate(date) {
  return state.data.active_students.map((student) => ({
    student,
    attendance: attendanceDetail(student.id, date),
  }));
}

function attendanceCountsForDate(date) {
  return attendanceRowsForDate(date).reduce(
    (counts, row) => {
      const status = row.attendance?.status || "";
      if (status === "present") counts.present += 1;
      if (status === "absent") counts.absent += 1;
      return counts;
    },
    { present: 0, absent: 0 }
  );
}

function eventsForDate(date) {
  return state.data.student_events.filter((event) => event.event_date === date);
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || `요청 실패: ${response.status}`);
  }
  return response.json();
}

async function loadState() {
  $("#yearInput").value = state.year;
  $("#monthInput").value = state.month;
  const response = await fetch(`/api/state?year=${state.year}&month=${state.month}`);
  state.data = await response.json();
  if (!state.selectedStudentId && state.data.billing.length) {
    state.selectedStudentId = state.data.billing[0].student_id;
  }
  const billingStudentIds = new Set(state.data.billing.map((row) => row.student_id));
  if (state.selectedStudentId && state.data.billing.length && !billingStudentIds.has(state.selectedStudentId)) {
    state.selectedStudentId = state.data.billing[0].student_id;
  }

  const allStudentIds = new Set(state.data.students.map((student) => student.id));
  if (!state.calendarStudentId || !allStudentIds.has(state.calendarStudentId)) {
    state.calendarStudentId =
      state.selectedStudentId ||
      state.data.active_students[0]?.id ||
      state.data.students[0]?.id ||
      null;
  }

  if (!state.selectedCalendarDate || !state.selectedCalendarDate.startsWith(state.data.month_key)) {
    state.selectedCalendarDate = currentMonthTodayOrFirstDate();
  }
  if (!["academy", "student"].includes(state.calendarMode)) {
    state.calendarMode = "academy";
  }
  render();
}

function render() {
  renderShell();
  renderWorkflow();
  renderMetrics();
  renderBilling();
  renderTodo();
  renderSelectedStudentDetail();
  renderAttendance();
  renderCalendar();
  renderStudents();
  renderSettings();
}

function renderShell() {
  $("#brandName").textContent = state.data.settings.academy_name || "바둑학원";
  $$(".nav-item").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === state.view);
  });
  $$(".view").forEach((view) => view.classList.remove("active"));
  $(`#${state.view}View`).classList.add("active");

  const titles = {
    dashboard: ["월별 현황", `${state.year}년 ${state.month}월 · 학생 관리 → 출석 달력 → 청구 확인`],
    attendance: ["출석 기록", $("#attendanceDate").value || new Date().toISOString().slice(0, 10)],
    calendar: ["출석 달력", `${state.year}년 ${state.month}월 · 전체 출석과 학생별 달력`],
    students: ["학생 관리", `전체 ${state.data.students.length}명 · 수강료와 기준일수`],
    settings: ["설정/백업", "휴원일과 로컬 데이터"],
  };
  $("#pageTitle").textContent = titles[state.view][0];
  $("#pageSubtitle").textContent = titles[state.view][1];
}

function renderWorkflow() {
  const hasStudents = state.data.active_students.length > 0;
  const hasAttendance = Object.keys(state.data.attendance).length > 0;
  $$(".workflow-card").forEach((card) => {
    card.classList.toggle("active", card.dataset.goView === state.view);
  });
  document.documentElement.dataset.hasStudents = hasStudents ? "1" : "0";
  document.documentElement.dataset.hasAttendance = hasAttendance ? "1" : "0";
}

function renderMetrics() {
  const summary = state.data.summary;
  $("#totalDue").textContent = formatMoney(summary.total_due);
  $("#exportCsv").disabled = summary.total_due === null;
  $("#deductionCount").textContent = `${summary.deduction_count}명`;
  $("#unrecordedCount").textContent = `${summary.unrecorded_count}명`;
  $("#activeStudentCount").textContent = `${summary.active_student_count}명`;
}

function alertChip(alert) {
  if (!alert) return '<span class="chip ok">정상</span>';
  if (alert === "공제 대상") return '<span class="chip warn">공제</span>';
  if (alert === "출석 미입력") return '<span class="chip bad">미입력</span>';
  if (alert === "초과 출석") return '<span class="chip info">초과</span>';
  return `<span class="chip info">${alert}</span>`;
}

function renderBilling() {
  $("#billingCount").textContent = `${state.data.billing.length}명`;
  if (!state.data.billing.length) {
    $("#billingRows").innerHTML = `
      <tr class="empty-table-row">
        <td colspan="6">
          <div class="empty-state compact">
            <strong>등록된 학생 없음</strong>
            <button class="primary-button" data-go-view="students" type="button">첫 학생 등록</button>
          </div>
        </td>
      </tr>
    `;
    bindGoViewButtons($("#billingRows"));
    return;
  }

  $("#billingRows").innerHTML = state.data.billing
    .map(
      (row) => `
        <tr data-student-id="${row.student_id}" class="${row.student_id === state.selectedStudentId ? "selected" : ""}">
          <td><strong>${row.name}</strong><br><span>${row.guardian_name} · ${row.phone}</span></td>
          ${row.due_amount === null ? `<td colspan="4">${row.alert}</td><td><button class="ghost-button" type="button">날짜 수정</button></td>` : `
          <td>${row.expected_days}</td>
          <td>${row.present_days}</td>
          <td>${row.missed_days}</td>
          <td class="amount">${formatMoney(row.due_amount)}</td>
          <td>${alertChip(row.alert)}</td>`}
        </tr>
      `
    )
    .join("");

  $$("#billingRows tr").forEach((row) => {
    row.addEventListener("click", () => {
      state.selectedStudentId = Number(row.dataset.studentId);
      const billing = selectedBillingRow();
      if (billing.invalid_attendance_date) {
        correctAttendanceDate(billing);
      } else if (billing.due_amount === null) {
        switchView("students");
        fillStudentForm(billing.student_id);
      } else {
        openStudentCalendar(state.selectedStudentId);
      }
    });
  });
}

async function correctAttendanceDate(row) {
  const original = row.invalid_attendance_date;
  const detail = attendanceDetail(row.student_id, original);
  const date = window.prompt(
    `${row.name} · ${original} · ${attendanceLabel(detail?.status)}
출석 기록의 올바른 날짜를 YYYY-MM-DD 형식으로 입력하세요.`
  );
  if (!date) return;
  try {
    await request("/api/attendance/date", {
      method: "POST",
      body: JSON.stringify({ student_id: row.student_id, original, date: date.trim() }),
    });
    await loadState();
    showToast("출석일을 수정했습니다.");
  } catch (error) {
    showToast(error.message);
  }
}

function renderTodo() {
  const items = state.data.billing
    .filter((row) => row.due_amount === null)
    .map((row) => ({ title: `${row.name} 날짜 오류`, detail: "청구 목록에서 날짜를 수정한 뒤 내보내세요." }));
  state.data.billing
    .filter((row) => row.alert === "출석 미입력")
    .forEach((row) => items.push({ title: `${row.name} 출석 미입력`, detail: "청구 전 출석 기록 확인" }));
  state.data.billing
    .filter((row) => row.alert === "공제 대상")
    .forEach((row) => items.push({ title: `${row.name} ${row.missed_days}회 공제`, detail: `${formatMoney(row.due_amount)} 청구 예정` }));

  $("#todoList").innerHTML = items.length
    ? items
        .slice(0, 8)
        .map((item) => `<div class="todo-item"><div><strong>${item.title}</strong><span>${item.detail}</span></div></div>`)
        .join("")
    : '<div class="todo-item"><div><strong>처리할 항목 없음</strong><span>현재 월 기준</span></div></div>';
}

function selectedBillingRow() {
  return state.data.billing.find((row) => row.student_id === state.selectedStudentId) || state.data.billing[0];
}

function renderSelectedStudentDetail() {
  const row = selectedBillingRow();
  $("#selectedStudentName").textContent = row ? `${row.name} · ${row.guardian_name || "보호자 미등록"}` : "선택 없음";
  if (!row) {
    $("#selectedStudentDetail").innerHTML = `
      <div class="empty-state">
        <strong>학생이 없습니다.</strong>
        <span>학생 등록 화면에서 첫 학생을 저장하세요.</span>
      </div>
    `;
    return;
  }

  if (row.due_amount === null) {
    $("#selectedStudentDetail").textContent = row.alert;
    return;
  }

  $("#selectedStudentDetail").innerHTML = `
    <div class="detail-head">
      <strong>${row.name}</strong>
      ${alertChip(row.alert)}
    </div>
    <dl class="detail-grid">
      <div><dt>수강료</dt><dd>${formatMoney(row.monthly_fee)}</dd></div>
      <div><dt>청구액</dt><dd>${formatMoney(row.due_amount)}</dd></div>
      <div><dt>기준</dt><dd>${row.expected_days}회</dd></div>
      <div><dt>출석</dt><dd>${row.present_days}회</dd></div>
      <div><dt>공제</dt><dd>${row.missed_days}회</dd></div>
    </dl>
    <div class="button-row detail-actions">
      <button class="primary-button" data-go-view="calendar" data-calendar-student="${row.student_id}" type="button">학생 달력</button>
      <button class="ghost-button" data-go-view="calendar" data-calendar-mode="academy" type="button">전체 달력</button>
    </div>
  `;

  bindGoViewButtons($("#selectedStudentDetail"));
}

function attendanceStatus(studentId) {
  const date = $("#attendanceDate").value;
  return state.data.attendance[String(studentId)]?.[date] || "";
}

function renderAttendance() {
  if (!$("#attendanceDate").value) {
    $("#attendanceDate").value = new Date().toISOString().slice(0, 10);
  }
  if (!state.data.active_students.length) {
    $("#attendanceRows").innerHTML = `
      <div class="empty-state">
        <strong>등록된 학생 없음</strong>
        <button class="primary-button" data-go-view="students" type="button">학생 등록</button>
      </div>
    `;
    bindGoViewButtons($("#attendanceRows"));
    return;
  }

  $("#attendanceRows").innerHTML = state.data.active_students
    .map((student) => {
      const status = attendanceStatus(student.id);
      const statusLabel = ATTENDANCE_LABELS[status] || "미기록";
      return `
        <div class="attendance-row">
          <div>
            <strong>${student.name}</strong>
            <span>${student.guardian_name} · ${student.phone} · ${student.class_weekdays_label || "월 기준"} · ${statusLabel}</span>
          </div>
          <div class="button-row">
            <button class="success-button" data-attendance="present" data-id="${student.id}" type="button">출석</button>
            <button class="danger-button" data-attendance="absent" data-id="${student.id}" type="button">결석</button>
            <button class="ghost-button" data-attendance="clear" data-id="${student.id}" type="button">삭제</button>
          </div>
        </div>
      `;
    })
    .join("");

  $$("[data-attendance]").forEach((button) => {
    button.addEventListener("click", async () => {
      const studentId = Number(button.dataset.id);
      const status = button.dataset.attendance;
      const date = $("#attendanceDate").value;
      if (status === "clear") {
        await request(`/api/attendance?student_id=${studentId}&date=${date}`, { method: "DELETE" });
      } else {
        await request("/api/attendance", {
          method: "POST",
          body: JSON.stringify({
            student_ids: [studentId],
            date,
            status,
            memo: $("#attendanceMemo").value,
          }),
        });
      }
      await loadState();
      showToast("출석 기록을 저장했습니다.");
    });
  });
}

function renderCalendar() {
  const studentSelect = $("#calendarStudent");
  if (!studentSelect) return;

  $$(".calendar-mode-button").forEach((button) => {
    button.classList.toggle("active", button.dataset.calendarMode === state.calendarMode);
  });
  studentSelect.innerHTML = state.data.students.length
    ? state.data.students
        .map((student) => `<option value="${student.id}">${student.name}${student.active ? "" : " (비활성)"}</option>`)
        .join("")
    : '<option value="">학생 없음</option>';
  studentSelect.value = state.calendarStudentId || "";

  let student = calendarStudent();
  const isStudentMode = state.calendarMode === "student";
  $("#calendarStudentLabel").textContent = isStudentMode && student
    ? `${student.name} · ${student.class_weekdays_label || `${student.scheduled_days}회 기준`}`
    : `전체 학생 ${state.data.active_students.length}명`;
  $("#calendarAttendancePanel").hidden = !isStudentMode;
  $("#eventPanel").hidden = !isStudentMode;

  if (!state.data.students.length) {
    $("#studentCalendar").innerHTML = `
      <div class="empty-state calendar-empty">
        <strong>등록된 학생 없음</strong>
        <button class="primary-button" data-go-view="students" type="button">학생 등록</button>
      </div>
    `;
    $("#calendarSelectedDateLabel").textContent = "-";
    $("#calendarDayDetail").innerHTML = '<div class="empty-state"><strong>기록 없음</strong><span>학생을 먼저 등록하세요.</span></div>';
    bindGoViewButtons($("#studentCalendar"));
    return;
  }

  if (isStudentMode && !student) {
    state.calendarStudentId = state.data.active_students[0]?.id || state.data.students[0]?.id || null;
    student = calendarStudent();
    studentSelect.value = state.calendarStudentId || "";
  }
  $("#calendarStudentLabel").textContent = isStudentMode && student
    ? `${student.name} · ${student.class_weekdays_label || `${student.scheduled_days}회 기준`}`
    : `전체 학생 ${state.data.active_students.length}명`;

  if (!state.selectedCalendarDate || !state.selectedCalendarDate.startsWith(state.data.month_key)) {
    state.selectedCalendarDate = currentMonthFirstDate();
  }

  const firstDate = new Date(state.year, state.month - 1, 1);
  const leadingBlankCount = (firstDate.getDay() + 6) % 7;
  const monthDayCount = daysInMonth(state.year, state.month);
  const totalCellCount = Math.ceil((leadingBlankCount + monthDayCount) / 7) * 7;
  const cells = [];

  for (let index = 0; index < totalCellCount; index += 1) {
    const day = index - leadingBlankCount + 1;
    if (day < 1 || day > monthDayCount) {
      cells.push('<div class="calendar-day blank"></div>');
      continue;
    }

    const dayKey = dateKey(state.year, state.month, day);
    const selectedClass = dayKey === state.selectedCalendarDate ? " selected" : "";
    const todayClass = dayKey === new Date().toISOString().slice(0, 10) ? " today" : "";
    const dayContent = isStudentMode
      ? renderStudentCalendarDayContent(student, dayKey)
      : renderAcademyCalendarDayContent(dayKey);

    cells.push(`
      <button class="calendar-day${selectedClass}${todayClass}" data-calendar-date="${dayKey}" type="button">
        <span class="calendar-day-number">${day}</span>
        <span class="calendar-day-items">${dayContent}</span>
      </button>
    `);
  }

  $("#studentCalendar").innerHTML = cells.join("");
  $$("[data-calendar-date]").forEach((button) => {
    button.addEventListener("click", () => {
      state.selectedCalendarDate = button.dataset.calendarDate;
      clearEventForm();
      renderCalendar();
    });
  });

  if (isStudentMode) {
    renderCalendarForms(calendarStudent());
    renderCalendarDayDetail(calendarStudent());
  } else {
    $("#calendarSelectedDateLabel").textContent = state.selectedCalendarDate;
    renderAcademyDayDetail();
  }
  $("#deleteEvent").disabled = !$("#eventId").value;
}

function renderStudentCalendarDayContent(student, dayKey) {
  const attendance = attendanceDetail(student.id, dayKey);
  const events = eventsForStudentDate(student.id, dayKey);
  const attendanceMarkup = attendance
    ? `<span class="calendar-pill attendance ${attendance.status}">${attendanceLabel(attendance.status)}</span>`
    : "";
  const eventMarkup = events
    .slice(0, 3)
    .map((event) => `<span class="calendar-pill event ${event.event_type}">${eventTypeLabel(event.event_type)} · ${event.title}</span>`)
    .join("");
  const moreMarkup = events.length > 3 ? `<span class="calendar-pill more">+${events.length - 3}</span>` : "";
  return `${attendanceMarkup}${eventMarkup}${moreMarkup}`;
}

function renderAcademyCalendarDayContent(dayKey) {
  const counts = attendanceCountsForDate(dayKey);
  const events = eventsForDate(dayKey);
  const parts = [];
  if (counts.present) parts.push(`<span class="calendar-pill attendance present">출석 ${counts.present}명</span>`);
  if (counts.absent) parts.push(`<span class="calendar-pill attendance absent">결석 ${counts.absent}명</span>`);
  if (events.length) parts.push(`<span class="calendar-pill event note">이벤트 ${events.length}건</span>`);
  return parts.join("");
}

function renderAcademyDayDetail() {
  const date = state.selectedCalendarDate;
  const rows = attendanceRowsForDate(date);
  const events = eventsForDate(date);
  const studentRows = rows.length
    ? rows
        .map(({ student, attendance }) => {
          const status = attendance?.status || "";
          return `
            <div class="day-record academy-student-record">
              <div>
                <strong>${student.name}</strong>
                <span>${ATTENDANCE_LABELS[status] || "미기록"}${attendance?.memo ? ` · ${attendance.memo}` : ""}</span>
              </div>
              <div class="button-row">
                <button class="success-button" data-academy-attendance="present" data-id="${student.id}" type="button">출석</button>
                <button class="danger-button" data-academy-attendance="absent" data-id="${student.id}" type="button">결석</button>
                <button class="ghost-button" data-academy-attendance="clear" data-id="${student.id}" type="button">삭제</button>
                <button class="ghost-button" data-student-calendar="${student.id}" type="button">개인 달력</button>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="empty-state"><strong>활성 학생 없음</strong><span>학생 관리에서 학생을 등록하세요.</span></div>';

  const eventRows = events
    .map((event) => {
      const student = state.data.students.find((item) => item.id === event.student_id);
      return `
        <div class="day-record">
          <span class="calendar-pill event ${event.event_type}">${eventTypeLabel(event.event_type)}</span>
          <strong>${student?.name || "학생"} · ${event.title}</strong>
          <span>${event.memo || "메모 없음"}</span>
        </div>
      `;
    })
    .join("");

  $("#calendarDayDetail").innerHTML = `
    <div class="academy-day-list">${studentRows}</div>
    ${eventRows ? `<div class="divider"></div>${eventRows}` : ""}
  `;

  $$("#calendarDayDetail [data-academy-attendance]").forEach((button) => {
    button.addEventListener("click", () => saveAcademyAttendance(button));
  });
  $$("#calendarDayDetail [data-student-calendar]").forEach((button) => {
    button.addEventListener("click", () => openStudentCalendar(Number(button.dataset.studentCalendar)));
  });
}

async function saveAcademyAttendance(button) {
  const studentId = Number(button.dataset.id);
  const status = button.dataset.academyAttendance;
  const date = state.selectedCalendarDate;
  if (status === "clear") {
    await request(`/api/attendance?student_id=${studentId}&date=${date}`, { method: "DELETE" });
  } else {
    await request("/api/attendance", {
      method: "POST",
      body: JSON.stringify({
        student_ids: [studentId],
        date,
        status,
        memo: "",
      }),
    });
  }
  await loadState();
  showToast("출석 기록을 저장했습니다.");
}

function renderCalendarForms(student) {
  const date = state.selectedCalendarDate;
  const attendance = attendanceDetail(student.id, date);
  $("#calendarSelectedDate").value = date;
  $("#calendarSelectedDateLabel").textContent = date;
  $("#calendarAttendanceStatus").value = attendance?.status || "";
  $("#calendarAttendanceMemo").value = attendance?.memo || "";
}

function renderCalendarDayDetail(student) {
  const date = state.selectedCalendarDate;
  const attendance = attendanceDetail(student.id, date);
  const events = eventsForStudentDate(student.id, date);
  const records = [];

  if (attendance) {
    records.push(`
      <div class="day-record">
        <span class="calendar-pill attendance ${attendance.status}">${attendanceLabel(attendance.status)}</span>
        <strong>${attendanceLabel(attendance.status)}</strong>
        <span>${attendance.memo || "메모 없음"}</span>
      </div>
    `);
  }

  events.forEach((event) => {
    records.push(`
      <div class="day-record">
        <span class="calendar-pill event ${event.event_type}">${eventTypeLabel(event.event_type)}</span>
        <strong>${event.title}</strong>
        <span>${event.memo || "메모 없음"}</span>
        <div class="button-row">
          <button class="ghost-button" data-event-edit="${event.id}" type="button">수정</button>
          <button class="danger-button" data-event-delete="${event.id}" type="button">삭제</button>
        </div>
      </div>
    `);
  });

  $("#calendarDayDetail").innerHTML = records.length
    ? records.join("")
    : '<div class="empty-state"><strong>기록 없음</strong><span>선택 날짜 기준</span></div>';

  $$("[data-event-edit]").forEach((button) => {
    button.addEventListener("click", () => fillEventForm(Number(button.dataset.eventEdit)));
  });
  $$("[data-event-delete]").forEach((button) => {
    button.addEventListener("click", () => deleteStudentEvent(Number(button.dataset.eventDelete)));
  });
}

function clearEventForm() {
  $("#eventForm").reset();
  $("#eventId").value = "";
  $("#eventType").value = "promotion";
  $("#deleteEvent").disabled = true;
}

function fillEventForm(eventId) {
  const event = state.data.student_events.find((item) => item.id === eventId);
  if (!event) return;
  state.calendarStudentId = event.student_id;
  state.calendarMode = "student";
  state.selectedCalendarDate = event.event_date;
  $("#eventId").value = event.id;
  $("#eventType").value = event.event_type;
  $("#eventTitle").value = event.title;
  $("#eventMemo").value = event.memo || "";
  $("#deleteEvent").disabled = false;
  renderCalendar();
}

function studentDateLabel(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "날짜 확인";
}

function renderStudents() {
  ensureStudentFormDefaults();
  $("#studentCards").innerHTML = state.data.students
    .length
    ? state.data.students
        .map(
          (student) => {
            let dateLabel = "";
            if (student.enrollment_date) dateLabel += ` · 입원: ${studentDateLabel(student.enrollment_date)}`;
            if (student.discharge_date) dateLabel += ` · 퇴원: ${studentDateLabel(student.discharge_date)}`;
            return `
        <article class="student-card" data-student-card="${student.id}">
          <div>
            <strong>${student.name}</strong>
            <span>${student.guardian_name || "보호자 미등록"} · ${student.phone || "연락처 없음"} · ${formatMoney(student.monthly_fee)} · ${student.class_weekdays_label || `${student.scheduled_days}회 기준`}${dateLabel}</span>
          </div>
          <div class="student-card-actions">
            <span>${student.active ? "활성" : "비활성"}</span>
            <button class="primary-button" data-student-calendar="${student.id}" type="button">달력</button>
            <button class="ghost-button" data-student-edit="${student.id}" type="button">수정</button>
          </div>
        </article>
      `;
          }
        )
        .join("")
    : `
      <div class="empty-state">
        <strong>등록된 학생 없음</strong>
        <span>첫 학생을 저장하면 목록에 표시됩니다.</span>
      </div>
    `;

  $$("#studentCards [data-student-card]").forEach((card) => {
    card.addEventListener("click", () => openStudentCalendar(Number(card.dataset.studentCard)));
  });
  $$("#studentCards [data-student-edit]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      fillStudentForm(Number(button.dataset.studentEdit));
    });
  });
  $$("#studentCards [data-student-calendar]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      openStudentCalendar(Number(button.dataset.studentCalendar));
    });
  });
}

function fillStudentForm(studentId) {
  const student = state.data.students.find((item) => item.id === studentId);
  if (!student) return;
  $("#studentId").value = student.id;
  $("#studentName").value = student.name;
  $("#guardianName").value = student.guardian_name;
  $("#phone").value = student.phone;
  for (const [field, value] of [
    [$("#studentEnrollmentDate"), student.enrollment_date],
    [$("#studentDischargeDate"), student.discharge_date],
  ]) {
    field.type = "date";
    field.value = value;
    if (value && !field.value) {
      field.type = "text";
      field.value = value;
    }
  }
  $("#monthlyFee").value = student.monthly_fee;
  $("#scheduledDays").value = student.scheduled_days;
  $("#studentMemo").value = student.memo || "";
  $("#studentActive").checked = Boolean(student.active);
  const weekdays = new Set(String(student.class_weekdays || "").split(",").filter(Boolean));
  $$(".weekday-field input").forEach((input) => {
    input.checked = weekdays.has(input.value);
  });
}

function clearStudentForm() {
  $("#studentForm").reset();
  $("#studentId").value = "";
  $("#studentEnrollmentDate").type = "date";
  $("#studentDischargeDate").type = "date";
  $("#studentEnrollmentDate").value = "";
  $("#studentDischargeDate").value = "";
  $("#monthlyFee").value = 200000;
  $("#scheduledDays").value = 8;
  $("#studentActive").checked = true;
}

function ensureStudentFormDefaults() {
  if ($("#studentId").value || $("#studentName").value || $("#monthlyFee").value) return;
  $("#studentEnrollmentDate").type = "date";
  $("#studentDischargeDate").type = "date";
  $("#studentEnrollmentDate").value = "";
  $("#studentDischargeDate").value = "";
  $("#monthlyFee").value = 200000;
  $("#scheduledDays").value = 8;
  $("#studentActive").checked = true;
}

function renderSettings() {
  $("#academyName").value = state.data.settings.academy_name || "";
  $("#roundingUnit").value = state.data.settings.rounding_unit || "10";
  $("#closureDate").value ||= new Date().toISOString().slice(0, 10);
  $("#closureList").innerHTML = state.data.closures.length
    ? state.data.closures
        .map(
          (item) => `
          <div class="closure-row">
            <div><strong>${item.closure_date}</strong><span>${item.label || "휴원"}</span></div>
            <button class="ghost-button" data-closure-delete="${item.closure_date}" type="button">삭제</button>
          </div>
        `
        )
        .join("")
    : '<div class="closure-row"><div><strong>등록된 휴원일 없음</strong><span>현재 월 기준</span></div></div>';

  $$("[data-closure-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      await request(`/api/closures?date=${button.dataset.closureDelete}`, { method: "DELETE" });
      await loadState();
      showToast("휴원일을 삭제했습니다.");
    });
  });
}

function bindEvents() {
  $$(".nav-item").forEach((button) => {
    button.addEventListener("click", () => {
      switchView(button.dataset.view);
    });
  });

  bindGoViewButtons();

  $("#refreshButton").addEventListener("click", () => loadState());
  $("#yearInput").addEventListener("change", () => {
    state.year = Number($("#yearInput").value);
    loadState();
  });
  $("#monthInput").addEventListener("change", () => {
    state.month = Number($("#monthInput").value);
    loadState();
  });
  $("#prevMonth").addEventListener("click", () => shiftMonth(-1));
  $("#nextMonth").addEventListener("click", () => shiftMonth(1));

  $("#exportCsv").addEventListener("click", () => {
    window.location.href = `/api/export/billing.csv?year=${state.year}&month=${state.month}`;
  });

  $("#attendanceDate").addEventListener("change", () => renderAttendance());
  $$(".calendar-mode-button").forEach((button) => {
    button.addEventListener("click", () => {
      state.calendarMode = button.dataset.calendarMode;
      clearEventForm();
      renderCalendar();
    });
  });
  $("#calendarStudent").addEventListener("change", () => {
    state.calendarStudentId = Number($("#calendarStudent").value) || null;
    state.calendarMode = "student";
    clearEventForm();
    renderCalendar();
  });
  $("#calendarAttendanceForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const student = calendarStudent();
    if (!student) return;
    const date = $("#calendarSelectedDate").value;
    const status = $("#calendarAttendanceStatus").value;
    if (!status) {
      await request(`/api/attendance?student_id=${student.id}&date=${date}`, { method: "DELETE" });
    } else {
      await request("/api/attendance", {
        method: "POST",
        body: JSON.stringify({
          student_ids: [student.id],
          date,
          status,
          memo: $("#calendarAttendanceMemo").value,
        }),
      });
    }
    await loadState();
    showToast("출석 기록을 저장했습니다.");
  });
  $("#calendarAttendanceClear").addEventListener("click", async () => {
    const student = calendarStudent();
    if (!student) return;
    await request(`/api/attendance?student_id=${student.id}&date=${$("#calendarSelectedDate").value}`, { method: "DELETE" });
    await loadState();
    showToast("출석 기록을 삭제했습니다.");
  });
  $("#newEvent").addEventListener("click", clearEventForm);
  $("#eventForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const student = calendarStudent();
    if (!student) return;
    await request("/api/student-events", {
      method: "POST",
      body: JSON.stringify({
        id: $("#eventId").value || null,
        student_id: student.id,
        event_date: state.selectedCalendarDate,
        event_type: $("#eventType").value,
        title: $("#eventTitle").value,
        memo: $("#eventMemo").value,
      }),
    });
    clearEventForm();
    await loadState();
    showToast("이벤트를 저장했습니다.");
  });
  $("#deleteEvent").addEventListener("click", async () => {
    const eventId = Number($("#eventId").value);
    if (!eventId) return;
    await deleteStudentEvent(eventId);
  });
  $("#newStudent").addEventListener("click", clearStudentForm);

  $("#studentForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const weekdays = $$(".weekday-field input:checked").map((input) => input.value).join(",");
    try {
      await request("/api/students", {
        method: "POST",
        body: JSON.stringify({
          id: $("#studentId").value || null,
          name: $("#studentName").value,
          guardian_name: $("#guardianName").value,
          phone: $("#phone").value,
          enrollment_date: $("#studentEnrollmentDate").value || "",
          discharge_date: $("#studentDischargeDate").value || "",
          monthly_fee: Number($("#monthlyFee").value || 0),
          scheduled_days: Number($("#scheduledDays").value || 0),
          class_weekdays: weekdays,
          memo: $("#studentMemo").value,
          active: $("#studentActive").checked ? 1 : 0,
        }),
      });
    } catch (error) {
      showToast(error.message);
      return;
    }
    await loadState();
    showToast("학생 정보를 저장했습니다.");
  });

  $("#deactivateStudent").addEventListener("click", async () => {
    const studentId = Number($("#studentId").value);
    if (!studentId) return;
    await request("/api/students/active", {
      method: "POST",
      body: JSON.stringify({ student_id: studentId, active: false }),
    });
    clearStudentForm();
    await loadState();
    showToast("비활성 처리했습니다.");
  });

  $("#deleteStudent").addEventListener("click", async () => {
    const studentId = Number($("#studentId").value);
    if (!studentId) return;
    const studentName = $("#studentName").value || "선택한 학생";
    if (!window.confirm(`${studentName} 학생을 삭제할까요?\n출석과 이벤트 기록도 함께 삭제됩니다.`)) return;
    await request(`/api/students?id=${studentId}`, { method: "DELETE" });
    clearStudentForm();
    state.selectedStudentId = null;
    state.calendarStudentId = null;
    await loadState();
    showToast("학생을 삭제했습니다.");
  });

  $("#settingsForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await request("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        academy_name: $("#academyName").value,
        rounding_unit: $("#roundingUnit").value,
      }),
    });
    await loadState();
    showToast("설정을 저장했습니다.");
  });

  $("#closureForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await request("/api/closures", {
      method: "POST",
      body: JSON.stringify({
        closure_date: $("#closureDate").value,
        label: $("#closureLabel").value,
      }),
    });
    $("#closureLabel").value = "";
    await loadState();
    showToast("휴원일을 저장했습니다.");
  });

  $("#downloadBackup").addEventListener("click", () => {
    window.location.href = "/api/backup.json";
  });
  $("#restoreBackup").addEventListener("click", () => $("#restoreFile").click());
  $("#restoreFile").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      const payload = JSON.parse(await file.text());
      await request("/api/restore", { method: "POST", body: JSON.stringify(payload) });
      await loadState();
      showToast("백업을 성공적으로 복원했습니다.");
    } catch (err) {
      console.error(err);
      alert("백업 파일 복원에 실패했습니다. 올바른 백업 파일(JSON)인지 확인해 주세요.\n오류: " + err.message);
    } finally {
      event.target.value = "";
    }
  });
}

function shiftMonth(delta) {
  const date = new Date(state.year, state.month - 1 + delta, 1);
  state.year = date.getFullYear();
  state.month = date.getMonth() + 1;
  loadState();
}

function switchView(view) {
  state.view = view;
  renderShell();
  renderWorkflow();
  if (state.data) {
    renderCalendar();
  }
}

async function deleteStudentEvent(eventId) {
  await request(`/api/student-events?id=${eventId}`, { method: "DELETE" });
  clearEventForm();
  await loadState();
  showToast("이벤트를 삭제했습니다.");
}

bindEvents();
loadState().catch((error) => {
  console.error(error);
  showToast(error.message);
});
