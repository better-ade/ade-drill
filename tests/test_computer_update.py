"""Tests of the computer-update drill (story D13): which releases it updates between, what it counts as a kept home, a
kept hub, the newest image and a clean end, and its step report. Offline: a stand-in ade-computer repository at
file://<tmp> whose launcher is tests/fakes/computer-update/ade-computer, and a fake docker
(tests/fakes/computer-update/docker) that keeps its containers, volumes and networks in a folder. The drill itself
(drills/computer-update.sh) runs against the real images in CI, on every pull request and nightly."""
import json, os, re, shutil, signal, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "drills", "computer-update"))
import update  # noqa: E402

SH = os.path.join(ROOT, "drills", "computer-update.sh")
DRIVE = os.path.join(ROOT, "drills", "computer-update", "drive.py")
FAKES = os.path.join(ROOT, "tests", "fakes", "computer-update")
OLD, NEW = "ghcr.io/better-ade/computer:0.1.9", "ghcr.io/better-ade/computer:0.1.10"
IDS = {"ghcr.io/better-ade/computer:0.1.8": "sha256:" + "8" * 64, OLD: "sha256:" + "9" * 64, NEW: "sha256:" + "a" * 64}
NAME = "d13-test"
CTR, VOL, NET = f"ade-computer-{NAME}", f"ade-computer-{NAME}-home", f"ade-computer-{NAME}-net"
LS_REMOTE = """\
1111111111111111111111111111111111111111\trefs/heads/main
2222222222222222222222222222222222222222\trefs/tags/v0.1.10
3333333333333333333333333333333333333333\trefs/tags/v0.1.10^{}
4444444444444444444444444444444444444444\trefs/tags/v0.1.8
5555555555555555555555555555555555555555\trefs/tags/v0.1.9
6666666666666666666666666666666666666666\trefs/tags/v0.1.9^{}
7777777777777777777777777777777777777777\trefs/tags/v0.2.0-rc1
8888888888888888888888888888888888888888\trefs/tags/latest
"""
# ade doctor in ADE Computer 0.1.9 (ade 0.2.24), shortened: ade's tool list, then the hub's checks
DOCTOR = """\
ade tools:
  git      installed
  yazi     missing (extra: ade files with ADE_FILES=yazi; not read-only)
  ade setup --tools installs what is missing
OK       claude                 2.1.332 (Claude Code)
OK       git                    git version 2.43.0
MISSING  ssh                    not installed
WARN     docker                 not installed (recommended, for isolated local tests): sudo apt-get install docker.io
OK       claude install         claude (/home/ade/.claude)
OK       hub memory link        /home/ade/.claude/projects/-home-ade-hubs-drill/memory
OK       recover orchestrator   no dead orchestrator
MISSING  github login           gh auth login
"""


def read(path):
    with open(path) as f: return f.read()


def write(path, data):
    with open(path, "w") as f: f.write(data)


def run(cmd, env=None, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, **(env or {})), cwd=cwd)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=drill", "-c", "user.email=drill@example.invalid", "-c", "init.defaultBranch=main",
                    "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True)


def org(t, tags, version=None):
    """a stand-in better-ade at file://<t>/org: ade-computer with the stand-in launcher, one annotated tag per release;
    version: the VERSION a tag ships, when it is not the tag's own"""
    r = os.path.join(t, "org", "ade-computer"); os.makedirs(os.path.join(r, "bin"))
    git(r, "init", "-q")
    shutil.copy(os.path.join(FAKES, "ade-computer"), os.path.join(r, "bin", "ade-computer"))
    for tag in tags:
        write(os.path.join(r, "VERSION"), (version or {}).get(tag, tag[1:]) + "\n")
        git(r, "add", "-A"); git(r, "commit", "-q", "--allow-empty", "-m", tag); git(r, "tag", "-a", tag, "-m", tag)
    return "file://" + os.path.join(t, "org")


