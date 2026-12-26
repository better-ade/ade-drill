"""Tests of the update drill (story D12): the choice of releases, each check the drill makes after `ade update`, the
person's terminal it runs ade in, the step report, and the matrix and CI entries. Offline: no ade, no Better Terminal
and no network. The drill itself (drills/update.sh) runs in CI on Ubuntu and macOS, on every pull request and nightly."""
import argparse, io, json, os, plistlib, re, shutil, subprocess, sys, tempfile, time, unittest, urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "drills", "update"))
import drill  # noqa: E402
import drive  # noqa: E402


def read(path):
    with open(path) as f: return f.read()


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as f: f.write(data)


def rel(tag, draft=False, prerelease=False):
    """one entry of GitHub's release list, as GET /repos/<owner>/<repo>/releases gives it"""
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease, "name": tag}


# ade-cli's list, newest first by date, as GitHub gives it
ADE_CLI = [rel("v0.2.24"), rel("v0.2.23"), rel("v0.2.22"), rel("v0.2.9"), rel("v0.1.0")]


class PicksReleases(unittest.TestCase):
    """update_picks_releases: the newest release and the one before it, from the release list; FAIL when they are the
    same version (the list was misread)"""

    def test_the_newest_and_the_one_before_it(self):
        self.assertEqual(drill.pick_releases(ADE_CLI), ("0.2.24", "0.2.23"))

    def test_versions_are_compared_as_numbers_not_by_date_or_text(self):
        """0.2.10 is newer than 0.2.9; a patch to an older line published last is still not the newest"""
        self.assertEqual(drill.pick_releases([rel("v0.2.9"), rel("v0.2.10"), rel("v0.1.12")]), ("0.2.10", "0.2.9"))

    def test_drafts_prereleases_and_tags_that_are_not_versions_are_not_releases(self):
        got = drill.pick_releases([rel("v0.3.0", draft=True), rel("v0.2.25", prerelease=True), rel("nightly"),
                                   rel("v0.2.24-rc1"), rel("v0.2.24"), rel("v0.2.23")])
        self.assertEqual(got, ("0.2.24", "0.2.23"))

    def test_the_same_version_twice_is_a_fail(self):
        with self.assertRaisesRegex(drill.Refused, "same version"):
            drill.pick_releases([rel("v0.43.0"), rel("v0.43.0"), rel("v0.42.0")])

    def test_one_release_or_none_is_a_fail(self):
        for releases in ([rel("v0.43.0")], [], [rel("v1.0.0", draft=True), rel("v0.9.0")]):
            with self.assertRaises(drill.Refused): drill.pick_releases(releases)

    def test_a_list_that_is_not_a_release_list_is_a_fail(self):
        for releases in ({"message": "API rate limit exceeded"}, None, "v0.2.24", [None, 3]):
            with self.assertRaises(drill.Refused): drill.pick_releases(releases)

    def test_the_list_is_read_once_per_repository(self):
        calls = []

        def get(repo):
            calls.append(repo)
            return ADE_CLI if repo == "ade-cli" else [rel("v0.43.0"), rel("v0.42.0")]

        lists = drive.read_releases(get)
        self.assertEqual(sorted(calls), ["ade-cli", "ade-terminal"])
        self.assertEqual(drill.pick_releases(lists["ade-terminal"]), ("0.43.0", "0.42.0"))


class AdeToNewest(unittest.TestCase):
    """update_ade_to_newest: `ade version` is the newest release and the kept .ade.prev is the previous one"""

    PREV = '#!/bin/bash\n# ade\nADE_VERSION="0.2.23"\n'

    def test_the_newest_with_the_previous_kept_passes(self):
        self.assertIsNone(drill.check_ade("ade 0.2.24\n", self.PREV, "0.2.24", "0.2.23"))

    def test_ade_still_on_the_previous_release_fails(self):
        why = drill.check_ade("ade 0.2.23\n", None, "0.2.24", "0.2.23")
        self.assertIn("ade 0.2.23", why); self.assertIn("0.2.24", why)

    def test_no_kept_previous_version_fails(self):
        self.assertIn(".ade.prev", drill.check_ade("ade 0.2.24", None, "0.2.24", "0.2.23"))

    def test_a_kept_version_that_is_not_the_previous_one_fails(self):
        why = drill.check_ade("ade 0.2.24", self.PREV.replace("0.2.23", "0.2.22"), "0.2.24", "0.2.23")
        self.assertIn("0.2.22", why)
        self.assertIn("unstamped", drill.check_ade("ade 0.2.24", '#!/bin/bash\nADE_VERSION=""\n', "0.2.24", "0.2.23"))

    def test_the_stamp_is_the_first_version_line(self):
        self.assertEqual(drill.stamp('#!/bin/bash\nADE_VERSION="1.2.3"   # stamped\nADE_VERSION="9.9.9"\n'), "1.2.3")
        self.assertIsNone(drill.stamp("echo hi\n"))


