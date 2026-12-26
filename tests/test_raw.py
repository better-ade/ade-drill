"""Tests of the raw-Ubuntu drill's own parts (story D4). No network, no Docker: the drill itself runs in CI."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(ROOT, "drills", "raw")
G = os.path.join(ROOT, "drills", "golden")
sys.path.insert(0, R)
import flow  # noqa: E402

# ade 0.2.22's prompts, as the drill's converse sees them (the screen's last line)
CHROMIUM = "Install Chromium for the agents' browser (about 150 MB)? This runs: npx -y @playwright/mcp@0.0.84 install-browser --with-deps chromium [y/N]"
EXTRAS = "Install bat poppler-utils chafa now? This runs: sudo apt-get install -y bat poppler-utils chafa [y/N]"
CLAUDE = "Claude Code is not installed. Install it now? This runs: curl -fsSL https://claude.ai/install.sh | bash [y/N]"


def raw_run():
    """drills/raw/run.py, by its path; what it sets in the environment when loaded is put back"""
    keep = dict(os.environ)
    try:
        spec = importlib.util.spec_from_file_location("raw_run", os.path.join(R, "run.py"))
        run = importlib.util.module_from_spec(spec); spec.loader.exec_module(run); return run
    finally: os.environ.clear(); os.environ.update(keep)

README = """# ade

## Install

**Today** (needs `git` and Bash):

```bash
git clone https://github.com/better-ade/ade-cli && cd ade-cli && ./install.sh
```

Or in one line:

```bash
curl -fsSL https://raw.githubusercontent.com/better-ade/ade-cli/main/install.sh | bash
```

## Quick start

```bash
ade help                         # every command, one line each
ade version                      # ade 0.2.8
ade project add ~/Project/api ~/Project/web    # each becomes projects/<name>
```

`ade setup` is the guide, one step at a time. `ade hub new my-hub` creates the hub.