def setup(t, scenario=None, tags=("v0.1.8", "v0.1.9", "v0.1.10"), version=None, state=None):
    """the stand-ins and the environment the drill runs in: the person's own HOME is <t>/person"""
    st = os.path.join(t, "state"); os.makedirs(st)
    write(os.path.join(st, "scenario.json"), json.dumps(dict({"images": IDS}, **(scenario or {}))))
    if state: write(os.path.join(st, "docker.json"), json.dumps(state))
    os.makedirs(os.path.join(t, "person"))
    return {"DRILL_ORG": org(t, tags, version), "PATH": FAKES + os.pathsep + os.environ["PATH"], "FAKE_DOCKER_STATE": st,
            "HOME": os.path.join(t, "person"), "COMPUTER_UPDATE_OUT": os.path.join(t, "out"), "COMPUTER_UPDATE_NAME": NAME,
            "COMPUTER_UPDATE_CLAUDE_WAIT": "1", "COMPUTER_UPDATE_SETTLE": "0", "TMPDIR": t}


def drill(t, **kw):
    """the drill, run as CI runs it: (its output, what the fake docker has left)"""
    r = run(["bash", SH], setup(t, **kw))
    return r, left(t)


def left(t):
    try: db = json.loads(read(os.path.join(t, "state", "docker.json")))
    except FileNotFoundError: return {"containers": [], "volumes": [], "networks": []}
    return {"containers": sorted(db["containers"]), "volumes": sorted(db["volumes"]), "networks": sorted(db["networks"])}


NOTHING = {"containers": [], "volumes": [], "networks": []}


def lines(r): return r.stdout.strip().splitlines()