class Rollback(unittest.TestCase):
    """update_rollback: --rollback puts the previous version back (the newest is kept), and ade update gives the newest
    again; the same check as after the update, with the versions the other way round"""

    def test_the_previous_back_with_the_newest_kept_passes(self):
        self.assertIsNone(drill.check_ade("ade 0.2.23", 'ADE_VERSION="0.2.24"\n', "0.2.23", "0.2.24"))

    def test_a_rollback_that_changed_nothing_fails(self):
        self.assertIn("ade 0.2.24", drill.check_ade("ade 0.2.24", 'ADE_VERSION="0.2.23"\n', "0.2.23", "0.2.24"))


class Terminal(unittest.TestCase):
    """update_terminal: Better Terminal goes from the previous release to the newest; on macOS the previous app is kept
    as Better Terminal.old.app"""

    def setUp(self):
        self.t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.t)

    def app(self, name, version):
        p = os.path.join(self.t, name)
        write(os.path.join(p, "Contents", "Info.plist"), plistlib.dumps({"CFBundleShortVersionString": version}))
        return p

    def test_the_app_version_is_its_short_version_string(self):
        self.assertEqual(drill.app_version(self.app("Better Terminal.app", "0.43.0")), "0.43.0")
        self.assertIsNone(drill.app_version(os.path.join(self.t, "none.app")))
        write(os.path.join(self.t, "bad.app", "Contents", "Info.plist"), "not a plist")
        self.assertIsNone(drill.app_version(os.path.join(self.t, "bad.app")))

    def test_the_deb_version_is_what_dpkg_says_is_installed(self):
        self.assertEqual(drill.deb_version("install ok installed 0.43.0"), "0.43.0")
        self.assertEqual(drill.deb_version("install ok installed 0.43.0-1"), "0.43.0")
        self.assertIsNone(drill.deb_version("deinstall ok config-files 0.42.0"))
        self.assertIsNone(drill.deb_version(""))

    def test_the_newest_with_the_previous_kept_passes_on_macos(self):
        self.assertIsNone(drill.check_terminal("0.43.0", "0.42.0", "0.43.0", "0.42.0", keep_old=True))

    def test_no_kept_app_fails_on_macos_but_linux_keeps_none(self):
        self.assertIn("Better Terminal.old.app", drill.check_terminal("0.43.0", None, "0.43.0", "0.42.0", keep_old=True))
        self.assertIsNone(drill.check_terminal("0.43.0", None, "0.43.0", "0.42.0", keep_old=False))

    def test_still_the_previous_release_fails(self):
        why = drill.check_terminal("0.42.0", None, "0.43.0", "0.42.0", keep_old=False)
        self.assertIn("0.42.0", why); self.assertIn("0.43.0", why)
        self.assertIn("not found", drill.check_terminal(None, None, "0.43.0", "0.42.0", keep_old=False))

    def test_the_previous_release_installs_with_its_own_installer(self):
        """Ubuntu: --deb, so dpkg knows the version; macOS: into ADE_PREFIX, the drill's own Applications folder"""
        self.assertEqual(drill.terminal_install("linux", "0.42.0", "/w/Applications"), (["--version", "v0.42.0", "--deb"], {}))
        self.assertEqual(drill.terminal_install("macos", "0.42.0", "/w/Applications"),
                         (["--version", "v0.42.0"], {"ADE_PREFIX": "/w/Applications"}))
        with self.assertRaises(drill.Refused): drill.terminal_install("windows", "0.42.0", "/w/Applications")