## How ade fits
"""


class Readme(unittest.TestCase):
    def test_readme_steps_are_read_from_the_readme(self):
        s = flow.readme_steps(README)
        self.assertEqual(s["install"], "curl -fsSL https://raw.githubusercontent.com/better-ade/ade-cli/main/install.sh | bash")
        self.assertEqual(s["quick"], ["ade help", "ade version"])
        self.assertEqual(s["setup"], "ade setup")
        self.assertEqual(s["project_add"], "ade project add")
        self.assertEqual(s["hub_new"], "ade hub new")
        # ade main is installed the README's other way: its checkout's install.sh
        self.assertEqual(s["clone"], "git clone https://github.com/better-ade/ade-cli && cd ade-cli && ./install.sh")

    def test_readme_without_the_install_line_fails(self):
        with self.assertRaises(ValueError) as e: flow.readme_steps(README.replace("| bash", "| sh"))
        self.assertIn("Install", str(e.exception))
        with self.assertRaises(ValueError): flow.readme_steps(README.replace("`ade setup`", "`ade guide`"))
        with self.assertRaises(ValueError): flow.readme_steps(README.replace("ade version ", "ade --version "))


class Missing(unittest.TestCase):
    def test_missing_tools_are_found_on_the_screen(self):
        text = ("bash: line 1: curl: command not found\n"
                "Command 'git' not found, but can be installed with:\nsudo apt install git\n"
                "install: needs python3\n"
                "Install git python3 tmux gh gitleaks now? This runs: sudo apt-get install -y git python3 tmux gh gitleaks [y/N] y\n"
                "E: Unable to locate package gitleaks\n"
                "/home/you/hubs/h/bin/work: line 148: ps: command not found\n")
        got = flow.missing_tools("install", text)
        self.assertEqual([(t, h) for t, h, _ in got], [
            ("curl", "command not found"), ("git", "command not found (command-not-found)"), ("python3", "the installer needs it"),
            ("git", "the guide offered to install it"), ("python3", "the guide offered to install it"), ("tmux", "the guide offered to install it"),
            ("gh", "the guide offered to install it"), ("gitleaks", "the guide offered to install it"),
            ("gitleaks", "apt cannot find the package"), ("ps", "command not found")])
        self.assertEqual(got[0][2], "bash: line 1: curl: command not found")

    def test_fix_follows_the_screen_advice_only(self):
        # command-not-found's advice: the apt line, not the snap one
        f = flow.fix_for("Command 'curl' not found, but can be installed with:\nsudo snap install curl  # version 8\nsudo apt  install curl\n", set())
        self.assertEqual(f, ("the screen says: sudo apt  install curl", ["sudo apt-get install -y curl"], "advised"))
        # command-not-found for a person outside the sudo group: a bare apt line; "Please ask..." is not a command
        f = flow.fix_for("Command 'git' not found, but can be installed with:\napt install git\nPlease ask your administrator.\nbash: line 1: Please: command not found\n", set())
        self.assertEqual(f, ("the screen says: apt install git", ["sudo apt-get install -y git"], "advised"))
        # ade's own line: apt-get update first
        f = flow.fix_for("sudo apt-get install -y git failed (exit 100); when apt cannot find a package, run apt-get update first\n", set())
        self.assertEqual(f[1], ["sudo apt-get update"])
        # git identity, as ade names it
        f = flow.fix_for("git has no name and email yet: git config --global user.name and user.email\n", set())
        self.assertEqual(f[1][0], 'git config --global user.name "Drill Owner"')
        # no advice: the package a person would guess, marked unadvised
        f = flow.fix_for("bash: line 1: curl: command not found\n", set())
        self.assertEqual(f, ("no advice on the screen: curl: command not found", ["sudo apt-get install -y curl"], "unadvised"))
        self.assertEqual(flow.fix_for("bin/work: line 3: pgrep: command not found\n", set())[1], ["sudo apt-get install -y procps"])
        # ade's own prompt is not advice, a fix is never repeated, and nothing to fix is None
        self.assertIsNone(flow.fix_for("Install tmux now? This runs: sudo apt-get install -y tmux [y/N] n\n", set()))
        self.assertIsNone(flow.fix_for("bash: curl: command not found\n", {"sudo apt-get install -y curl"}))
        self.assertIsNone(flow.fix_for("all good\n", set()))


class Prompts(unittest.TestCase):
    RULES = flow.parse_rules("Install .*now\\? This runs: sudo apt-get install -y bat\tn\n"
                             "Install .*now\\?\ty\n"
                             "Geographic area:\t@pick:Etc\n"
                             "Press Enter when done\t~open a second terminal\t@second-terminal\t@enter\n"
                             "Press Enter when done\t~send your bot any message\t@message-the-bot\t@enter\n"
                             "What now\\?\t@stop\n")

    def test_answers_pick_by_screen_and_context(self):
        a = lambda line, ctx="": flow.answer_for(line, ctx, self.RULES)
        self.assertEqual(a("Install bat chafa now? This runs: sudo apt-get install -y bat chafa [y/N]"), ["n"])
        self.assertEqual(a("Install git tmux now? This runs: sudo apt-get install -y git tmux [y/N]"), ["y"])
        self.assertEqual(a("Geographic area:", "  1. Africa  2. America\n 11. Etc  12. Legacy\n"), ["11"])
        self.assertEqual(a("Press Enter when done (or type later):", "Your turn: open a second terminal window"), ["@second-terminal", "@enter"])
        self.assertEqual(a("Press Enter when done (or type later):", "in Telegram, send your bot any message."), ["@message-the-bot", "@enter"])
        self.assertIsNone(a("Press Enter when done (or type later):", "something new"))
        self.assertIsNone(a("Favourite colour:"))
        self.assertEqual(a("What now? [retry]:"), ["@stop"])

    def test_raw_answers_chromium(self):
        rules = flow.parse_rules(open(os.path.join(R, "answers.txt")).read())
        self.assertEqual(flow.answer_for(CHROMIUM, "", rules), ["n"])
        self.assertEqual(flow.answer_for(CLAUDE, "", rules), ["y"])

    def test_raw_says_no_to_usage_sharing(self):
        rules = flow.parse_rules(open(os.path.join(R, "answers.txt")).read())
        self.assertEqual(flow.answer_for("Share usage with the ADE team? [y/N]", "", rules), ["n"])

    def test_raw_converse_uses_answer(self):
        # the 2026-12-08 run's three yes/no questions, each on one key (tests/fakes/ask.py, as ade 0.2.22 at a colour
        # terminal, "no" or "yes" and the next question in one write): the Claude Code question gets its own y
        run = raw_run(); d = tempfile.mkdtemp(); t = None
        try:
            ask, got = os.path.join(d, "ask.json"), os.path.join(d, "got.json")
            with open(ask, "w") as f: json.dump([["key", CHROMIUM], ["key", EXTRAS], ["key", CLAUDE]], f)
            env = {"PATH": os.environ["PATH"], "HOME": d, "TERM": "xterm-256color", "LANG": "C.UTF-8", "FAKE_ASK": ask, "FAKE_GOT": got}
            t = run.g.Term([sys.executable, os.path.join(ROOT, "tests", "fakes", "ask.py")], d, env)
            r = run.Raw.__new__(run.Raw); r.rules = flow.parse_rules(open(os.path.join(R, "answers.txt")).read()); r.prompts = []
            self.assertEqual(r.converse(t, "guide", 60), 0)
            with open(got) as f: self.assertEqual(json.load(f)[1:], ["n", "y", ""])   # nothing left over for the next question
            self.assertEqual([p["question"] for p in r.prompts], [CHROMIUM, EXTRAS, CLAUDE])
        finally:
            if t: t.close()
            shutil.rmtree(d)

    def test_raw_wizard_answer(self):
        # story D11: ade 0.2.24's set-up wizard (A60) ends each screen with this line and waits for Enter. The raw drill's
        # answers give it Enter wherever it comes: at install (install.sh goes on into the wizard) and in the guide, once
        # per screen, however many screens (the same line on each is not a question asked again and again)
        rules = flow.parse_rules(open(os.path.join(R, "answers.txt")).read())
        for what in ("start", "next"):
            self.assertEqual(flow.answer_for("Enter: %s   Ctrl-C: stop (ade setup comes back here)" % what, "", rules), ["@enter"])
        run = raw_run()
        for screen in ("install", "guide"):
            d = tempfile.mkdtemp(); t = None
            try:
                ask, got = os.path.join(d, "ask.json"), os.path.join(d, "got.json")
                with open(ask, "w") as f: json.dump([["wizard", "start"], ["key", "Install node now? [y/N]"]] + [["wizard", "next"]] * 4, f)
                env = {"PATH": os.environ["PATH"], "HOME": d, "TERM": "xterm-256color", "LANG": "C.UTF-8", "FAKE_ASK": ask, "FAKE_GOT": got}
                t = run.g.Term([sys.executable, os.path.join(ROOT, "tests", "fakes", "ask.py")], d, env)
                r = run.Raw.__new__(run.Raw); r.rules = rules; r.prompts = []
                self.assertEqual(r.converse(t, screen, 60), 0)
                with open(got) as f: self.assertEqual(json.load(f), ["\n", "y", "\n", "\n", "\n", "\n", ""], screen)
                self.assertEqual([p["answer"] for p in r.prompts], ["Enter", "y", "Enter", "Enter", "Enter", "Enter"], screen)
            finally:
                if t: t.close()
                shutil.rmtree(d)

    def test_prompts_after_the_bot_token_are_findings(self):
        p = [{"question": "Install git now?"}, {"question": "Bot token (hidden; Enter skips):"},
             {"question": "Press Enter when done (or type later):"}, {"question": "/telegram:access pair <code> (typed in the second terminal)"}]
        flow.mark_phases(p)
        self.assertEqual([x["after_telegram"] for x in p], [False, False, True, True])


class Team(unittest.TestCase):
    def good(self):
        home = "/home/you"; cwd = home + "/Project/website"
        src = {"architect": "ade-method", "frontend": "ade-agent-registry", "backend": "ade-agent-registry", "reviewer": "ade-method"}
        hub = {"architect": "architect", "frontend": "builder", "backend": "builder", "reviewer": "reviewer"}
        times = {"architect": (101.0, 103.0), "frontend": (104.0, 106.0), "backend": (104.5, 105.5), "reviewer": (107.0, 109.0)}
        assigns = {r: {"t": times[r][0] - 0.5, "hub_role": hub[r], "persona": ".ade/agents/%s.md" % r, "source": src[r]} for r in flow.ROLES}
        dones = {r: {"t_up": times[r][0], "t_done": times[r][1], "cwd": cwd, "persona": "# " + r.title(), "result": "ok",
                     "text": "%s: done" % r} for r in flow.ROLES}
        dones["reviewer"]["result"] = "green"
        reports = [(times[r][1] + 0.2, '[website-%s] note: "%s: done"' % (r, r)) for r in flow.ROLES]
        return assigns, dones, reports, (110.0, "Done: build a website; the reviewer's run is green")

    def test_team_summary_checks_roles_order_reports_and_done(self):
        assigns, dones, reports, done = self.good()
        s = flow.team_summary(assigns, dones, reports, 100.0, done)
        self.assertTrue(s["ok"], s["problems"]); self.assertEqual(s["all_up"], 7.0); self.assertEqual(s["done_after"], 10.0)
        self.assertTrue(s["parallel"])
        self.assertIn("the hub has no frontend role (bin/roles): assigned as builder with .ade/agents/frontend.md", s["findings"])
        self.assertEqual([r[0] for r in s["rows"]], flow.ROLES)

    def test_team_summary_names_each_problem(self):
        assigns, dones, reports, done = self.good()
        dones["frontend"]["t_up"] = 102.0                  # before the architect's handoff
        dones["backend"]["persona"] = ""                   # the role file was not there
        dones["reviewer"]["result"] = "red"                 # and Done anyway
        del dones["architect"]["t_done"]; reports = reports[1:]
        s = flow.team_summary(assigns, dones, reports, 100.0, done)
        self.assertFalse(s["ok"]); text = " | ".join(s["problems"])
        for want in ("architect never finished", "frontend started before the architect's handoff", "backend: no role file .ade/agents/backend.md (ade-agent-registry)",
                     "architect: no report reached the chat", "the reviewer's run is red", "Done was sent without the reviewer's green run"):
            self.assertIn(want, text)
        self.assertEqual(flow.peak([(1, 1000, 10), (2, 5000, 31), (3, 3000, 40)]), (5000, 40))


class Report(unittest.TestCase):
    def test_sudo_log_is_read_per_step(self):
        log = ("Nov 24 10:00:05 2026 : you : TTY=pts/1 ; PWD=/home/you ; USER=root ; COMMAND=/usr/bin/apt-get install -y curl\n"
               "Nov 24 10:01:00 2026 : you : TTY=unknown ; PWD=/home/you ; USER=root ; COMMAND=/usr/bin/cat /var/log/sudo-drill.log\n"
               "Nov 24 10:00:40 2026 : you : TTY=pts/2 ; PWD=/home/you ; USER=root ; COMMAND=/usr/bin/apt-get install -y git tmux\n")
        e = flow.parse_sudo(log)
        self.assertEqual([c for _, c in e], ["/usr/bin/apt-get install -y curl", "/usr/bin/apt-get install -y git tmux"])
        t0 = e[0][0]
        rows = flow.sudo_per_step(e, [("install", t0 - 5, t0 + 10), ("guide", t0 + 10, t0 + 60)])
        self.assertEqual(rows, [("install", "/usr/bin/apt-get install -y curl"), ("guide", "/usr/bin/apt-get install -y git tmux")])

    def test_report_lists_every_finding(self):
        steps = [("ok", "install", "ade 0.2.8", 3.0), ("FAIL", "team: build a website", "reviewer never started", 60.0)]
        screens = [("01-install", "bash: line 1: curl: command not found\n", 1.0)]
        prompts = [{"screen": "guide", "question": "Install git now? [y/N]", "answer": "y", "after_telegram": False},
                   {"screen": "guide", "question": "Press Enter when done", "answer": "@enter", "after_telegram": True}]
        missing = [("curl", "command not found", "bash: line 1: curl: command not found", "install", "fixed: sudo apt-get install -y curl (no advice on the screen)")]
        fixes = [("install", "no advice on the screen: curl: command not found", "sudo apt-get install -y curl", "unadvised")]
        spawn = {"ok": False, "all_up": None, "done_after": None, "parallel": False, "problems": ["reviewer never started"],
                 "findings": ["the hub has no frontend role (bin/roles): assigned as builder with .ade/agents/frontend.md"],
                 "rows": [("architect", "ade-method", "architect", "# Architect", 1.0, 3.0, "/home/you/Project/website", "ok", "[website-architect] note: up")]}
        r = flow.report("server", "ade 0.2.8", steps, screens, prompts, missing, fixes, [("install", "/usr/bin/apt-get install -y curl")],
                        spawn, (204800, 77), "Telegram: stand-in both ways")
        for want in ("# User-flow report: raw Ubuntu server", "| curl | command not found | install |", "fixed: sudo apt-get install -y curl",
                     "| guide | Press Enter when done | @enter | yes: terminal-only after Telegram |", "| install | `/usr/bin/apt-get install -y curl` |",
                     "| install | 3.0 |", "reviewer never started", "| architect | ade-method | architect | # Architect | 1.0 | 3.0 |", "the hub has no frontend role", "200 MB", "| 77 |", "Telegram: stand-in both ways", "01-install", "| Terminal-only prompts after Telegram | 1 |"):
            self.assertIn(want, r)
        r = flow.report("server", "ade 0.2.8", steps, screens, prompts, missing * 2, fixes, [], spawn, (0, 0), "")
        self.assertEqual(r.count("| curl | command not found | install |"), 1)   # a tool seen twice on one screen: one row


class Relay(unittest.TestCase):
    def test_relay_sends_to_the_real_chat_and_never_polls(self):
        d = tempfile.mkdtemp(); up, me = os.path.join(d, "up"), os.path.join(d, "me")
        real, standin = "999:real-token-for-the-test", "123:stand-in"
        procs = []
        try:
            def start(state, token, owner, env):
                p = subprocess.Popen([sys.executable, os.path.join(G, "fakes", "botapi.py"), state, token, owner], env=env,
                                     stdout=subprocess.DEVNULL, stderr=open(os.path.join(d, os.path.basename(state) + ".err"), "w"))
                procs.append(p); end = time.time() + 10
                while not os.path.exists(os.path.join(state, "port")) and time.time() < end: time.sleep(0.05)
                return "http://127.0.0.1:" + open(os.path.join(state, "port")).read().strip()
            upstream = start(up, real, "777", dict(os.environ))   # plays the real Bot API
            env = dict(os.environ, DRILL_TG_RELAY_TOKEN=real, DRILL_TG_RELAY_CHAT="777", DRILL_TG_RELAY_API=upstream,
                       DRILL_TG_RELAY_MATCH=r"\] note: \"?(architect|frontend): ", DRILL_TG_RELAY_MAX="2")
            api = start(me, standin, "42", env)
            def call(path, body):
                req = urllib.request.Request(api + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(req, timeout=10))
            call("/phone/say", {"text": "start 5 focus agents"})
            self.assertEqual(call("/bot%s/getUpdates" % standin, {"timeout": 0})["result"][0]["message"]["text"], "start 5 focus agents")
            # only what matches goes to the real chat, and at most the cap (a handful of messages a run)
            for text in ("Pairing required", '[w-a] note: "architect: up"', "[w-f] idle: waiting", '[w-f] note: "frontend: up"', '[w-a] note: "architect: again"'):
                self.assertTrue(call("/bot%s/sendMessage" % standin, {"chat_id": "42", "text": text})["ok"])
            got = [json.loads(l) for l in open(os.path.join(up, "sent.jsonl"))]
            self.assertEqual([(g["method"], g["chat_id"], g["text"]) for g in got], [("sendMessage", "777", '[w-a] note: "architect: up"'), ("sendMessage", "777", '[w-f] note: "frontend: up"')])
            self.assertEqual([l.split()[0] for l in open(os.path.join(up, "methods.log"))], ["sendMessage"] * 2)   # never getUpdates
            mine = open(os.path.join(me, "sent.jsonl")).read()
            self.assertEqual(mine.count('"relayed": "ok"'), 2)
            self.assertIn('"relayed": "not relayed: over the cap"', mine)
            self.assertIn('"relayed": "not relayed: not a message the run sends for real"', mine)
            for f in os.listdir(me):
                p = os.path.join(me, f)
                if os.path.isfile(p): self.assertNotIn(real, open(p, errors="replace").read(), f)
            self.assertNotIn(real, open(os.path.join(d, "me.err")).read())
        finally:
            for p in procs: p.terminate(); p.wait()
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
