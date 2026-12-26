#!/usr/bin/env python3
"""ForkRace tests. Shim results are labelled shim; nothing here is live Virtax."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import forkrace  # noqa: E402

READY_FACTS = {
    "kernel": "6.17.3-generic", "arch": "x86_64", "libc_name": "glibc",
    "glibc": "2.39", "kvm_exists": True, "kvm_writable": True,
    "cpu_flags": ["vmx"], "cpu_count": 8, "ram_gb": 32.0,
    "disk_free_gb": 200.0, "vx_on_path": "/usr/local/bin/vx", "python": "3.12.3",
}


def cfg(strategies, **over):
    data = {"base_machine": "mch_base", "disk": "dsk_base", "strategies": strategies}
    data.update(over)
    return forkrace.load_config(data)


def strat(name, score=None, exit_code=0):
    cmd = f"sh -c 'echo score={score}; exit {exit_code}'" if score is not None \
        else f"sh -c 'exit {exit_code}'"
    return {"name": name, "command": cmd, "score_regex": r"score=([0-9.]+)"}


class DoctorTests(unittest.TestCase):
    def test_ready_host(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS))
        self.assertEqual(r["verdict"], "READY")
        self.assertEqual(r["failed"], [])

    def test_missing_kvm_is_not_ready_with_remediation(self):
        facts = dict(READY_FACTS, kvm_exists=False, kvm_writable=False, cpu_flags=[])
        r = forkrace.evaluate_doctor(facts)
        self.assertEqual(r["verdict"], "NOT-READY")
        kvm = [c for c in r["checks"] if "/dev/kvm" in c["name"]][0]
        self.assertEqual(kvm["status"], "fail")
        self.assertIn("virtualization", kvm["remediation"])

    def test_old_kernel_and_glibc_fail(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS, kernel="6.8.0", glibc="2.31"))
        self.assertEqual(r["verdict"], "NOT-READY")
        self.assertIn("kernel >= 6.17", r["failed"])
        self.assertIn("glibc >= 2.34", r["failed"])

    def test_kernel_exactly_617_passes(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS, kernel="6.17"))
        self.assertEqual(r["verdict"], "READY")

    def test_kvm_present_not_writable_fails(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS, kvm_writable=False))
        self.assertEqual(r["verdict"], "NOT-READY")
        self.assertTrue(any("kvm group" in c["remediation"] for c in r["checks"]))

    def test_low_ram_and_disk_fail(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS, ram_gb=2.0, disk_free_gb=3.0))
        self.assertEqual(len(r["failed"]), 2)

    def test_missing_vx_is_warning_not_blocker(self):
        r = forkrace.evaluate_doctor(dict(READY_FACTS, vx_on_path=""))
        self.assertEqual(r["verdict"], "READY")
        self.assertIn("vx CLI on PATH", r["warnings"])

    def test_version_parsing(self):
        self.assertEqual(forkrace.parse_version("7.0.0-58-generic"), (7, 0, 0))
        self.assertEqual(forkrace.parse_version(""), ())
        self.assertTrue(forkrace.version_at_least((6, 17), (6, 17)))
        self.assertFalse(forkrace.version_at_least((6, 16, 9), (6, 17)))


class PlanTests(unittest.TestCase):
    def test_plan_has_exact_documented_commands(self):
        plan = forkrace.build_plan(cfg([strat("alpha", 1), strat("beta", 2)]))
        cmds = [s["command"] for s in plan]
        self.assertIn("vx machine capture mch_base --name forkrace-point", cmds)
        self.assertIn("vx point wait <pnt_captured>", cmds)
        self.assertIn("vx network create --name forkrace-net", cmds)
        self.assertIn("vx disk copy dsk_base --name forkrace-alpha-disk", cmds)
        self.assertTrue(any(c.startswith("vx machine create <dsk_copy:alpha> --point <pnt_captured>")
                            and "--net eth0=<net_created>" in c for c in cmds))
        self.assertTrue(any(c.startswith("vx machine exec <mch_fork:beta> -- ") for c in cmds))
        # capture happens exactly once, before every fork
        self.assertEqual(sum("machine capture" in c for c in cmds), 1)

    def test_plan_reuses_supplied_network(self):
        plan = forkrace.build_plan(cfg([strat("a", 1), strat("b", 2)], network="net_existing"))
        cmds = [s["command"] for s in plan]
        self.assertFalse(any("network create" in c for c in cmds))
        self.assertTrue(any("eth0=net_existing" in c for c in cmds))

    def test_guardrail_max_forks(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([strat(f"s{i}", i) for i in range(9)])

    def test_guardrail_min_forks(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([strat("only", 1)])

    def test_guardrail_timeout_cap(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([dict(strat("a", 1), timeout_seconds=601), strat("b", 2)])

    def test_duplicate_names_rejected(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([strat("dup", 1), strat("dup", 2)])

    def test_bad_slug_and_empty_command_rejected(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([{"name": "Bad Name!", "command": "true"}, strat("b", 2)])
        with self.assertRaises(forkrace.PlanError):
            cfg([{"name": "a", "command": "  "}, strat("b", 2)])

    def test_bad_score_regex_rejected(self):
        with self.assertRaises(forkrace.PlanError):
            cfg([dict(strat("a", 1), score_regex="([0-9"), strat("b", 2)])

    def test_missing_base_or_disk_rejected(self):
        with self.assertRaises(forkrace.PlanError):
            forkrace.load_config({"strategies": [strat("a", 1), strat("b", 2)]})


class ParsingScoringTests(unittest.TestCase):
    def test_parse_ids_all_kinds(self):
        text = "point pnt_000001 machine mch_abc-1 disk dsk_X9 net net_42 other foo_1"
        self.assertEqual(forkrace.parse_ids(text),
                         ["pnt_000001", "mch_abc-1", "dsk_X9", "net_42"])
        self.assertEqual(forkrace.parse_id(text, "mch"), "mch_abc-1")
        self.assertIsNone(forkrace.parse_id(text, "zzz"))
        self.assertEqual(forkrace.parse_ids(""), [])

    def test_extract_score(self):
        self.assertEqual(forkrace.extract_score("done score=67.5 ok", r"score=([0-9.]+)"), 67.5)
        self.assertIsNone(forkrace.extract_score("no score here", r"score=([0-9.]+)"))
        self.assertIsNone(forkrace.extract_score("score=5", ""))

    def test_winner_highest_score_among_successes(self):
        results = [
            {"name": "slow-high", "exit_code": 0, "score": 90.0, "duration_seconds": 9.0},
            {"name": "fast-low", "exit_code": 0, "score": 10.0, "duration_seconds": 1.0},
            {"name": "crashed-best", "exit_code": 3, "score": 999.0, "duration_seconds": 0.5},
        ]
        self.assertEqual(forkrace.pick_winner(results)["name"], "slow-high")

    def test_winner_tie_breaks_faster(self):
        results = [
            {"name": "a", "exit_code": 0, "score": None, "duration_seconds": 5.0},
            {"name": "b", "exit_code": 0, "score": None, "duration_seconds": 2.0},
        ]
        self.assertEqual(forkrace.pick_winner(results)["name"], "b")

    def test_no_winner_when_all_fail(self):
        results = [{"name": "a", "exit_code": 1, "score": 5.0, "duration_seconds": 1.0}]
        self.assertIsNone(forkrace.pick_winner(results))


class ShimRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = dict(os.environ, FAKE_VX_STATE=str(Path(self.tmp.name) / "state.json"))
        self.report = str(Path(self.tmp.name) / "race-report.json")
        self.shim = str(ROOT / "fake-vx")

    def state(self):
        return json.loads(Path(self.env["FAKE_VX_STATE"]).read_text())

    def test_full_shim_race_end_to_end(self):
        config = cfg([strat("cautious", 41), strat("balanced", 67),
                      strat("broken", 99, exit_code=3)])
        logs = []
        report = forkrace.run_race(config, self.shim, mode="shim",
                                   cleanup_cmd="{vx} machine delete {id}",
                                   report_path=self.report, env=self.env,
                                   log=logs.append)
        self.assertEqual(report["mode"], "shim")
        self.assertIn("NOT a live Virtax result", report["honesty"])
        self.assertTrue(report["point"].startswith("pnt_"))
        self.assertTrue(report["network"].startswith("net_"))
        self.assertEqual(report["winner"]["name"], "balanced")
        self.assertEqual(report["winner"]["score"], 67.0)
        self.assertEqual(len(report["forks"]), 3)
        # losers cleaned via shim-only delete; winner kept in shim state
        self.assertEqual(len(report["cleaned_up"]), 2)
        self.assertEqual(report["pending_cleanup"], [])
        machines = self.state()["machines"]
        self.assertEqual(list(machines), [report["winner"]["machine"]])
        # report file on disk matches
        on_disk = json.loads(Path(self.report).read_text())
        self.assertEqual(on_disk["winner"]["name"], "balanced")
        self.assertTrue(all("[SHIM]" in line for line in logs))

    def test_cleanup_on_failure_mid_race(self):
        # Second strategy's disk-copy name contains 'explode' -> shim fails it;
        # the first fork must be cleaned up and no winner declared.
        config = cfg([strat("first", 10), strat("explode", 20)])
        report = forkrace.run_race(config, self.shim, mode="shim",
                                   cleanup_cmd="{vx} machine delete {id}",
                                   report_path=self.report, env=self.env,
                                   log=lambda *_: None)
        self.assertIsNone(report["winner"])
        self.assertTrue(report["errors"])
        self.assertEqual(len(report["cleaned_up"]), 1)
        self.assertEqual(self.state()["machines"], {})

    def test_capture_failure_writes_report_no_forks(self):
        config = cfg([strat("a", 1), strat("b", 2)], base_machine="mch_fail_base")
        report = forkrace.run_race(config, self.shim, mode="shim",
                                   report_path=self.report, env=self.env,
                                   log=lambda *_: None)
        self.assertIsNone(report["winner"])
        self.assertEqual(report["forks"], [])
        self.assertTrue(Path(self.report).exists())

    def test_no_cleanup_cmd_records_pending_cleanup(self):
        config = cfg([strat("a", 1), strat("b", 2)])
        report = forkrace.run_race(config, self.shim, mode="shim",
                                   report_path=self.report, env=self.env,
                                   log=lambda *_: None)
        self.assertEqual(report["winner"]["name"], "b")
        self.assertEqual(len(report["pending_cleanup"]), 1)
        self.assertEqual(report["cleaned_up"], [])

    def test_demo_subcommand_is_labelled_shim(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = forkrace.main(["demo", "--report", self.report])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("SHIM", text)
        self.assertIn("NOT a live", text)
        self.assertEqual(json.loads(Path(self.report).read_text())["winner"]["name"], "balanced")


class CliGuardTests(unittest.TestCase):
    def test_run_refuses_without_yes(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = forkrace.main(["run", "--strategies", "whatever.json"])
        self.assertEqual(rc, 2)
        self.assertIn("--yes", err.getvalue())

    def test_plan_cli_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            path.write_text(json.dumps({"base_machine": "mch_x", "disk": "dsk_x",
                                        "strategies": [strat("a", 1), strat("b", 2)]}))
            out = io.StringIO()
            with redirect_stdout(out):
                rc = forkrace.main(["plan", "--strategies", str(path)])
            self.assertEqual(rc, 0)
            self.assertIn("DRY RUN", out.getvalue())
            self.assertIn("vx machine capture mch_x", out.getvalue())

    def test_fake_vx_deterministic_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, FAKE_VX_STATE=str(Path(tmp) / "s.json"))
            shim = str(ROOT / "fake-vx")
            r1 = subprocess.run([shim, "network", "create", "--name", "n"],
                                capture_output=True, text=True, env=env)
            r2 = subprocess.run([shim, "machine", "capture", "mch_base", "--name", "p"],
                                capture_output=True, text=True, env=env)
            self.assertIn("net_000001", r1.stdout)
            self.assertIn("pnt_000001", r2.stdout)
            self.assertIn("SHIM", r1.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