DOCTOR = """ade tools:
  git      installed
  tmux     missing (the tab view)
  node     out of date (v20.1.0 in ~/.local/node; ade setup --tools puts in v22.12.0)
  ade setup --tools installs what is missing
OK       claude                 2.1.0 (Claude Code)
MISSING  gitleaks               not installed
OK       ade                    ade 0.2.23
WARN     docker                 not installed (recommended, for isolated local tests): brew install docker
OK       secrets                the macOS Keychain (service drill)
OK       method                 ade-method v1.4.0
MISSING  github login           gh auth login
"""


class KeepsHubAndProject(unittest.TestCase):
    """update_keeps_hub_and_project: ade doctor still passes, the hub is still the default, the project's .ade/ files are
    unchanged"""

    def test_doctor_rows_are_the_hub_report_and_the_tools(self):
        rows = drill.doctor_rows(DOCTOR)
        self.assertEqual(rows["secrets"], "OK"); self.assertEqual(rows["github login"], "MISSING")
        self.assertEqual(rows["tool git"], "OK"); self.assertEqual(rows["tool tmux"], "MISSING")
        self.assertEqual(rows["tool node"], "WARN")
        self.assertNotIn("tool ade", rows)

    def test_doctor_passes_when_it_ran_the_hub_report_and_nothing_failed(self):
        """a fresh runner has missing tools and no GitHub login: those are the machine, not the update"""
        self.assertIsNone(drill.doctor_problem(0, DOCTOR))

    def test_doctor_fails_on_an_exit_code_no_hub_report_or_a_fail_row(self):
        self.assertIn("exited 1", drill.doctor_problem(1, DOCTOR))
        self.assertIn("bin/doctor", drill.doctor_problem(0, "ade tools:\n  git      installed\n"))
        self.assertIn("tools", drill.doctor_problem(0, DOCTOR.split("\n", 5)[5]))
        self.assertIn("broken", drill.doctor_problem(0, DOCTOR + "FAIL     hub                    broken\n"))

    def test_the_same_report_after_the_update_is_no_regression(self):
        after = DOCTOR.replace("ade 0.2.23", "ade 0.2.24")
        self.assertEqual(drill.doctor_regressions(DOCTOR, after), [])

    def test_a_row_worse_after_the_update_is_a_regression(self):
        after = DOCTOR.replace("OK       method                 ade-method v1.4.0", "MISSING  method                 not synced")
        self.assertEqual(drill.doctor_regressions(DOCTOR, after), ["method: OK before, MISSING after"])

    def test_a_hub_row_gone_or_new_and_not_ok_is_a_regression(self):
        gone = DOCTOR.replace("OK       secrets                the macOS Keychain (service drill)\n", "")
        self.assertEqual(drill.doctor_regressions(DOCTOR, gone), ["secrets: OK before, gone after"])
        new = DOCTOR + "WARN     linked hubs            links are not refreshed\n"
        self.assertEqual(drill.doctor_regressions(DOCTOR, new), ["linked hubs: new after, WARN"])

    def test_a_tool_the_newer_ade_lists_first_is_not_a_regression(self):
        """the newest ade may list a tool the previous one did not; only the tools both list are compared"""
        after = DOCTOR.replace("  git      installed\n", "  git      installed\n  mermaid  missing (extra)\n")
        self.assertEqual(drill.doctor_regressions(DOCTOR, after), [])
        worse = DOCTOR.replace("  git      installed", "  git      missing (needed)")
        self.assertEqual(drill.doctor_regressions(DOCTOR, worse), ["tool git: OK before, MISSING after"])

    def test_the_default_hub_is_the_starred_line_of_ade_hub_list(self):
        self.assertEqual(drill.default_hub("  /h/old\n* /h/drill\n"), "/h/drill")
        self.assertIsNone(drill.default_hub("* /h/drill (missing)\n"))
        self.assertIsNone(drill.default_hub("  /h/drill\n"))

    def test_the_project_files_compare_by_content(self):
        t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, t)
        write(os.path.join(t, "rules.md"), "rules"); write(os.path.join(t, "agents", "developer.md"), "dev")
        before = drill.tree(t)
        self.assertEqual(sorted(before), ["agents/developer.md", "rules.md"])
        self.assertEqual(drill.tree_changes(before, drill.tree(t)), [])
        write(os.path.join(t, "rules.md"), "other"); write(os.path.join(t, "new.md"), "x")
        os.remove(os.path.join(t, "agents", "developer.md"))
        self.assertEqual(drill.tree_changes(before, drill.tree(t)),
                         ["agents/developer.md removed", "new.md added", "rules.md changed"])


