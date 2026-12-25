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


if __name__ == "__main__":
    unittest.main()
