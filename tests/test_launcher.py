import threading
import unittest
from unittest.mock import Mock, patch

from app.main import LauncherApp


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.server = self.enterContext(patch("app.main.ThreadingHTTPServer")).return_value
        self.enterContext(patch("app.main.choose_port", return_value=8765))
        self.browse = self.enterContext(patch("app.main.webbrowser.open"))
        self.error = self.enterContext(patch("app.main.messagebox.showerror"))
        widgets = self.enterContext(patch("app.main.ttk"))
        self.status = Mock()
        self.open_button = Mock()
        widgets.Label.side_effect = [Mock(), self.status]
        widgets.Button.side_effect = [self.open_button, Mock()]
        self.finish = threading.Event()
        self.server.shutdown.side_effect = self.finish.set
        self.addCleanup(self.finish.set)

    def start(self, error=None):
        def serve():
            if not self.finish.wait(timeout=5):
                raise TimeoutError("server did not stop")
            if error:
                raise error

        self.server.serve_forever.side_effect = serve
        return LauncherApp(self.root, Mock())

    def test_server_error_disables_browser_and_reports_failure_on_gui_thread(self):
        app = self.start(OSError("socket failed"))
        self.browse.assert_called_once_with("http://127.0.0.1:8765/")
        self.finish.set()
        app.server_thread.join(timeout=2)
        self.server.server_close.assert_called_once()
        self.error.assert_not_called()

        app.open_browser()
        self.browse.assert_called_once()
        self.root.after.call_args.args[1]()
        self.assertIn("중단", self.status.configure.call_args.kwargs["text"])
        self.open_button.configure.assert_called_once_with(state="disabled")
        self.error.assert_called_once()
        self.assertIn("socket failed", self.error.call_args.args[1])
        app.on_close()
        self.server.shutdown.assert_not_called()
        self.root.destroy.assert_called_once()

    def test_normal_close_stops_monitor_and_server_without_warning(self):
        app = self.start()
        app.on_close()
        self.root.after_cancel.assert_called_once_with(self.root.after.return_value)
        self.server.shutdown.assert_called_once()
        self.server.server_close.assert_called_once()
        self.root.destroy.assert_called_once()
        self.error.assert_not_called()