# what ade's set-up wizard (A60) and guide put on the screen: the wizard's bar, its steps, the guide's offer
WIZARD_BAR = "\x1b[H\x1b[J\x1b[7m ADE set-up                                                     Welcome \x1b[0m\n"
UPDATE_OUT = ("ade update\n[1/3] ade 0.2.23 -> 0.2.24 (renamed into place)\n[2/3] hub: no upstream branch; nothing to pull\n"
              "[3/3] Better Terminal 0.42.0 -> 0.43.0 installed\nSummary\n")


class NoWizard(unittest.TestCase):
    """update_no_wizard: ade update never opens the set-up wizard; it runs at a person's terminal, where the wizard could"""

    def test_the_wizard_and_the_guide_are_seen(self):
        self.assertEqual(drill.wizard_seen(UPDATE_OUT + WIZARD_BAR), "ADE set-up")
        self.assertEqual(drill.wizard_seen("\x1b[1mStep 1 of 6\x1b[0m: GitHub"), "Step 1 of 6")
        self.assertEqual(drill.wizard_seen("Set up now? [Y/n] "), "Set up now?")

    def test_an_update_is_not_the_wizard(self):
        self.assertIsNone(drill.wizard_seen(UPDATE_OUT))

    def test_the_terminal_is_a_persons_not_an_agents(self):
        base = {"PATH": "/usr/bin", "HOME": "/Users/me", "LANG": "en_US.UTF-8", "TMPDIR": "/tmp/x", "USER": "me",
                "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_PID": "1",
                "CLAUDE_CODE_CHILD_SESSION": "1", "CLAUDE_CODE_EXECPATH": "/x", "CLAUDE_CODE_SOMETHING_NEW": "1",
                "CLAUDE_CONFIG_DIR": "/Users/me/.claude", "CI": "true", "NO_COLOR": "1", "ADE_WIZARD": "off",
                "ADE_STYLE": "plain", "GITHUB_TOKEN": "t", "GH_TOKEN": "t", "ANTHROPIC_API_KEY": "k", "TERM": "dumb"}
        env = drill.person_env(base, "/w/home", "/w/prefix/bin:/usr/bin")
        for k in drill.AGENT_VARS + ["CLAUDE_CODE_SOMETHING_NEW", "CLAUDE_CONFIG_DIR", "CI", "NO_COLOR", "ADE_WIZARD",
                                     "ADE_STYLE", "GITHUB_TOKEN", "GH_TOKEN", "ANTHROPIC_API_KEY"]:
            self.assertNotIn(k, env)
        self.assertEqual((env["HOME"], env["PATH"], env["TERM"]), ("/w/home", "/w/prefix/bin:/usr/bin", "xterm-256color"))
        self.assertEqual((env["LANG"], env["TMPDIR"], env["USER"]), ("en_US.UTF-8", "/tmp/x", "me"))
        # no background update check or auto-update between the steps: the drill decides when ade updates
        self.assertEqual((env["ADE_NO_UPDATE_CHECK"], env["ADE_NO_AUTO_UPDATE"]), ("1", "1"))
        # ade 0.2.25 (A57): a plain `ade update` asks to share usage and waits; off the supported way, nothing asked
        self.assertEqual(env["DO_NOT_TRACK"], "1")
        self.assertEqual(drill.person_env(base, "/h", "/p", {"ADE_PREFIX": "/w/A"})["ADE_PREFIX"], "/w/A")

    def test_the_agent_variables_are_the_ones_ade_reads(self):
        """agent_context in ade (line 3000 at 0.2.24)"""
        self.assertEqual(sorted(drill.AGENT_VARS), sorted(["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
                                                           "CLAUDE_PID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_EXECPATH"]))

    def test_the_pty_is_a_terminal_ade_can_open_with_room_for_the_wizard(self):
        env = drill.person_env(dict(os.environ, CLAUDECODE="1"), os.environ.get("HOME", "/"), os.environ["PATH"])
        rc, out = drill.run_pty(["bash", "-c", '[ -t 0 ] && [ -t 1 ] && : < /dev/tty && echo at-a-terminal; stty size; '
                                 'env | grep -c "^CLAUDE" ; echo "term=$TERM"'], env, ROOT, 20)
        self.assertEqual(rc, 0, out)
        self.assertIn("at-a-terminal", out); self.assertIn("24 80", out)
        self.assertRegex(out, r"(?m)^0\r?$"); self.assertIn("term=xterm-256color", out)

    def test_the_pty_gives_the_exit_code(self):
        self.assertEqual(drill.run_pty(["bash", "-c", "echo bye; exit 3"], dict(os.environ), ROOT, 20), (3, "bye\r\n"))

    def test_a_command_still_running_at_the_timeout_is_stopped_and_has_no_exit_code(self):
        start = time.monotonic()
        rc, out = drill.run_pty(["bash", "-c", "echo waiting; sleep 30"], dict(os.environ), ROOT, 1)
        self.assertIsNone(rc); self.assertIn("waiting", out); self.assertLess(time.monotonic() - start, 10)

    def test_the_command_is_done_when_it_exits_even_if_something_it_left_holds_the_terminal(self):
        start = time.monotonic()
        rc, out = drill.run_pty(["bash", "-c", "(trap '' HUP; sleep 8) & echo started"], dict(os.environ), ROOT, 30)
        self.assertEqual(rc, 0); self.assertIn("started", out); self.assertLess(time.monotonic() - start, 6)

    def test_claude_is_hidden_so_ade_update_never_updates_this_machines_claude(self):
        """on CI there is none; on a person's own machine the drill must not run the real claude update"""
        t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, t)
        a, b = os.path.join(t, "a"), os.path.join(t, "b")
        for d, names in ((a, ["claude", "git"]), (b, ["ls"])):
            for n in names: write(os.path.join(d, n), "#!/bin/sh\n"); os.chmod(os.path.join(d, n), 0o755)
        path, hidden = drill.shadow_path(f"{a}:{b}", ["claude"], os.path.join(t, "shadow"))
        first, second = path.split(":")
        self.assertEqual(second, b); self.assertNotEqual(first, a)
        self.assertEqual(sorted(os.listdir(first)), ["git"])
        self.assertEqual(os.path.realpath(os.path.join(first, "git")), os.path.realpath(os.path.join(a, "git")))
        self.assertEqual(hidden, [os.path.join(a, "claude")])
        self.assertEqual(drill.shadow_path(b, ["claude"], os.path.join(t, "s2")), (b, []))


