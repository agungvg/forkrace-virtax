#!/usr/bin/env python3
"""ForkRace — race N strategies from one captured Virtax machine point.

ForkRace captures a point from a base machine once, forks one machine per
strategy from that identical point, execs each strategy, scores the results,
keeps the winner and records the losers for cleanup.

Honesty contract:
  * `doctor` reports real host facts. It never guesses.
  * `plan` is a dry run. It prints the exact documented `vx` commands.
  * `run` only talks to a real `vx` binary you point it at, and refuses
    without an explicit --yes.
  * `demo` runs against the bundled fake-vx shim and is labelled SHIM in
    every line of output and in the report. Shim results are NOT live
    Virtax results.

Documented vx commands used (and only these):
  vx machine capture <mch> --name X          -> pnt_
  vx point wait <pnt>
  vx disk copy <dsk> --name X                -> dsk_
  vx machine create <dsk> --point <pnt> --name X --net eth0=<net> -> mch_
  vx machine exec <mch> -- cmd
  vx network create --name X                 -> net_

No delete command is in the documented set provided to this project, so
ForkRace never invents one. Cleanup of losers is recorded in the report as
`pending_cleanup` IDs for the operator, unless the operator supplies their
own cleanup command template (--cleanup-cmd). The fake-vx shim implements a
shim-only `machine delete` so the demo/tests can prove the cleanup path;
that command is labelled shim-only wherever it appears.

Stdlib only. Python 3.9+.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

VERSION = "1.0.0"
MAX_FORKS = 8
MIN_FORKS = 2
MAX_TIMEOUT = 600          # seconds, hard cap per strategy exec
DEFAULT_TIMEOUT = 120
MIN_KERNEL = (6, 17)
MIN_GLIBC = (2, 34)
MIN_RAM_GB = 4.0
MIN_DISK_FREE_GB = 10.0

ID_RE = re.compile(r"\b(mch|pnt|dsk|net)_[A-Za-z0-9][A-Za-z0-9_-]*\b")


# --------------------------------------------------------------------------
# ID parsing
# --------------------------------------------------------------------------
def parse_ids(text: str) -> list[str]:
    """Return all Virtax-style IDs (mch_/pnt_/dsk_/net_) found in text."""
    if not text:
        return []
    return [m.group(0) for m in ID_RE.finditer(text)]


def parse_id(text: str, prefix: str) -> str | None:
    """Return the first ID with the given prefix (e.g. 'pnt'), or None."""
    for ident in parse_ids(text):
        if ident.startswith(prefix + "_"):
            return ident
    return None


# --------------------------------------------------------------------------
# doctor
# --------------------------------------------------------------------------
def parse_version(text: str) -> tuple[int, ...]:
    """Parse '6.17.3-foo' / '2.39' into a tuple of ints; () if unparseable."""
    if not text:
        return ()
    m = re.match(r"\s*(\d+(?:\.\d+)*)", str(text))
    if not m:
        return ()
    return tuple(int(p) for p in m.group(1).split("."))


def version_at_least(found: tuple[int, ...], minimum: tuple[int, ...]) -> bool:
    if not found:
        return False
    width = max(len(found), len(minimum))
    f = found + (0,) * (width - len(found))
    m = minimum + (0,) * (width - len(minimum))
    return f >= m


def collect_facts() -> dict:
    """Collect real host facts. Every value here is measured, not assumed."""
    facts: dict = {}
    facts["kernel"] = platform.release()
    facts["arch"] = platform.machine()
    libc_name, libc_ver = platform.libc_ver()
    facts["libc_name"] = libc_name or ""
    facts["glibc"] = libc_ver or ""
    facts["kvm_exists"] = os.path.exists("/dev/kvm")
    facts["kvm_writable"] = os.access("/dev/kvm", os.W_OK | os.R_OK) if facts["kvm_exists"] else False

    flags: set[str] = set()
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if line.lower().startswith("flags") or line.lower().startswith("features"):
                    flags.update(line.split(":", 1)[1].split())
                    break
    except OSError:
        pass
    facts["cpu_flags"] = sorted(flags & {"vmx", "svm"})
    facts["cpu_count"] = os.cpu_count() or 0

    ram_gb = 0.0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    ram_gb = int(line.split()[1]) / (1024 * 1024)  # kB -> GiB
                    break
    except (OSError, ValueError, IndexError):
        pass
    facts["ram_gb"] = round(ram_gb, 2)

    try:
        usage = shutil.disk_usage(os.path.expanduser("~"))
        facts["disk_free_gb"] = round(usage.free / (1024 ** 3), 2)
    except OSError:
        facts["disk_free_gb"] = 0.0
    facts["vx_on_path"] = shutil.which("vx") or ""
    facts["python"] = platform.python_version()
    return facts


@dataclass
class Check:
    name: str
    status: str          # pass | fail | warn
    detail: str
    remediation: str = ""


def evaluate_doctor(facts: dict) -> dict:
    """Pure evaluation of injected facts -> checks + verdict. Testable."""
    checks: list[Check] = []

    kernel = parse_version(facts.get("kernel", ""))
    ok = version_at_least(kernel, MIN_KERNEL)
    checks.append(Check(
        "kernel >= 6.17", "pass" if ok else "fail",
        f"kernel {facts.get('kernel') or 'unknown'}",
        "" if ok else "Upgrade the host kernel to 6.17 or newer (Virtax worker requirement), then reboot into it."))

    kvm_exists = bool(facts.get("kvm_exists"))
    kvm_writable = bool(facts.get("kvm_writable"))
    if kvm_exists and kvm_writable:
        checks.append(Check("/dev/kvm present + writable", "pass", "/dev/kvm exists and is readable/writable"))
    elif kvm_exists:
        checks.append(Check("/dev/kvm present + writable", "fail", "/dev/kvm exists but is not writable by this user",
                            "Add your user to the kvm group (sudo usermod -aG kvm $USER), re-login, or fix udev permissions on /dev/kvm."))
    else:
        checks.append(Check("/dev/kvm present + writable", "fail", "/dev/kvm does not exist on this host",
                            "Enable virtualization (VT-x/AMD-V) in firmware and load kvm/kvm_intel/kvm_amd, or run on a bare-metal / nested-virt host. A plain VM without nested virtualization cannot be a Virtax worker."))

    glibc = parse_version(facts.get("glibc", ""))
    libc_name = (facts.get("libc_name") or "").lower()
    if libc_name and "glibc" not in libc_name and glibc == ():
        checks.append(Check("glibc >= 2.34", "warn", f"libc is {facts.get('libc_name')} {facts.get('glibc')}, not glibc",
                            "Virtax workers need glibc >= 2.34; musl/other libcs are unverified."))
    else:
        ok = version_at_least(glibc, MIN_GLIBC)
        checks.append(Check("glibc >= 2.34", "pass" if ok else "fail",
                            f"glibc {facts.get('glibc') or 'unknown'}",
                            "" if ok else "Upgrade the distro / glibc to 2.34 or newer (e.g. Ubuntu 22.04+ / Debian 12+)."))

    arch = facts.get("arch") or "unknown"
    if arch in ("x86_64", "AMD64"):
        checks.append(Check("architecture", "pass", f"arch {arch}"))
    elif arch in ("aarch64", "arm64"):
        checks.append(Check("architecture", "warn", f"arch {arch}",
                            "x86_64 is the verified worker arch; aarch64 is unverified for Virtax workers."))
    else:
        checks.append(Check("architecture", "fail", f"arch {arch}",
                            "Use an x86_64 host with hardware virtualization."))

    flags = facts.get("cpu_flags") or []
    if flags:
        checks.append(Check("CPU virt flags (vmx/svm)", "pass", "flags: " + ", ".join(flags)))
    else:
        checks.append(Check("CPU virt flags (vmx/svm)", "fail", "no vmx/svm flag visible in /proc/cpuinfo",
                            "Enable VT-x/AMD-V in firmware, or use a host that exposes nested virtualization to this guest."))

    ram = float(facts.get("ram_gb") or 0)
    ok = ram >= MIN_RAM_GB
    checks.append(Check(f"RAM >= {MIN_RAM_GB:.0f} GiB", "pass" if ok else "fail",
                        f"RAM {ram:.1f} GiB",
                        "" if ok else f"Forking up to {MAX_FORKS} machines needs headroom; use a host with at least {MIN_RAM_GB:.0f} GiB RAM."))

    disk = float(facts.get("disk_free_gb") or 0)
    ok = disk >= MIN_DISK_FREE_GB
    checks.append(Check(f"disk free >= {MIN_DISK_FREE_GB:.0f} GiB", "pass" if ok else "fail",
                        f"disk free {disk:.1f} GiB (home filesystem)",
                        "" if ok else "Free disk space or attach a larger disk; each fork copies a disk."))

    vx = facts.get("vx_on_path") or ""
    checks.append(Check("vx CLI on PATH", "pass" if vx else "warn",
                        f"vx at {vx}" if vx else "vx not found on PATH",
                        "" if vx else "Install the Virtax vx CLI and put it on PATH before `forkrace run`. `plan` and `demo` work without it."))

    failed = [c for c in checks if c.status == "fail"]
    warned = [c for c in checks if c.status == "warn"]
    verdict = "NOT-READY" if failed else "READY"
    return {
        "verdict": verdict,
        "checks": [asdict(c) for c in checks],
        "failed": [c.name for c in failed],
        "warnings": [c.name for c in warned],
        "facts": facts,
    }


def cmd_doctor(args) -> int:
    result = evaluate_doctor(collect_facts())
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("ForkRace doctor — can this host be a Virtax worker?")
        for c in result["checks"]:
            mark = {"pass": "PASS", "fail": "FAIL", "warn": "WARN"}[c["status"]]
            print(f"  [{mark}] {c['name']:<32} {c['detail']}")
            if c["status"] != "pass" and c["remediation"]:
                print(f"         fix: {c['remediation']}")
        print(f"\nVerdict: {result['verdict']}"
              + (f"  (failing: {', '.join(result['failed'])})" if result["failed"] else "")
              + (f"  (warnings: {', '.join(result['warnings'])})" if result["warnings"] else ""))
        if result["verdict"] == "NOT-READY":
            print("ForkRace plan/demo still work here; `run` needs a READY host + real vx.")
    return 0 if result["verdict"] == "READY" else 1


# --------------------------------------------------------------------------
# strategies + plan
# --------------------------------------------------------------------------
class PlanError(ValueError):
    pass


@dataclass
class Strategy:
    name: str
    command: str
    score_regex: str = ""
    timeout_seconds: int = DEFAULT_TIMEOUT


@dataclass
class RaceConfig:
    base_machine: str
    disk: str
    network: str = ""
    point_name: str = "forkrace-point"
    network_name: str = "forkrace-net"
    strategies: list = field(default_factory=list)


SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


def load_config(data) -> RaceConfig:
    """Validate a strategies document (dict or bare list) -> RaceConfig."""
    if isinstance(data, list):
        data = {"strategies": data}
    if not isinstance(data, dict):
        raise PlanError("strategies file must be a JSON object or list")
    base = str(data.get("base_machine", "")).strip()
    disk = str(data.get("disk", "")).strip()
    if not base:
        raise PlanError("base_machine is required (the mch_ to capture a point from)")
    if not disk:
        raise PlanError("disk is required (the dsk_ copied for each fork)")
    default_timeout = data.get("timeout_seconds", DEFAULT_TIMEOUT)
    raw = data.get("strategies")
    if not isinstance(raw, list) or not raw:
        raise PlanError("strategies must be a non-empty list")
    if len(raw) < MIN_FORKS:
        raise PlanError(f"a race needs at least {MIN_FORKS} strategies (got {len(raw)})")
    if len(raw) > MAX_FORKS:
        raise PlanError(f"guardrail: max {MAX_FORKS} forks per race (got {len(raw)}); split the race")

    strategies: list[Strategy] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise PlanError(f"strategy #{i + 1} must be an object")
        name = str(item.get("name", "")).strip().lower()
        if not SLUG_RE.match(name):
            raise PlanError(f"strategy name {name!r} must be a slug: lowercase letters/digits/hyphens, max 32 chars")
        if name in seen:
            raise PlanError(f"duplicate strategy name {name!r}")
        seen.add(name)
        cmd = item.get("command", "")
        if isinstance(cmd, list):
            cmd = shlex.join([str(c) for c in cmd])
        cmd = str(cmd).strip()
        if not cmd:
            raise PlanError(f"strategy {name!r} has an empty command")
        timeout = item.get("timeout_seconds", default_timeout)
        try:
            timeout = int(timeout)
        except (TypeError, ValueError):
            raise PlanError(f"strategy {name!r} timeout_seconds must be an integer")
        if timeout < 1:
            raise PlanError(f"strategy {name!r} timeout_seconds must be >= 1")
        if timeout > MAX_TIMEOUT:
            raise PlanError(f"guardrail: timeout cap is {MAX_TIMEOUT}s (strategy {name!r} asked {timeout}s)")
        score_regex = str(item.get("score_regex", "") or "")
        if score_regex:
            try:
                re.compile(score_regex)
            except re.error as exc:
                raise PlanError(f"strategy {name!r} score_regex is invalid: {exc}")
        strategies.append(Strategy(name, cmd, score_regex, timeout))

    return RaceConfig(
        base_machine=base, disk=disk,
        network=str(data.get("network", "") or "").strip(),
        point_name=str(data.get("point_name", "forkrace-point") or "forkrace-point"),
        network_name=str(data.get("network_name", "forkrace-net") or "forkrace-net"),
        strategies=strategies,
    )


def build_plan(cfg: RaceConfig) -> list[dict]:
    """Exact documented vx commands, in order. Placeholders in <angle>."""
    steps: list[dict] = []
    steps.append({"step": "capture-point", "command":
                  f"vx machine capture {cfg.base_machine} --name {cfg.point_name}",
                  "expect": "pnt_… (captured once; every fork starts identical)"})
    steps.append({"step": "wait-point", "command": "vx point wait <pnt_captured>",
                  "expect": "point ready before any fork is created"})
    if cfg.network:
        steps.append({"step": "network", "command": f"# reuse existing network {cfg.network}",
                      "expect": "no network created"})
    else:
        steps.append({"step": "create-network", "command":
                      f"vx network create --name {cfg.network_name}",
                      "expect": "net_… shared by all forks"})
    net_ref = cfg.network or "<net_created>"
    for s in cfg.strategies:
        steps.append({"step": f"fork:{s.name}", "command":
                      f"vx disk copy {cfg.disk} --name forkrace-{s.name}-disk",
                      "expect": "dsk_… private copy for this fork"})
        steps.append({"step": f"fork:{s.name}", "command":
                      f"vx machine create <dsk_copy:{s.name}> --point <pnt_captured> "
                      f"--name forkrace-{s.name} --net eth0={net_ref}",
                      "expect": "mch_… forked from the captured point"})
        steps.append({"step": f"exec:{s.name}", "command":
                      f"vx machine exec <mch_fork:{s.name}> -- {s.command}",
                      "expect": f"exit code + stdout scored (timeout {s.timeout_seconds}s"
                                + (f", score_regex {s.score_regex!r}" if s.score_regex else ", faster wins ties") + ")"})
    steps.append({"step": "score", "command":
                  "# rank: exit 0 first, then higher extracted score, then faster wall time",
                  "expect": "one winner kept; every other fork is a loser"})
    steps.append({"step": "cleanup-losers", "command":
                  "# no delete command in the documented vx set: loser mch_/dsk_ IDs are "
                  "recorded in race-report.json pending_cleanup for operator removal "
                  "(or pass --cleanup-cmd with your own delete command)",
                  "expect": "winner machine kept; losers listed, never silently dropped"})
    return steps


def cmd_plan(args) -> int:
    try:
        data = json.loads(Path(args.strategies).read_text(encoding="utf-8"))
        cfg = load_config(data)
    except (OSError, json.JSONDecodeError, PlanError) as exc:
        print(f"plan error: {exc}", file=sys.stderr)
        return 2
    steps = build_plan(cfg)
    if args.json:
        print(json.dumps({"dry_run": True, "forks": len(cfg.strategies), "steps": steps}, indent=2))
        return 0
    print(f"ForkRace plan (DRY RUN — nothing executed) · {len(cfg.strategies)} forks "
          f"from {cfg.base_machine} · guardrails: max {MAX_FORKS} forks, timeout cap {MAX_TIMEOUT}s")
    for i, step in enumerate(steps, 1):
        print(f"{i:>2}. [{step['step']}] {step['command']}")
        print(f"    -> {step['expect']}")
    print("\nRun it for real on a READY host:  forkrace.py run --strategies <file> --yes")
    return 0


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def extract_score(stdout: str, score_regex: str) -> float | None:
    if not score_regex or not stdout:
        return None
    m = re.search(score_regex, stdout)
    if not m:
        return None
    raw = m.group(1) if m.groups() else m.group(0)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def rank_results(results: list[dict]) -> list[dict]:
    """Best first: success, then higher score, then faster. Failures last."""
    def key(r):
        success = 0 if r.get("exit_code") == 0 else 1
        score = r.get("score")
        score_key = -(score if isinstance(score, (int, float)) else 0.0)
        duration = r.get("duration_seconds")
        duration_key = duration if isinstance(duration, (int, float)) else float("inf")
        return (success, score_key, duration_key, r.get("name", ""))
    return sorted(results, key=key)


def pick_winner(results: list[dict]) -> dict | None:
    ranked = rank_results([r for r in results if r.get("exit_code") is not None])
    if not ranked or ranked[0].get("exit_code") != 0:
        return None
    return ranked[0]


# --------------------------------------------------------------------------
# run / demo engine
# --------------------------------------------------------------------------
def _run_cmd(argv: list[str], timeout: int, env: dict | None = None) -> dict:
    started = time.monotonic()
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
        return {"argv": argv, "exit_code": proc.returncode, "stdout": proc.stdout,
                "stderr": proc.stderr, "duration_seconds": round(time.monotonic() - started, 3),
                "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        return {"argv": argv, "exit_code": None,
                "stdout": (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                "stderr": f"timeout after {timeout}s",
                "duration_seconds": round(time.monotonic() - started, 3), "timed_out": True}
    except OSError as exc:
        return {"argv": argv, "exit_code": None, "stdout": "", "stderr": str(exc),
                "duration_seconds": round(time.monotonic() - started, 3), "timed_out": False}


def run_race(cfg: RaceConfig, vx: str, *, mode: str = "live",
             cleanup_cmd: str = "", report_path: str = "race-report.json",
             env: dict | None = None, log=print) -> dict:
    """Execute the race via the vx binary at `vx`. mode: 'live' or 'shim'."""
    label = "SHIM" if mode == "shim" else "LIVE"
    report: dict = {
        "tool": "forkrace", "version": VERSION, "mode": mode,
        "honesty": ("fake-vx shim run — NOT a live Virtax result" if mode == "shim"
                    else "executed via the vx binary supplied by the operator"),
        "base_machine": cfg.base_machine, "disk": cfg.disk,
        "point": None, "network": cfg.network or None,
        "forks": [], "winner": None, "pending_cleanup": [],
        "cleaned_up": [], "errors": [], "started_at": int(time.time()),
    }
    created_machines: list[str] = []

    def cleanup(ids: list[str], why: str) -> None:
        for ident in ids:
            if cleanup_cmd:
                cmd = cleanup_cmd.replace("{vx}", vx).replace("{id}", ident)
                res = _run_cmd(shlex.split(cmd), timeout=60, env=env)
                if res["exit_code"] == 0:
                    report["cleaned_up"].append(ident)
                    log(f"[{label}] cleanup ({why}): {cmd} -> ok")
                    continue
                log(f"[{label}] cleanup ({why}): {cmd} -> FAILED ({res['stderr'].strip()})")
            if ident not in report["pending_cleanup"]:
                report["pending_cleanup"].append(ident)

    def fail(msg: str) -> dict:
        report["errors"].append(msg)
        log(f"[{label}] ERROR: {msg}")
        cleanup(created_machines, "failure")
        report["finished_at"] = int(time.time())
        _write_report(report, report_path)
        return report

    # 1. capture point once
    res = _run_cmd([vx, "machine", "capture", cfg.base_machine, "--name", cfg.point_name],
                   timeout=MAX_TIMEOUT, env=env)
    point = parse_id(res["stdout"], "pnt")
    log(f"[{label}] capture: {' '.join(res['argv'])} -> {point or 'NO pnt_ ID'}")
    if res["exit_code"] != 0 or not point:
        return fail(f"capture failed (exit {res['exit_code']}): {(res['stderr'] or res['stdout']).strip()[:300]}")
    report["point"] = point
    # A fork needs a copy of the POINT's boot disk (docs example), which is
    # not necessarily cfg.disk. Capture output lists "Disks: boot dsk_…".
    point_disk = parse_id(res["stdout"], "dsk") or cfg.disk
    report["point_disk"] = point_disk
    log(f"[{label}] point disk: {point_disk}")

    # 2. wait for the point
    res = _run_cmd([vx, "point", "wait", point], timeout=MAX_TIMEOUT, env=env)
    log(f"[{label}] wait: vx point wait {point} -> exit {res['exit_code']}")
    if res["exit_code"] != 0:
        return fail(f"point wait failed (exit {res['exit_code']}): {(res['stderr'] or res['stdout']).strip()[:300]}")

    # 3. network (create only if not supplied)
    network = cfg.network
    if not network:
        res = _run_cmd([vx, "network", "create", "--name", cfg.network_name],
                       timeout=MAX_TIMEOUT, env=env)
        network = parse_id(res["stdout"], "net") or ""
        log(f"[{label}] network: vx network create --name {cfg.network_name} -> {network or 'NO net_ ID'}")
        if res["exit_code"] != 0 or not network:
            return fail(f"network create failed (exit {res['exit_code']}): {(res['stderr'] or res['stdout']).strip()[:300]}")
        report["network"] = network

    # 4. fork + exec each strategy
    for s in cfg.strategies:
        fork: dict = {"name": s.name, "command": s.command, "disk_copy": None,
                      "machine": None, "exit_code": None, "score": None,
                      "duration_seconds": None, "stdout_tail": "", "error": ""}
        report["forks"].append(fork)

        res = _run_cmd([vx, "disk", "copy", point_disk, "--name", f"forkrace-{s.name}-disk"],
                       timeout=MAX_TIMEOUT, env=env)
        disk_copy = parse_id(res["stdout"], "dsk")
        log(f"[{label}] fork {s.name}: disk copy -> {disk_copy or 'NO dsk_ ID'}")
        if res["exit_code"] != 0 or not disk_copy:
            fork["error"] = f"disk copy failed (exit {res['exit_code']})"
            return fail(f"strategy {s.name}: disk copy failed; cleaning up forks created so far")
        fork["disk_copy"] = disk_copy

        res = _run_cmd([vx, "machine", "create", disk_copy, "--point", point,
                        "--name", f"forkrace-{s.name}", "--net", f"eth0={network}"],
                       timeout=MAX_TIMEOUT, env=env)
        machine = parse_id(res["stdout"], "mch")
        log(f"[{label}] fork {s.name}: machine create -> {machine or 'NO mch_ ID'}")
        if res["exit_code"] != 0 or not machine:
            detail = (res["stderr"] or res["stdout"]).strip()[:400]
            fork["error"] = f"machine create failed (exit {res['exit_code']}): {detail}"
            cleanup([disk_copy], "orphan disk copy")
            return fail(f"strategy {s.name}: machine create failed: {detail}")
        fork["machine"] = machine
        created_machines.append(machine)

        # A fork from a point needs a moment to become exec-able (live:
        # instant exit 125). Retry only that transport failure, up to 60s;
        # the strategy itself still runs exactly once successfully.
        deadline = time.time() + 60
        while True:
            res = _run_cmd([vx, "machine", "exec", machine, "--"] + shlex.split(s.command),
                           timeout=s.timeout_seconds, env=env)
            if res["exit_code"] != 125 or time.time() >= deadline:
                break
            time.sleep(2)
        fork["exit_code"] = res["exit_code"]
        fork["duration_seconds"] = res["duration_seconds"]
        fork["stdout_tail"] = (res["stdout"] or "")[-2000:]
        fork["score"] = extract_score(res["stdout"], s.score_regex)
        if res["timed_out"]:
            fork["error"] = f"exec timed out after {s.timeout_seconds}s"
        if res["exit_code"] == 125:
            fork["error"] = f"exec transport failed: {(res['stderr'] or '').strip()[:300]}"
        log(f"[{label}] exec {s.name}: exit {res['exit_code']} "
            f"score {fork['score']} in {res['duration_seconds']}s")

    # 5. score, keep winner, cleanup losers
    winner = pick_winner(report["forks"])
    if winner:
        report["winner"] = {"name": winner["name"], "machine": winner["machine"],
                            "score": winner["score"], "exit_code": winner["exit_code"],
                            "duration_seconds": winner["duration_seconds"]}
        losers = [f["machine"] for f in report["forks"]
                  if f["machine"] and f["machine"] != winner["machine"]]
        log(f"[{label}] WINNER: {winner['name']} ({winner['machine']}) score={winner['score']}")
        cleanup(losers, "loser")
    else:
        report["errors"].append("no strategy exited 0; no winner kept")
        log(f"[{label}] no winner: every strategy failed")
        cleanup(created_machines, "no winner")

    report["finished_at"] = int(time.time())
    _write_report(report, report_path)
    log(f"[{label}] report written: {report_path}")
    return report


def _write_report(report: dict, report_path: str) -> None:
    Path(report_path).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def cmd_run(args) -> int:
    if not args.yes:
        print("refusing to run without --yes. Preview first: "
              "forkrace.py plan --strategies <file>", file=sys.stderr)
        return 2
    try:
        cfg = load_config(json.loads(Path(args.strategies).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, PlanError) as exc:
        print(f"run error: {exc}", file=sys.stderr)
        return 2
    vx = args.vx or os.environ.get("FORKRACE_VX") or shutil.which("vx") or "vx"
    if not (os.path.isfile(vx) and os.access(vx, os.X_OK)) and not shutil.which(vx):
        print(f"run error: vx binary not found/executable: {vx}. "
              "Install the Virtax CLI, or use `demo` for the labelled shim.", file=sys.stderr)
        return 2
    report = run_race(cfg, vx, mode="live", cleanup_cmd=args.cleanup_cmd or "",
                      report_path=args.report)
    return 0 if report["winner"] else 1


DEMO_STRATEGIES = {
    "base_machine": "mch_demo_base",
    "disk": "dsk_demo_base",
    "timeout_seconds": 30,
    "strategies": [
        {"name": "cautious", "command": "sh -c 'echo tuning=cautious; echo score=41'",
         "score_regex": r"score=([0-9.]+)"},
        {"name": "balanced", "command": "sh -c 'echo tuning=balanced; echo score=67'",
         "score_regex": r"score=([0-9.]+)"},
        {"name": "aggressive", "command": "sh -c 'echo tuning=aggressive; echo score=58'",
         "score_regex": r"score=([0-9.]+)"},
        {"name": "broken", "command": "sh -c 'echo tuning=broken; echo score=99; exit 3'",
         "score_regex": r"score=([0-9.]+)"},
    ],
}


def cmd_demo(args) -> int:
    here = Path(__file__).resolve().parent
    shim = here / "fake-vx"
    if not shim.exists():
        print(f"demo error: fake-vx shim not found at {shim}", file=sys.stderr)
        return 2
    print("=" * 68)
    print("ForkRace DEMO — SHIM run against bundled fake-vx.")
    print("This proves the ForkRace engine end-to-end. It is NOT a live")
    print("Virtax cluster and these numbers are NOT live Virtax results.")
    print("=" * 68)
    cfg = load_config(json.loads(json.dumps(DEMO_STRATEGIES)))
    env = dict(os.environ)
    env.setdefault("FAKE_VX_STATE", str(Path(args.report).resolve().parent / ".fake-vx-state.json"))
    # Shim-only delete proves the cleanup path; not a documented vx command.
    report = run_race(cfg, str(shim), mode="shim",
                      cleanup_cmd="{vx} machine delete {id}",
                      report_path=args.report, env=env)
    if report["winner"]:
        print(f"[SHIM] demo winner: {report['winner']['name']} "
              f"(score {report['winner']['score']}); losers cleaned via shim-only delete: "
              f"{report['cleaned_up']}")
    return 0 if report["winner"] else 1


# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forkrace",
                                     description="Race strategies from one captured Virtax point.")
    parser.add_argument("--version", action="version", version=f"forkrace {VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="real host checks for Virtax worker readiness")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("plan", help="dry-run: print exact vx commands (default, executes nothing)")
    p.add_argument("--strategies", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("run", help="execute via a real vx binary (requires --yes)")
    p.add_argument("--strategies", required=True)
    p.add_argument("--yes", action="store_true", help="explicit confirmation to create real machines")
    p.add_argument("--vx", default="", help="path to vx binary (default: $FORKRACE_VX or vx on PATH)")
    p.add_argument("--cleanup-cmd", default="",
                   help="operator cleanup template with {vx} and {id}; default: record pending_cleanup only")
    p.add_argument("--report", default="race-report.json")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("demo", help="labelled SHIM race against bundled fake-vx")
    p.add_argument("--report", default="race-report.json")
    p.set_defaults(fn=cmd_demo)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