class PicksReleases(unittest.TestCase):
    """computer_update_picks_releases: the newest release and the one before it, from the release tags; a FAIL when they
    are the same"""

    def test_the_newest_and_the_one_before_it(self):
        self.assertEqual(update.pick(LS_REMOTE), ("v0.1.9", "v0.1.10"))

    def test_only_release_tags_count_and_by_number_not_text(self):
        self.assertEqual(update.releases(LS_REMOTE), ["v0.1.8", "v0.1.9", "v0.1.10"])
        text = "a\trefs/tags/v0.9.9\nb\trefs/tags/v0.10.0\nc\trefs/tags/v1.0.0-beta\n"
        self.assertEqual(update.pick(text), ("v0.9.9", "v0.10.0"))

    def test_one_release_is_a_fail(self):
        with self.assertRaisesRegex(update.Refused, "same"):
            update.pick("a\trefs/tags/v0.1.9\na\trefs/tags/v0.1.9^{}\n")

    def test_two_tags_of_one_version_are_the_same_release(self):
        with self.assertRaisesRegex(update.Refused, "same"):
            update.pick("a\trefs/tags/v0.1.9\nb\trefs/tags/v0.1.09\n")

    def test_no_release_is_a_fail(self):
        with self.assertRaisesRegex(update.Refused, "no release"):
            update.pick("a\trefs/heads/main\n")

    def test_a_release_image_is_its_version_without_the_v(self):
        self.assertEqual(update.image("v0.1.10"), NEW)

    def test_the_drill_fails_when_newest_and_previous_are_the_same_and_starts_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, tags=("v0.1.9",))
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^FAIL picks_releases: .*same")
            self.assertNotEqual(lines(r)[-1], "ok")
            self.assertEqual(state, NOTHING)
            self.assertNotIn("run ", read(os.path.join(t, "state", "calls.log")) if os.path.exists(os.path.join(t, "state", "calls.log")) else "")

    def test_the_drill_names_the_releases_it_picked(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            self.assertRegex(r.stdout, r"(?m)^ok picks_releases: v0\.1\.9 then v0\.1\.10")


class UpdateFlow(unittest.TestCase):
    """the update the way a person does it (story D13, The change 2), with every feature passing"""

    def test_a_kept_computer_passes_every_feature(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual([l.split(":")[0] for l in lines(r)[-6:]],
                             ["ok picks_releases", "ok keeps_home", "ok keeps_hub", "ok new_image", "ok cleans_up", "ok"])
            self.assertTrue(os.path.isfile(os.path.join(t, "out", "computer-update.log")))

    def test_the_previous_launcher_ups_and_removes_keeping_the_home_then_the_newest_ups_the_same_name(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            steps = [l.split(" HOME=")[0] for l in read(os.path.join(t, "state", "launcher.log")).splitlines()]
            self.assertEqual(steps[0], f"0.1.9 up {NAME}")
            self.assertIn(f"0.1.9 rm {NAME} --keep-home --yes", steps)
            i = steps.index(f"0.1.9 rm {NAME} --keep-home --yes")
            self.assertTrue(all(s == f"0.1.9 shell {NAME}" for s in steps[1:i]), steps)
            self.assertEqual(steps[i + 1], f"0.1.10 up {NAME}")
            self.assertTrue(all(s == f"0.1.10 shell {NAME}" for s in steps[i + 2:]), steps)

    def test_the_launcher_runs_with_the_drills_own_home_never_the_persons(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            homes = {l.split(" HOME=")[1] for l in read(os.path.join(t, "state", "launcher.log")).splitlines()}
            self.assertEqual(len(homes), 1)
            self.assertNotEqual(homes.pop(), os.path.join(t, "person"))
            self.assertFalse(os.path.exists(os.path.join(t, "person", ".config", "ade", "computers")))

    def test_a_previous_launcher_that_starts_another_image_stops_the_drill(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, version={"v0.1.9": "0.1.8"})
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_home: not run, .*0\.1\.9")
            self.assertEqual(state, NOTHING)

    def test_the_drill_never_takes_a_name_outside_the_launchers_rule(self):
        with tempfile.TemporaryDirectory() as t:
            e = setup(t); e["COMPUTER_UPDATE_NAME"] = "Bad_Name"
            r = run(["bash", SH], e)
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_home: not run, .*Bad_Name")
            self.assertEqual(left(t), NOTHING)


class KeepsHome(unittest.TestCase):
    """computer_update_keeps_home: the marker file and the git setting made in the old computer are in the new one"""

    def test_a_home_the_new_image_empties_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"on_start": {NEW: "rm -rf ./* ./.[!.]*"}})
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_home: .*marker")
            self.assertNotEqual(lines(r)[-1], "ok")

    def test_a_git_setting_the_new_image_changes_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"on_start": {NEW: "git config --global user.name 'Someone Else'"}})
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_home: .*user\.name")
            self.assertRegex(r.stdout, r"(?m)^ok keeps_hub")

    def test_a_kept_home_names_what_it_found(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            self.assertRegex(r.stdout, r"(?m)^ok keeps_home: .*marker.*user\.name")


class KeepsHub(unittest.TestCase):
    """computer_update_keeps_hub: the hub made in the old computer is the default in the new one, and `ade doctor`
    passes there: it exits 0, its hub memory link is OK, and no check is worse than on the old computer"""

    def test_the_default_hub_is_the_starred_line(self):
        self.assertEqual(update.default_hub("  /home/ade/hubs/other\n* /home/ade/hubs/drill\n"), "/home/ade/hubs/drill")
        self.assertIsNone(update.default_hub("* /home/ade/hubs/drill (missing)\n"))
        self.assertIsNone(update.default_hub("  /home/ade/hubs/drill\n"))
        self.assertIsNone(update.default_hub(""))

    def test_doctor_reads_the_hubs_checks_and_ades_tools(self):
        d = update.doctor(DOCTOR)
        self.assertEqual(d["hub memory link"], "OK")
        self.assertEqual(d["ssh"], "MISSING")
        self.assertEqual(d["docker"], "WARN")
        self.assertEqual(d["recover orchestrator"], "OK")
        self.assertEqual(d["tool git"], "OK")
        self.assertEqual(d["tool yazi"], "MISSING")
        self.assertNotIn("tool ade", d)

    def test_a_check_named_twice_keeps_its_worse_status(self):
        self.assertEqual(update.doctor(DOCTOR + "MISSING  git                    not installed\n")["git"], "MISSING")
        self.assertEqual(update.doctor("MISSING  git                    x\nOK       git                    y\n")["git"], "MISSING")

    def test_a_regression_is_a_check_worse_than_before(self):
        old = update.doctor(DOCTOR)
        self.assertEqual(update.regressions(old, old), [])
        better = dict(old, ssh="OK")
        self.assertEqual(update.regressions(old, better), [])
        worse = dict(old, git="MISSING")
        self.assertEqual(len(update.regressions(old, worse)), 1)
        self.assertIn("git", update.regressions(old, worse)[0])
        gone = dict(old); del gone["recover orchestrator"]
        self.assertIn("recover orchestrator", update.regressions(old, gone)[0])
        new_check = dict(old, embeddings="MISSING")
        self.assertIn("embeddings", update.regressions(old, new_check)[0])
        self.assertEqual(update.regressions(old, dict(old, embeddings="OK")), [])

    def test_a_hub_no_longer_the_default_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"on_start": {NEW: "rm -f .config/ade/hub"}})
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_hub: .*default")
            self.assertRegex(r.stdout, r"(?m)^ok keeps_home")

    def test_a_hub_gone_from_the_home_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"on_start": {NEW: "rm -rf hubs"}})
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_hub: ")

    def test_a_doctor_check_worse_than_before_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"doctor": {NEW: {"extra": "MISSING  git                    not installed"}}})
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_hub: .*git: OK before, MISSING now")

    def test_a_doctor_that_exits_non_zero_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"doctor": {NEW: {"rc": 3}}})
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_hub: .*ade doctor exited 3")

    def test_a_kept_hub_names_it(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            self.assertRegex(r.stdout, r"(?m)^ok keeps_hub: .*hubs/drill.*default.*ade doctor")


class NewImage(unittest.TestCase):
    """computer_update_new_image: the new container runs the newest image (the id `docker image inspect` gives), Docker
    says healthy, and every process runs as uid 1000, Docker's own runc start aside (PC25)"""

    TOP = "PID UID COMMAND\n1 1000 tini\n12 0 runc:[2:INIT]\n40 1000 Xvfb\n"

    def test_runc_starting_as_root_is_docker_not_the_image(self):
        procs = update.processes(self.TOP)
        self.assertEqual(len(procs), 3)
        self.assertEqual(update.not_ade(procs), [])

    def test_any_other_root_process_is_named(self):
        bad = update.not_ade(update.processes(self.TOP + "77 0 sudo\n78 0 curl\n"))
        self.assertEqual(len(bad), 2)
        self.assertIn("sudo", bad[0]); self.assertIn("uid 0", bad[0]); self.assertIn("curl", bad[1])

    def test_the_header_is_not_a_process(self):
        self.assertEqual(update.processes("PID UID COMMAND\n"), [])

    def test_the_newest_image_healthy_and_all_ade_passes(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t)
            self.assertRegex(r.stdout, r"(?m)^ok new_image: .*0\.1\.10.*sha256:a{12}.*healthy.*uid 1000")

    def test_a_new_computer_on_another_image_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, version={"v0.1.10": "0.1.9"})
            self.assertRegex(r.stdout, r"(?m)^FAIL new_image: .*sha256:9{12}.*not .*0\.1\.10")

    def test_an_unhealthy_computer_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"health": {NEW: "unhealthy"}})
            self.assertRegex(r.stdout, r"(?m)^FAIL new_image: .*unhealthy")

    def test_a_root_process_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"top": {NEW: self.TOP + "77 0 sshd\n"}})
            self.assertRegex(r.stdout, r"(?m)^FAIL new_image: .*sshd \(pid 77, uid 0\)")

    def test_claude_code_that_never_arrives_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, _ = drill(t, scenario={"claude": {NEW: False}})
            self.assertRegex(r.stdout, r"(?m)^FAIL new_image: .*Claude Code")