FAKE_TOKEN = "fake-test-token"   # never a real one


class TokenStaysInCI(unittest.TestCase):
    """the review's token findings (D12's fix round): the drill signs its release-list reads with GITHUB_TOKEN and hands
    it to Better Terminal's installer and ade update (as ADE_INSTALL_GITHUB_TOKEN) in GitHub Actions only, never a token
    from a person's shell; a redirect does not get the signature; dpkg-query gets no token"""

    def setUp(self):
        self.t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.t)

    def new_drill(self):
        """a Drill of its own folder, built from os.environ as it is now"""
        work = tempfile.mkdtemp(dir=self.t)
        args = argparse.Namespace(org="https://github.com/better-ade", work=work, out=os.path.join(work, "out"),
                                  api="https://api.example.invalid", raw="https://raw.example.invalid")
        os.makedirs(args.out)
        return drive.Drill(args, lambda *a, **k: None, drill.Report(drill.FEATURES))

    def drill_in(self, environ):
        """(every child environment, every API request) of a Drill built in environ alone, in the steps the token
        reaches: the release list, both installers (previous) and ade update at a terminal; no network, no command run"""
        envs, requests = [], []

        class Popen:
            def __init__(self, argv, **kw): envs.append(kw["env"]); self.returncode = 0
            def communicate(self, timeout=None): return b"ade 0.2.23\n", None

        def run_pty(argv, env, cwd, timeout): envs.append(env); return 0, ""
        def urlopen(req, timeout=None): requests.append(req); return io.BytesIO(b"[]")

        with mock.patch.dict(os.environ, environ, clear=True), mock.patch.object(drive.subprocess, "Popen", Popen), \
                mock.patch.object(drive.drill, "run_pty", run_pty), mock.patch.object(drive.urllib.request, "urlopen", urlopen), \
                mock.patch.object(drive, "fetch", lambda url, dest: dest):
            d = self.new_drill()
            d.ade_prev, d.term_prev = "0.2.23", "0.42.0"
            d.terminal = lambda: ("0.42.0", None)
            d.get("ade-cli"); d.previous(); d.at_terminal("update", "update")
        self.assertEqual(len(envs), 4); self.assertEqual(len(requests), 1)
        return envs, requests[0]

    def test_a_local_run_hands_on_no_token(self):
        """a person's shell may export a broad personal token: without GITHUB_ACTIONS=true the drill neither signs its
        reads with it nor hands it to the downloaded installers or ade"""
        for ci in ({}, {"GITHUB_ACTIONS": "false"}):
            envs, req = self.drill_in(dict(ci, PATH="/usr/bin:/bin", HOME=self.t, GITHUB_TOKEN=FAKE_TOKEN))
            for env in envs:
                self.assertEqual([k for k in env if "TOKEN" in k], [], ci)
                self.assertFalse(any(FAKE_TOKEN in v for v in env.values()), ci)
            self.assertIsNone(req.get_header("Authorization"), ci)
            self.assertNotIn(FAKE_TOKEN, str(req.header_items()), ci)

    def test_in_github_actions_the_jobs_token_is_handed_on_as_before(self):
        envs, req = self.drill_in({"PATH": "/usr/bin:/bin", "HOME": self.t, "GITHUB_ACTIONS": "true", "GITHUB_TOKEN": FAKE_TOKEN})
        install_ade, version, install_terminal, update = envs
        self.assertEqual(install_terminal["ADE_INSTALL_GITHUB_TOKEN"], FAKE_TOKEN)
        self.assertEqual(update["ADE_INSTALL_GITHUB_TOKEN"], FAKE_TOKEN)
        for env in (install_ade, version): self.assertNotIn("ADE_INSTALL_GITHUB_TOKEN", env)
        for env in envs: self.assertNotIn("GITHUB_TOKEN", env)
        self.assertEqual(req.get_header("Authorization"), f"Bearer {FAKE_TOKEN}")

    def test_a_redirect_does_not_get_the_signature(self):
        """urllib copies a request's headers to the redirect, not its unredirected ones"""
        requests = []
        def urlopen(req, timeout=None): requests.append(req); return io.BytesIO(b"[]")
        with mock.patch.object(drive.urllib.request, "urlopen", urlopen):
            drive.api_get("https://api.example.invalid", "better-ade", FAKE_TOKEN)("ade-cli")
        req, = requests
        self.assertEqual(req.unredirected_hdrs.get("Authorization"), f"Bearer {FAKE_TOKEN}")
        self.assertNotIn("Authorization", req.headers)
        moved = urllib.request.HTTPRedirectHandler().redirect_request(req, None, 302, "Found", {}, "https://elsewhere.invalid/x")
        self.assertIsNone(moved.get_header("Authorization"))
        self.assertEqual(moved.get_header("User-agent"), "ade-drill")

    def test_dpkg_query_gets_no_token(self):
        calls = []
        def run(argv, **kw): calls.append((argv, kw)); return subprocess.CompletedProcess(argv, 0, "install ok installed 0.42.0", "")
        environ = {"PATH": "/usr/bin:/bin", "HOME": self.t, "LANG": "en_US.UTF-8", "GITHUB_ACTIONS": "true",
                   "GITHUB_TOKEN": FAKE_TOKEN, "GH_TOKEN": FAKE_TOKEN, "ADE_INSTALL_GITHUB_TOKEN": FAKE_TOKEN}
        with mock.patch.dict(os.environ, environ, clear=True), mock.patch.object(drive.subprocess, "run", run):
            d = self.new_drill(); d.os = "linux"
            self.assertEqual(d.terminal(), ("0.42.0", None))
        (argv, kw), = calls
        self.assertEqual(argv[0], "dpkg-query")
        self.assertIn("env", kw, "dpkg-query inherits the drill's whole environment")
        self.assertEqual([k for k in kw["env"] if "TOKEN" in k], [])
        self.assertFalse(any(FAKE_TOKEN in v for v in kw["env"].values()))
        self.assertEqual(kw["env"]["PATH"], "/usr/bin:/bin")


