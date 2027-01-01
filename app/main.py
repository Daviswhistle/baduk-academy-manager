"""프로그램 진입점 및 로컬 서버 제어 런처."""

from __future__ import annotations

import argparse
import sys
import tkinter as tk
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading
from tkinter import messagebox, ttk
import webbrowser

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.db import AcademyRepository
    from app.gui import AcademyApp
    from app.server import AcademyHandler, choose_port
else:
    from .db import AcademyRepository
    from .gui import AcademyApp
    from .server import AcademyHandler, choose_port


class WebServerThread(threading.Thread):
    """백그라운드에서 웹 서버를 안전하게 구동하고 정지하기 위한 데몬 스레드."""

    def __init__(self, repo: AcademyRepository, port: int) -> None:
        super().__init__()
        self.repo = repo
        self.port = port
        self.daemon = True
        self.failure: str | None = None

        # 포트 바인딩 예외를 메인 스레드에서 즉시 잡을 수 있도록 초기화 시 소켓을 연다.
        handler = type("BoundAcademyHandler", (AcademyHandler,), {})
        handler.repo = self.repo
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler)

    def run(self) -> None:
        try:
            self.server.serve_forever()
        except Exception as exc:
            self.failure = str(exc) or type(exc).__name__
        finally:
            self.server.server_close()

    def stop(self) -> None:
        if self.is_alive():
            self.server.shutdown()
            self.join()


class LauncherApp:
    """웹 서버 실행 상태를 모니터링하고 제어하는 미니 GUI 런처."""

    def __init__(self, root: tk.Tk, repo: AcademyRepository, port: int = 8765) -> None:
        self.root = root
        self.repo = repo

        # 사용 가능한 포트 자동 선택 및 서버 초기화
        try:
            self.port = choose_port(port)
            self.server_thread = WebServerThread(self.repo, self.port)
            self.server_thread.start()
        except Exception as e:
            messagebox.showerror(
                "서버 시작 실패",
                f"로컬 웹 서버를 구동하지 못했습니다.\n포트가 점유 중인지 확인해 주세요.\n오류: {e}",
            )
            self.root.destroy()
            return

        # 창 크기 및 기본 속성 설정
        self.root.title("바둑학원 출석 청구 관리")
        self.root.geometry("400x200")
        self.root.resizable(False, False)

        # 테마 스타일 초기화
        style = ttk.Style()
        style.theme_use("clam")

        # 메인 패널 레이아웃 구성
        main_frame = ttk.Frame(root, padding=24)
        main_frame.pack(fill="both", expand=True)

        settings = self.repo.get_settings()
        academy_name = settings.get("academy_name", "바둑학원")

        # 타이틀 라벨
        title_label = ttk.Label(
            main_frame,
            text=f"{academy_name} 관리 서버",
            font=("맑은 고딕", 13, "bold"),
        )
        title_label.pack(pady=(0, 6))

        # 동작 상태 정보 라벨
        self.status_label = ttk.Label(
            main_frame,
            text=f"로컬 웹 서버가 정상 작동 중입니다. (포트: {self.port})",
            font=("맑은 고딕", 10),
            foreground="#10b981",
        )
        self.status_label.pack(pady=(0, 24))

        # 제어 버튼 레이아웃
        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill="x")

        self.open_btn = ttk.Button(
            btn_frame,
            text="브라우저 열기",
            command=self.open_browser,
        )
        self.open_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        exit_btn = ttk.Button(
            btn_frame,
            text="프로그램 종료",
            command=self.on_close,
        )
        exit_btn.pack(side="right", fill="x", expand=True, padx=(6, 0))

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.check_server()
        self.open_browser()

    def check_server(self) -> None:
        if self.server_thread.is_alive():
            self.monitor_id = self.root.after(500, self.check_server)
            return

        self.monitor_id = None
        self.status_label.configure(text="로컬 웹 서버가 중단되었습니다.", foreground="#b91c1c")
        self.open_btn.configure(state="disabled")
        reason = self.server_thread.failure or "서버가 예기치 않게 종료되었습니다."
        messagebox.showerror("서버 중단", f"{reason}\n프로그램을 다시 실행해 주세요.", parent=self.root)

    def open_browser(self) -> None:
        if self.server_thread.is_alive():
            webbrowser.open(f"http://127.0.0.1:{self.port}/")

    def on_close(self) -> None:
        if self.monitor_id is not None:
            self.root.after_cancel(self.monitor_id)
        self.server_thread.stop()
        self.root.destroy()


def main() -> None:
    parser = argparse.ArgumentParser(description="바둑학원 출석 청구 관리")
    parser.add_argument("--legacy", action="store_true", help="레거시 Tkinter GUI 실행")
    parser.add_argument("--port", type=int, default=8765, help="서버 포트 번호")
    parser.add_argument("--db", type=str, default=None, help="데이터베이스 경로")
    args = parser.parse_args()

    if not (1 <= args.port <= 65535):
        parser.error("포트 번호는 1에서 65535 사이여야 합니다.")

    repo = AcademyRepository(args.db)
    root = tk.Tk()

    if args.legacy:
        # 레거시 데스크톱 GUI 단독 실행
        AcademyApp(root, repo)
    else:
        # 모던 웹 GUI를 구동하고 제어하는 미니 런처 실행
        LauncherApp(root, repo, args.port)

    root.mainloop()


if __name__ == "__main__":
    main()
