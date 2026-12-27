import tempfile
import sys
import json
import contextlib
import io
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import dashboard  # noqa: E402


class Board(unittest.TestCase):
    def test_start(self):
        real_popen = dashboard.subprocess.Popen
        children = []

        def track(*a, **kw):
            proc = real_popen(*a, **kw)
            children.append(proc)
            return proc

        with (
            patch.object(dashboard.subprocess, "Popen", side_effect=track),
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,
            patch.object(dashboard.webbrowser, "open", return_value=True) as op,
            socket.socket() as sock,
        ):
            try:
                sock.bind(("127.0.0.1", 17890))
                sock.listen()
            except OSError:
                pass

            def run(*args):
                out = io.StringIO()
                with (
                    patch.object(sys, "argv", ["dashboard", "--home", tmp, *args]),
                    contextlib.redirect_stdout(out),
                ):
                    dashboard.main()
                return json.loads(out.getvalue())

            try:
                first = run()
                op.assert_called_once_with(first["url"], new=2)
                self.assertNotIn(":17890/", first["url"])
                if first["mode"] == "file":
                    self.assertIn(
                        "AgentCrew live",
                        (Path(tmp) / "dashboard.html").read_text(encoding="utf8"),
                    )
                second = run()
                self.assertTrue(second["reused"])
                self.assertEqual(second["url"], first["url"])
                self.assertEqual(op.call_count, 1)
                run("--open")
                self.assertEqual(op.call_count, 2)
                self.assertFalse(run("--disable-open")["auto_open"])
                print(first["mode"])
            finally:
                run("--stop")
                for proc in children:
                    proc.wait(timeout=8)


    def test_two_dashboards_never_share_a_port(self):
        import monitor
        with monitor.LocalDashboardServer(("127.0.0.1",0),monitor.BaseHTTPRequestHandler) as first:
            with self.assertRaises(OSError):
                with monitor.LocalDashboardServer(first.server_address,monitor.BaseHTTPRequestHandler):
                    self.fail("second dashboard reused the original listener")

    def test_no_path_is_not_a_runnable_adapter(self):
        import inventory
        with patch.object(dashboard.crew.shutil,"which",return_value=None), patch.dict(
                dashboard.os.environ,{"USERPROFILE":str(Path.home()),"HOME":str(Path.home())},clear=True), patch.object(inventory.Path,"is_file",return_value=False):
            tools=dashboard.crew.discover()
        self.assertFalse(any(v["adapter"] for v in tools.values() if not v["path"]))

    def test_unconfigured_external_handoff_stays_closed(self):
        import guard,relay
        with patch.object(guard,"DEFAULT_HANDOFF_SCRIPT",None), patch.object(relay,"DEFAULT_HANDOFF_SCRIPT",None):
            self.assertIsNone(guard._read_handoff_holder(project_id="example"))
            self.assertEqual(relay.handoff_busy("example"),"unknown-handoff")


if __name__ == "__main__":
    unittest.main()