class StepReport(unittest.TestCase):
    """the drill's report: one line per feature, ok last only when every feature passed"""

    def test_the_drill_reports_its_steps_then_the_criteria_of_the_story(self):
        self.assertEqual(drill.FEATURES, ["releases", "previous", "state", "update", "update_ade_to_newest",
                                          "update_terminal", "update_keeps_hub_and_project", "update_no_wizard",
                                          "update_rollback"])

    def test_the_log_shows_each_screen_line_as_it_ended(self):
        # a spinner redraws its line with \r; the log keeps what the line ended as, not every frame
        screen = ("ade update\r\n\x1b[2K\r⠙ [1/2] ade 0.1s\r\x1b[2K⠹ [1/2] ade 0.2s\r\x1b[2K\x1b[32m✓\x1b[0m [1/2] ade 0.3s\r\n"
                  "ade 0.2.23 -> 0.2.24\r\n\r\n  Summary  \r\n")
        self.assertEqual(drill.screen_lines(screen), ["ade update", "✓ [1/2] ade 0.3s", "ade 0.2.23 -> 0.2.24", "Summary"])
        self.assertEqual(drill.screen_lines(""), [])

    def test_every_feature_ok_ends_in_ok(self):
        r = drill.Report(["a", "b"]); r.ok("a"); r.ok("b", "detail")
        self.assertEqual(r.finish(), ["ok a", "ok b: detail", "ok"])

    def test_a_failure_stands_and_a_feature_never_run_is_a_failure(self):
        r = drill.Report(["a", "b", "c"]); r.ok("a"); r.fail("a", "later\nfound"); r.ok("a"); r.fail("b", "first"); r.fail("b", "second")
        self.assertEqual(r.finish("the update did not run"), ["FAIL a: later found", "FAIL b: first", "FAIL c: not run, the update did not run"])

    def test_an_unknown_feature_is_a_bug_in_the_drill(self):
        with self.assertRaises(KeyError): drill.Report(["a"]).ok("b")


