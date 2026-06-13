"""프로그램 진입점."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path


if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.db import AcademyRepository
    from app.gui import AcademyApp
else:
    from .db import AcademyRepository
    from .gui import AcademyApp


def main() -> None:
    repo = AcademyRepository()
    root = tk.Tk()
    AcademyApp(root, repo)
    root.mainloop()


if __name__ == "__main__":
    main()

