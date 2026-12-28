"""plane_ticket.py against a fake Plane; never touches the real API, HOME or keychain."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/plane-ticket/skills/plane-ticket/scripts/plane_ticket.py"
PID = "00000000-0000-0000-0000-000000000001"
BUG = """## Context
New users & <admin>

## Steps to reproduce
1. Open the form
2. Press **Save**

## Actual
Nothing happens in `form.tsx`

## Expected
An error shows

## Acceptance criteria
- [ ] Leaving the email empty shows an error

## Out of scope
None
"""
BUG_VI = """## Bối cảnh
Người dùng mới & <admin>

## Các bước tái hiện
1. Mở form
2. Bấm **Lưu**

## Thực tế
Không có gì xảy ra ở `form.tsx`

## Mong đợi
Hiện lỗi

## Tiêu chí hoàn thành
- [ ] Bỏ trống email thì hiện lỗi

## Ngoài phạm vi
Không có
"""


class FakePlane:
    def __init__(self):
        self.calls, self.status = [], 200
        self.labels = [{"id": "l1", "name": "Bug"}, {"id": "l2", "name": "ui"}]
        self.items = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def reply(self, code, data, headers=()):
                raw = json.dumps(data).encode()
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def handle_any(self):
                url = urllib.parse.urlparse(self.path)
                q = dict(urllib.parse.parse_qsl(url.query))
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
                fake.calls.append((self.command, url.path, body, self.headers.get("X-Api-Key")))
                if fake.status == 302:
                    return self.reply(302, {}, [("Location", "/elsewhere")])
                if fake.status != 200:
                    return self.reply(fake.status, {"detail": "nope"})
                kind = url.path.rstrip("/").split("/")[-1]
                item = next((x for x in fake.items if kind in (x["id"], x["identifier"])), None)
                if item:
                    item.update(body or {})
                    return self.reply(200, item)
                if self.command == "POST":
                    if kind == "labels":
                        fake.labels.append({"id": body["name"], "name": body["name"]})
                    return self.reply(201, {"id": "x", "identifier": "DEMO-9", **body})
                rows = {"projects": [{"id": PID, "identifier": "DEMO"}], "labels": fake.labels, "work-items": fake.items,
                        "states": [{"id": "s1", "name": "Backlog"}, {"id": "s2", "name": "Todo"}]}[kind]
                rows = [r for r in rows if q.get("search", "").lower() in r.get("name", "").lower()]
                start, size = int(q["offset"]), int(q["per_page"])
                more = start + size < len(rows)
                self.reply(200, {"data": rows[start:start + size], "next": start + size if more else None})

            do_GET = do_POST = do_PATCH = handle_any

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


class TestPlaneTicket(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.plane = FakePlane()
        self.addCleanup(self.plane.server.server_close)
        self.addCleanup(self.plane.server.shutdown)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "PLANE_API_TOKEN": "tok-value",
                    "PLANE_API_URL": self.plane.url, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        (self.tmp / ".plane.json").write_text(json.dumps({"workspace": "demo", "project": "DEMO", "project_id": PID}))
        self.body = self.tmp / "body.md"
        self.body.write_text(BUG, encoding="utf-8")

    def run_it(self, *args, cwd=None, env=None):
        r = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=cwd or self.tmp, env={**self.env, **(env or {})},
                           capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertNotIn("tok-value", r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def create(self, *extra, title="Save button does nothing"):
        return self.run_it("create", "--type", "bug", "--area", "ui", "--title", title, "--body", self.body, *extra)

    def test_create_goes_to_backlog_with_labels(self):
        r = self.create("--priority", "high")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DEMO-9", r.stdout)
        (_, path, body, key), = self.plane.posts()
        self.assertEqual(path, f"/api/v2/workspaces/demo/projects/{PID}/work-items/")
        self.assertEqual(key, "tok-value")
        self.assertEqual((body["state"], body["labels"], body["priority"]), ("Backlog", ["bug", "ui"], "high"))
        for part in ("&amp; &lt;admin&gt;", "<ol><li>Open the form</li><li>Press <strong>Save</strong></li></ol>",
                     "<code>form.tsx</code>", "<ul><li>Leaving the email empty shows an error</li></ul>"):
            self.assertIn(part, body["description_html"])

    def test_dry_run_sends_nothing(self):
        r = self.create("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.plane.calls, [])

    def test_start_creates_in_todo(self):
        self.assertIn("DEMO, Todo", self.create("--start", "--dry-run").stdout)
        self.assertEqual(self.plane.calls, [])
        r = self.create("--start")
        self.assertIn("created DEMO-9 in Todo", r.stdout)
        self.assertEqual([p[2]["state"] for p in self.plane.posts()], ["Todo"])

    def test_start_moves_only_from_backlog(self):
        self.plane.items = [{"id": "i4", "identifier": "DEMO-4", "name": "Keep the code", "state_id": "s1"}]
        writes = lambda: [c[:3] for c in self.plane.calls if c[0] != "GET"]
        self.assertIn("would move DEMO-4", self.run_it("start", "DEMO-4", "--dry-run").stdout)
        self.assertEqual(self.run_it("start", "../labels").returncode, 1)
        self.assertEqual(writes(), [])
        self.assertIn("moved DEMO-4 from Backlog to Todo: Keep the code", self.run_it("start", "demo-4").stdout)
        self.assertEqual(writes(), [("PATCH", f"/api/v2/workspaces/demo/projects/{PID}/work-items/i4/", {"state_id": "s2"})])
        again = self.run_it("start", "DEMO-4")
        self.assertEqual((again.returncode, len(writes())), (3, 1))
        self.assertIn("is in Todo", again.stderr)

    def test_no_other_column_can_be_chosen(self):
        self.assertEqual(self.create("--state", "In Progress").returncode, 2)

    def test_bad_tickets_are_refused(self):
        cases = {
            "missing or empty": BUG.replace("## Actual", "## Other"),
            "at least one": BUG.replace("- [ ] ", ""),
            "password, token": BUG + "\npassword: hunter2hunter2\n",
            "template text": BUG.replace("An error shows\n", "<what should happen>\n"),
        }
        for expected, text in cases.items():
            with self.subTest(expected):
                self.body.write_text(text, encoding="utf-8")
                r = self.create()
                self.assertEqual(r.returncode, 65)
                self.assertIn(expected, r.stderr)
                self.assertNotIn("hunter2", r.stderr)
        self.body.write_text(BUG, encoding="utf-8")
        for title in ("[BUG] Save button", "Bug: Save button", "", "x" * 256):
            with self.subTest(title[:12]):
                self.assertEqual(self.create(title=title).returncode, 65)
        self.assertEqual(self.plane.calls, [])

    def test_every_filled_template_passes(self):
        for kind, lang in ((k, l) for k in ("bug", "feature", "update", "chore") for l in ("en", "vi")):
            with self.subTest(kind=kind, lang=lang):
                blank = self.run_it("template", "--type", kind, "--lang", lang).stdout
                if lang == "en":
                    self.assertEqual(blank, self.run_it("template", "--type", kind).stdout, "English is the default")
                    self.assertTrue(blank.isascii())
                self.body.write_text(blank, encoding="utf-8")
                args = ("create", "--type", kind, "--area", "api", "--title", "T", "--body", self.body, "--dry-run")
                self.assertEqual(self.run_it(*args).returncode, 65)
                self.body.write_text(blank.replace("<", "").replace(">", ""), encoding="utf-8")
                self.assertEqual(self.run_it(*args).returncode, 0)

    def test_vietnamese_ticket(self):
        self.body.write_text(BUG_VI, encoding="utf-8")
        self.assertEqual(self.create(title="Nút Lưu không phản hồi").returncode, 0)
        self.assertIn("<li>Mở form</li>", self.plane.posts()[0][2]["description_html"])
        self.body.write_text(BUG_VI.replace("## Mong đợi", "## Expected"), encoding="utf-8")
        self.assertIn("Mong đợi", self.create("--dry-run").stderr, "one language for the headings")

    def test_same_title_is_refused(self):
        self.plane.items = [{"id": "i1", "identifier": "DEMO-3", "name": "save button does nothing", "state_id": "s2"}]
        r = self.create()
        self.assertEqual(r.returncode, 1)
        self.assertIn("DEMO-3", r.stderr)
        self.assertEqual(self.plane.posts(), [])
        self.assertEqual(self.create("--allow-duplicate").returncode, 0)

    def test_find_ranks_and_reads_all_pages(self):
        self.plane.items = [{"id": f"i{n}", "identifier": f"DEMO-{n}", "name": f"form {n}", "state_id": "s2"} for n in range(149)]
        self.plane.items.append({"id": "best", "identifier": "DEMO-500", "name": "form email", "state_id": "s2"})
        out = self.run_it("find", "form", "email").stdout.splitlines()
        self.assertTrue(out[0].startswith("DEMO-500  [Todo]"), out[0])

    def test_labels_check_and_setup(self):
        r = self.run_it("check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("feature", r.stdout)
        self.assertEqual(self.plane.posts(), [], "check is read-only")
        self.assertEqual(self.run_it("setup-labels").returncode, 0)
        self.assertEqual(len(self.plane.posts()), 6)
        self.assertEqual(self.run_it("check").returncode, 0)

    def test_create_needs_the_labels(self):
        self.plane.labels = []
        r = self.create()
        self.assertEqual(r.returncode, 1)
        self.assertIn("setup-labels", r.stderr)
        self.assertEqual(self.plane.posts(), [])

    def test_init_writes_config_at_the_git_root(self):
        repo = self.tmp / "repo"
        (repo / "src").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        r = self.run_it("init", "--workspace", "demo", "--project", "demo", cwd=repo / "src")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((repo / ".plane.json").read_text())["project_id"], PID)
        self.assertEqual(self.run_it("init", "--workspace", "demo", "--project", "demo", cwd=repo).returncode, 1)

    def test_config_cannot_redirect_the_token(self):
        cfg = {"workspace": "demo", "project_id": PID, "api_url": "http://evil.example", "PLANE_API_URL": "http://evil.example"}
        (self.tmp / ".plane.json").write_text(json.dumps(cfg))
        self.run_it("check")
        self.assertTrue(self.plane.calls, "still talks to the address from the environment")
        (self.tmp / ".plane.json").write_text(json.dumps({"workspace": "../../x", "project_id": PID}))
        self.assertIn("not valid", self.run_it("check").stderr)

    def test_token_typed_at_setup_reaches_the_script(self):
        # stands in for the macOS keychain; elsewhere the script uses a file under the fake HOME
        fake = self.tmp / "bin" / "security"
        fake.parent.mkdir()
        fake.write_text(f"""#!{sys.executable}