def job(text, name):
    m = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [\w-]+:\n|\Z)" % re.escape(name), text)
    return m.group(1) if m else ""


class InNightly(unittest.TestCase):
    """update_in_nightly: the matrix lists the drill on both runners, CI runs it on every pull request, and both upload
    its log even when it fails"""

    def test_the_matrix_lists_the_drill_for_ubuntu_and_macos(self):
        m = json.loads(read(os.path.join(ROOT, "drills", "matrix.json")))
        self.assertIn({"name": "update", "os": "ubuntu-latest"}, m["drills"])
        self.assertIn({"name": "update", "os": "macos-latest"}, m["drills"])
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "drills", "update.sh")))

    def test_ci_runs_it_on_every_pull_request_on_both_runners(self):
        t = job(read(os.path.join(ROOT, ".github", "workflows", "ci.yml")), "update")
        self.assertTrue(t, "ci.yml has no update job")
        self.assertNotRegex(t, r"(?m)^    if: ")
        self.assertRegex(t, r"(?m)^\s+os: \[ubuntu-latest, macos-latest\]$")
        self.assertRegex(t, r"(?m)^    runs-on: \$\{\{ matrix\.os \}\}$")
        self.assertRegex(t, r"(?m)^\s+fail-fast: false$")
        self.assertIn("run: bash drills/update.sh", t)
        self.assertIn("UPDATE_OUT: ${{ runner.temp }}/update", t)
        self.assertRegex(t, r"(?ms)if: always\(\)\n\s+uses: actions/upload-artifact@.*?name: update-\$\{\{ matrix\.os \}\}\n\s+path: \$\{\{ runner\.temp \}\}/update$")
        self.assertLessEqual(int(re.search(r"(?m)^    timeout-minutes: (\d+)$", t).group(1)), 30)

    def test_the_nightly_runs_it_from_the_matrix_and_uploads_its_log(self):
        d = job(read(os.path.join(ROOT, ".github", "workflows", "nightly.yml")), "drill")
        self.assertIn("UPDATE_OUT: ${{ runner.temp }}/update", d)
        self.assertRegex(d, r"(?ms)if: always\(\) && matrix\.name == 'update'\n\s+uses: actions/upload-artifact@.*?name: update-\$\{\{ matrix\.os \}\}\n\s+path: \$\{\{ runner\.temp \}\}/update$")

    def test_the_verification_command_checks_both(self):
        r = read(os.path.join(ROOT, "tests", "run.sh"))
        self.assertIn("python3 tests/test_update.py", r)
        self.assertIn("update_in_nightly", r)


if __name__ == "__main__":
    unittest.main()
