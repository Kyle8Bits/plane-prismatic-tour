#!/usr/bin/env python3
"""Create well-formed tickets on a Plane board. Standard library only, Python 3.9+.

  plane_ticket.py init --workspace <slug> --project <IDENTIFIER>   write .plane.json in this repo
  plane_ticket.py save-token                                       used by the plugin hook, not by hand
  plane_ticket.py check                                            token, project, Backlog, labels (read-only)
  plane_ticket.py setup-labels                                     create the missing labels
  plane_ticket.py find <word> [<word> ...]                         tickets whose title has these words
  plane_ticket.py template --type bug|feature|update|chore         print the body to fill in (--lang vi: Vietnamese)
  plane_ticket.py create --type bug --area ui --title "..." --body file.md [--priority high] [--start] [--dry-run]
  plane_ticket.py start PROJ-12 [--dry-run]                        move a ticket from Backlog to Todo

Tickets go to Backlog, where a person reads them and moves them to Todo. create --start and
start put one in Todo, so an agent may begin at once: only when the person said so. The token is never printed.
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = ".plane.json"
STATE, START = "Backlog", "Todo"
LABELS = {"bug": "#DC2626", "feature": "#16A34A", "update": "#2563EB", "chore": "#6B7280",
          "ui": "#DB2777", "api": "#7C3AED", "db": "#D97706", "infra": "#0891B2"}
TYPES = ["bug", "feature", "update", "chore"]
AREAS = ["ui", "api", "db", "infra"]
LANGS = {  # done and out of scope: (heading, hint); per type: heading -> hint shown in the template
    "en": {
        "done": ("Acceptance criteria", "something a tester can answer with yes or no"),
        "out": ("Out of scope", "what must not change, or: None"),
        "bug": [("Context", "who is affected, where, how badly"), ("Steps to reproduce", "1. ..."),
                ("Actual", "what happens now"), ("Expected", "what should happen")],
        "feature": [("Context", "who needs it and why"), ("Requirements", "the result wanted")],
        "update": [("Context", "who needs it and why"), ("Current behaviour", "how it works today"),
                   ("New behaviour", "how it should work")],
        "chore": [("Context", "why it is needed"), ("Requirements", "the work to do")],
    },
    "vi": {
        "done": ("Tiêu chí hoàn thành", "điều kiểm tra được bằng có/không"),
        "out": ("Ngoài phạm vi", "những gì không làm, hoặc: Không có"),
        "bug": [("Bối cảnh", "ai gặp, ở đâu, ảnh hưởng thế nào"), ("Các bước tái hiện", "1. ..."),
                ("Thực tế", "điều đang xảy ra"), ("Mong đợi", "điều đúng ra phải xảy ra")],
        "feature": [("Bối cảnh", "ai cần, vì sao"), ("Yêu cầu", "kết quả mong muốn")],
        "update": [("Bối cảnh", "ai cần, vì sao"), ("Hiện tại", "đang hoạt động thế nào"),
                   ("Sau khi đổi", "sẽ hoạt động thế nào")],
        "chore": [("Bối cảnh", "vì sao cần làm"), ("Yêu cầu", "việc cần làm")],
    },
}
SECRETS = re.compile(
    r"plane_api_\w{8,}|\bsk-[\w-]{16,}|\bxox[a-z]-[\w-]{10,}|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|://[^\s/:@]+:[^\s/@]+@"
    r"|\b(?:password|passwd|secret|token|api[_-]?key|mật khẩu)\s*[:=]\s*[^\s<]{6,}", re.I)


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


# --- Plane API ---------------------------------------------------------------------------------

KEYCHAIN = "plane-ticket-token"  # filled from the plugin's setup prompt; apart from a hand-made plane-api-token
TOKEN_FILE = Path("~/.config/plane-ticket/token").expanduser()  # same, where there is no macOS keychain


def keychain(service):
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-w"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def saved_token():
    if sys.platform == "darwin":
        return keychain(KEYCHAIN)
    return TOKEN_FILE.read_text().strip() if TOKEN_FILE.is_file() else ""


def cmd_save_token(_):
    """Claude Code gives the token typed at setup only to hooks: keep it where this script can read it."""
    t = os.environ.get("CLAUDE_PLUGIN_OPTION_PLANE_TOKEN", "").strip()
    if not t or t == saved_token():
        return
    if not re.fullmatch(r"[\w.-]+", t):
        fail("plane-ticket: the token has unexpected characters; set it again with /plugin")
    if sys.platform == "darwin":  # through stdin, so the value never shows in the process list
        r = subprocess.run(["security", "-i"], capture_output=True, text=True,
                           input=f'add-generic-password -U -a "plane-ticket" -s "{KEYCHAIN}" -w "{t}"\n')
        if r.returncode or saved_token() != t:
            fail("plane-ticket: could not save the token in the keychain (is it locked?)")
    else:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(t)


def token():
    t = os.environ.get("PLANE_API_TOKEN", "").strip() or saved_token()
    creds = Path("~/.config/ai-workflow/credentials").expanduser()
    if not t and creds.is_file():
        for line in creds.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "PLANE_API_TOKEN":
                t = v.strip().strip("'\"") or t
    if not t and sys.platform == "darwin":
        t = keychain("plane-api-token")
    if not t:
        fail("No Plane token. The person stores it (never in chat); see Setup in SKILL.md.", 78)
    return t


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # following one would send the token to another address
        return None


def api(method, path, params=None, body=None):
    # The address comes only from the environment: a repo's .plane.json must not decide where the token goes.
    base = os.environ.get("PLANE_API_URL", "https://api.plane.so").rstrip("/")
    url = f"{base}/api/v2/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Api-Key": token(), "Content-Type": "application/json",
                                          "User-Agent": "plane-ticket"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        hint = {401: " (token wrong or expired)", 403: " (no access)", 404: " (wrong workspace/project, or no access)",
                429: " (rate limited, wait a minute)"}.get(e.code, "")
        fail(f"Plane answered HTTP {e.code}{hint}: {e.read().decode(errors='replace')[:500]}")
    except (urllib.error.URLError, TimeoutError) as e:
        extra = " The ticket may still have been created: run find before trying again." if method == "POST" else ""
        fail(f"Cannot reach Plane: {getattr(e, 'reason', e)}.{extra}")


def listing(path, **params):
    items, offset = [], 0
    while True:
        page = api("GET", path, {**params, "per_page": 100, "offset": offset})
        items += page["data"]
        offset = page.get("next")
        if not offset:
            return items


def config():
    for d in [Path.cwd(), *Path.cwd().parents]:
        f = d / CONFIG
        if f.is_file():
            try:
                c = json.loads(f.read_text(encoding="utf-8"))
                ok = re.fullmatch(r"[\w-]+", c["workspace"]) and re.fullmatch(r"[0-9a-fA-F-]{36}", c["project_id"])
            except (ValueError, KeyError, TypeError):
                ok = False
            if not ok:
                fail(f"{f} is not valid; run init again")
            return c
    fail(f"No {CONFIG} here or above. Run: init --workspace <slug> --project <IDENTIFIER>", 78)


def project_path(c, rest):
    return f"workspaces/{c['workspace']}/projects/{c['project_id']}/{rest}"


def link(c, identifier):
    return f"{os.environ.get('PLANE_WEB_URL', 'https://app.plane.so').rstrip('/')}/{c['workspace']}/browse/{identifier}/"


def missing_labels(c):
    have = {x["name"].lower() for x in listing(project_path(c, "labels/"))}
    return [n for n in LABELS if n not in have]


def states(c):
    return {s["id"]: s["name"] for s in listing(project_path(c, "states/"))}


# --- ticket body -------------------------------------------------------------------------------

def template(kind, lang="en"):
    t = LANGS[lang]
    parts = [f"## {h}\n<{hint}>" for h, hint in t[kind]]
    parts += ["## {}\n- [ ] <{}>".format(*t["done"]), "## {}\n<{}>".format(*t["out"])]
    return "\n\n".join(parts) + "\n"


def problems(kind, title, body):
    out = []
    if not title:
        out.append("title is empty")
    if len(title) > 255:
        out.append("title is longer than 255 characters")
    if re.match(r"\s*(\[|(bug|feature|update|chore|fix|feat|ui)\s*[:\-–])", title, re.I):
        out.append("title has a prefix; the type is a label")
    sections, cur = {}, None
    for line in body.splitlines():
        m = re.match(r"##\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1).lower()
            sections[cur] = ""
        elif cur:
            sections[cur] += line + "\n"
    # headings are all English or all Vietnamese; the text under them may be in any language
    t = LANGS["vi" if any(h.lower() in sections for h, _ in [*LANGS["vi"][kind], LANGS["vi"]["done"]]) else "en"]
    done = t["done"][0]
    for h in [h for h, _ in [*t[kind], t["done"], t["out"]]]:
        if not sections.get(h.lower(), "").strip():
            out.append(f'section "## {h}" is missing or empty')
    if sections.get(done.lower(), "").strip() and not re.search(r"^\s*[-*] \[ \] \S", sections[done.lower()], re.M):
        out.append(f'"{done}" needs at least one "- [ ] ..." line')
    hints = [h for _, h in [*t[kind], t["done"], t["out"]]]
    if any(f"<{h}>" in body for h in hints):
        out.append("template text in <...> is still there")
    if SECRETS.search(title + "\n" + body):
        out.append("looks like it contains a password, token or key; refer to it by name instead")
    return out


def inline(text):
    codes = []

    def keep(m):
        codes.append(f"<code>{html.escape(m.group(1), quote=False)}</code>")
        return f"\0{len(codes) - 1}\0"
    text = html.escape(re.sub(r"`([^`]+)`", keep, text.replace("\0", "")), quote=True)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', text)
    return re.sub(r"\0(\d+)\0", lambda m: codes[int(m.group(1))], text)


def to_html(md):
    """Small Markdown subset: headings, lists, paragraphs, code fences, bold, code, links."""
    out, open_list, para, fence = [], None, [], None

    def flush(keep_list=False):
        nonlocal open_list
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if open_list and not keep_list:
            out.append(f"</{open_list}>")
            open_list = None
    for line in md.splitlines():
        if line.strip().startswith("```"):
            if fence is None:
                flush()
                fence = []
            else:
                out.append(f"<pre><code>{html.escape(chr(10).join(fence), quote=False)}</code></pre>")
                fence = None
            continue
        if fence is not None:
            fence.append(line)
            continue
        head = re.match(r"(#{1,4})\s+(.+)", line)
        item = re.match(r"\s*(?:([-*])|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.+)", line)
        if head:
            flush()
            n = len(head.group(1))
            out.append(f"<h{n}>{inline(head.group(2).strip())}</h{n}>")
        elif item:
            tag = "ul" if item.group(1) else "ol"
            flush(keep_list=open_list == tag)
            if not open_list:
                out.append(f"<{tag}>")
                open_list = tag
            out.append(f"<li>{inline(item.group(2).strip())}</li>")
        elif line.strip():
            if open_list:
                flush()
            para.append(line.strip())
        else:
            flush()
    if fence is not None:
        out.append(f"<pre><code>{html.escape(chr(10).join(fence), quote=False)}</code></pre>")
    flush()
    return "".join(out)


# --- commands ----------------------------------------------------------------------------------

def cmd_init(a):
    if not re.fullmatch(r"[\w-]+", a.workspace):
        fail("--workspace is the slug from app.plane.so/<slug>/")
    found = listing(f"workspaces/{a.workspace}/projects/")
    match = [p for p in found if p["identifier"].lower() == a.project.lower()]
    if not match:
        fail(f"No project {a.project}. Available: " + (", ".join(p["identifier"] for p in found) or "none"))
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    f = Path(r.stdout.strip() if r.returncode == 0 else ".") / CONFIG
    if f.exists() and not a.force:
        fail(f"{f} exists; --force to replace it")
    f.write_text(json.dumps({"workspace": a.workspace, "project": match[0]["identifier"],
                             "project_id": match[0]["id"]}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {f} (no secret in it, commit it)")


def cmd_check(_):
    c = config()
    missing = missing_labels(c)
    backlog = STATE.lower() in [n.lower() for n in states(c).values()]
    print(f"project  {c['workspace']}/{c.get('project', c['project_id'])}: ok")
    print(f"{STATE}  {'ok' if backlog else 'MISSING: add this column on the board'}")
    print("labels   " + ("ok" if not missing else "MISSING: " + ", ".join(missing) + " (setup-labels creates them)"))
    return 0 if backlog and not missing else 1


def cmd_setup_labels(_):
    c = config()
    missing = missing_labels(c)
    for n in missing:
        api("POST", project_path(c, "labels/"), body={"name": n, "color": LABELS[n]})
        print(f"created label {n}")
    if not missing:
        print("labels already there")


def cmd_find(a):
    c = config()
    hits = {}
    for w in a.words:
        for x in listing(project_path(c, "work-items/"), search=w):
            hits.setdefault(x["id"], [0, x])[0] += 1
    if not hits:
        print("no match")
        return
    names = states(c)
    for n, x in sorted(hits.values(), key=lambda h: -h[0])[:20]:
        print(f"{x['identifier']}  [{names.get(x['state_id'], '?')}]  {x['name']}  {link(c, x['identifier'])}")


def cmd_template(a):
    print(template(a.type, a.lang), end="")


def cmd_create(a):
    title = unicodedata.normalize("NFC", a.title).strip()
    raw = sys.stdin.read() if a.body == "-" else Path(a.body).read_text(encoding="utf-8")
    body = unicodedata.normalize("NFC", raw)
    bad = problems(a.type, title, body)
    if bad:
        fail("Ticket not created:\n" + "\n".join(f"- {b}" for b in bad), 65)
    labels = [a.type, *dict.fromkeys(a.area)]
    column = START if a.start else STATE
    c = config()
    if a.dry_run:
        print(f"would create in {c['workspace']}/{c.get('project', c['project_id'])}, {column}\n"
              f"title:    {title}\nlabels:   {', '.join(labels)}\npriority: {a.priority}\n\n{body.strip()}")
        return
    missing = [n for n in missing_labels(c) if n in labels]
    if missing:
        fail(f"Labels missing on the board: {', '.join(missing)}. Run setup-labels (ask the person first).")
    if not a.allow_duplicate:
        same = [x for x in listing(project_path(c, "work-items/"), search=title)
                if unicodedata.normalize("NFC", x["name"]).strip().lower() == title.lower()]
        if same:
            fail(f"Same title already exists: {link(c, same[0]['identifier'])} (--allow-duplicate to create anyway)")
    payload = {"name": title, "description_html": to_html(body), "state": column, "labels": labels, "priority": a.priority}
    if a.parent:
        payload["parent"] = a.parent
    x = api("POST", project_path(c, "work-items/"), body=payload)
    print(f"created {x['identifier']} in {column}: {link(c, x['identifier'])}")


def cmd_start(a):
    c = config()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*-\d+", a.ticket):
        fail("name one ticket, like PROJ-12")
    x = api("GET", project_path(c, f"work-items/{a.ticket.upper()}/"))
    names = states(c)
    now = names.get(x["state_id"], "?")
    if now.lower() != STATE.lower():
        fail(f"{x['identifier']} is in {now}, not in {STATE}; nothing was changed", 3)
    todo = next((i for i, n in names.items() if n.lower() == START.lower()), None)
    if not todo:
        fail(f"The board has no column {START}; nothing was changed")
    if not a.dry_run:
        api("PATCH", project_path(c, f"work-items/{x['id']}/"), body={"state_id": todo})
    print(f"{'would move' if a.dry_run else 'moved'} {x['identifier']} from {now} to {START}: {x['name']}  {link(c, x['identifier'])}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--workspace", required=True)
    p.add_argument("--project", required=True, help="project identifier, the PROJ in PROJ-12")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)
    sub.add_parser("save-token").set_defaults(fn=cmd_save_token)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("setup-labels").set_defaults(fn=cmd_setup_labels)
    p = sub.add_parser("find")
    p.add_argument("words", nargs="+")
    p.set_defaults(fn=cmd_find)
    p = sub.add_parser("template")
    p.add_argument("--type", choices=TYPES, required=True)
    p.add_argument("--lang", choices=list(LANGS), default="en", help="language of the headings")
    p.set_defaults(fn=cmd_template)
    p = sub.add_parser("create")
    p.add_argument("--type", choices=TYPES, required=True)
    p.add_argument("--area", choices=AREAS, action="append", required=True, help="repeatable")
    p.add_argument("--title", required=True)
    p.add_argument("--body", required=True, help="Markdown file, or - for stdin")
    p.add_argument("--priority", choices=["urgent", "high", "medium", "low", "none"], default="none")
    p.add_argument("--parent", help="identifier of the parent ticket, e.g. PROJ-12")
    p.add_argument("--start", action="store_true", help=f"create in {START}: an agent may begin at once")
    p.add_argument("--allow-duplicate", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="validate and show, send nothing")
    p.set_defaults(fn=cmd_create)
    p = sub.add_parser("start")
    p.add_argument("ticket", help="for example PROJ-12")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_start)
    a = ap.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