import re, sys
from pathlib import Path
store = Path({str(self.tmp / 'keychain')!r})
if sys.argv[1] == "-i":
    service, value = re.search(r'-s "(.+?)" -w "(.+?)"', sys.stdin.read()).groups()
    store.write_text(service + " " + value)
elif store.exists() and store.read_text().split()[0] == sys.argv[3]:
    print(store.read_text().split()[1])
else:
    sys.exit(44)
""")
        fake.chmod(0o755)
        del self.env["PLANE_API_TOKEN"]
        self.env["PATH"] = f"{fake.parent}:{self.env['PATH']}"
        self.assertEqual(self.run_it("check").returncode, 78, "no token yet")
        self.assertEqual(self.run_it("save-token").returncode, 0, "nothing typed: stays quiet")
        for typed in ("tok-value", "tok-value-2"):
            r = self.run_it("save-token", env={"CLAUDE_PLUGIN_OPTION_PLANE_TOKEN": typed})
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
            self.run_it("check")
            self.assertEqual(self.plane.calls[-1][3], typed)
        r = self.run_it("save-token", env={"CLAUDE_PLUGIN_OPTION_PLANE_TOKEN": 'x" -s other'})
        self.assertEqual(r.returncode, 1)
        saved = self.tmp / ".config/plane-ticket/token"
        if saved.exists():
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

    def test_api_errors_are_readable(self):
        for status, text in ((401, "token wrong"), (404, "wrong workspace"), (302, "HTTP 302")):
            with self.subTest(status):
                self.plane.status = status
                self.plane.calls.clear()
                r = self.run_it("check")
                self.assertEqual(r.returncode, 1)
                self.assertIn(text, r.stderr)
                self.assertEqual(len(self.plane.calls), 1, "no redirect followed, no retry")


if __name__ == "__main__":
    unittest.main()