class CleansUp(unittest.TestCase):
    """computer_update_cleans_up: the computer, its volume and its network are gone after the drill, also after a FAIL,
    and the drill never touches a computer it did not make"""

    def test_nothing_is_left_after_a_pass(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t)
            self.assertEqual(state, NOTHING)
            self.assertRegex(r.stdout, rf"(?m)^ok cleans_up: .*{CTR}.*{VOL}.*{NET}")

    def test_nothing_is_left_after_a_failed_check(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, scenario={"health": {NEW: "unhealthy"}, "on_start": {NEW: "rm -rf hubs"}})
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(state, NOTHING)
            self.assertRegex(r.stdout, r"(?m)^ok cleans_up")

    def test_nothing_is_left_when_the_new_computer_does_not_start(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, scenario={"fail": [f"run {NEW}"]})
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^FAIL keeps_home: not run, .*0\.1\.10")
            self.assertEqual(state, NOTHING)
            self.assertRegex(r.stdout, r"(?m)^ok cleans_up")

    def test_nothing_is_left_when_the_old_computer_does_not_start(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, scenario={"fail": [f"run {OLD}"]})
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(state, NOTHING)
            self.assertRegex(r.stdout, r"(?m)^ok cleans_up")

    def test_nothing_is_left_when_a_step_inside_fails(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, scenario={"fail": ["exec -i"]})
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(state, NOTHING)
            self.assertRegex(r.stdout, r"(?m)^ok cleans_up")

    def test_a_leftover_is_a_fail(self):
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, scenario={"fail": ["volume rm"]})
            self.assertEqual(state["volumes"], [VOL])
            self.assertRegex(r.stdout, rf"(?m)^FAIL cleans_up: .*{VOL}")
            self.assertNotEqual(lines(r)[-1], "ok")

    def test_a_computer_of_that_name_already_there_is_never_touched(self):
        mine = {"images": {}, "containers": {}, "volumes": [VOL], "networks": [NET]}
        with tempfile.TemporaryDirectory() as t:
            r, state = drill(t, state=mine)
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stdout, rf"(?m)^FAIL keeps_home: not run, .*{VOL}")
            self.assertEqual(state, {"containers": [], "volumes": [VOL], "networks": [NET]})
            calls = read(os.path.join(t, "state", "calls.log"))
            self.assertNotRegex(calls, r"(?m)^(rm|run|stop|volume rm|network rm) ")

    def test_a_stopped_drill_still_cleans_up(self):
        with tempfile.TemporaryDirectory() as t:
            e = setup(t, scenario={"claude": {NEW: False}}); e["COMPUTER_UPDATE_CLAUDE_WAIT"] = "120"
            work = os.path.join(t, "work"); os.makedirs(work)
            p = subprocess.Popen([sys.executable, DRIVE, "--org", e["DRILL_ORG"], "--work", work, "--out", os.path.join(t, "out")],
                                 env=dict(os.environ, **e), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                end = time.time() + 60
                while time.time() < end and f"0.1.10 up {NAME}" not in (read(os.path.join(t, "state", "launcher.log"))
                                                                         if os.path.exists(os.path.join(t, "state", "launcher.log")) else ""):
                    time.sleep(0.2)
                time.sleep(1)
                p.send_signal(signal.SIGTERM)
                got, _ = p.communicate(timeout=60)
            finally:
                if p.poll() is None: p.kill()
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(left(t), NOTHING)
            self.assertRegex(got, r"(?m)^ok cleans_up")
            self.assertRegex(got, r"(?m)^FAIL new_image: not run, .*stopped")


class StepReport(unittest.TestCase):
    """one line per feature, ok last only when every feature passed; a failure stands"""

    def test_every_feature_ok_ends_in_ok(self):
        r = update.Report(["a", "b"])
        r.ok("a"); r.ok("b", "detail")
        self.assertEqual(r.finish(), ["ok a", "ok b: detail", "ok"])

    def test_a_feature_never_reported_is_a_failure(self):
        r = update.Report(["a", "b"])
        r.ok("a")
        self.assertEqual(r.finish("the drill stopped"), ["ok a", "FAIL b: not run, the drill stopped"])
        self.assertFalse(r.passed())

    def test_a_failure_stands(self):
        r = update.Report(["a"])
        r.fail("a", "first"); r.ok("a")
        self.assertEqual(r.finish(), ["FAIL a: first"])

    def test_the_features_are_the_stories_criteria(self):
        self.assertEqual(update.FEATURES, ("picks_releases", "keeps_home", "keeps_hub", "new_image", "cleans_up"))


if __name__ == "__main__":
    unittest.main()
