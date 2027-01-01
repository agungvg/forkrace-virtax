# ForkRace — submission draft (Virtax hackathon)

> STATUS 26 Dec 2026 (parent context): SUBMITTED + Discord post published.
> Do not resubmit/repost. Demo is labelled SIMULATION; `doctor` NOT-READY
> (no KVM) is disclosed honestly — no live Virtax run claimed.
>
> - Deadline: **2 Jan 2027, 23:59 CET**
> - Prizes: **$10,000 / $3,000 / $2,000**
> - Requirements: public repo + README + demo video ≤ 3 min

## Project name

ForkRace

## Tagline

Stop guessing. Race the forks — capture one Virtax point, fork N identical
machines, race strategies, keep the winner.

## Description (paste-ready)

ForkRace turns Virtax points into a fair race. It captures a point from a
base machine once (`vx machine capture` → `pnt_`), waits for it
(`vx point wait`), then forks one machine per strategy (`vx disk copy` +
`vx machine create --point … --net eth0=…`), execs each strategy
(`vx machine exec`), scores the results (exit 0 first, then extracted score,
then faster), keeps the winner, and records the losers for cleanup in
`race-report.json`.

It ships as a stdlib-only Python CLI with four subcommands: `doctor` (real
host checks — kernel ≥ 6.17, /dev/kvm, glibc ≥ 2.34, arch, vmx/svm, RAM,
disk — with READY/NOT-READY verdict and remediation), `plan` (dry-run,
prints the exact documented vx commands), `run` (real execution via a `vx`
binary, refuses without `--yes`), and `demo` (same engine against a bundled
fake-vx shim, labelled SHIM). Guardrails: max 8 forks, 600s timeout cap,
winner must exit 0, cleanup on failure, no invented vx commands.

A playable web simulation (single-file, mobile-first, labelled SIMULATION)
lets anyone pick strategies, race the forks, download a share card, and flip
an interactive doctor checklist.

Honest status: the build VM has kernel 7.0 but no /dev/kvm, so `doctor`
reports NOT-READY and no live cluster was faked. The engine is proven
end-to-end against the shim (30 unit tests passing); the live path is the
same code on a READY host with a real `vx` binary.

## Links (fill in at publish time)

- Public repo: https://github.com/agungvg/forkrace-virtax
- Live demo (simulation): https://agungvg.github.io/forkrace-virtax/
- Demo video (≤ 3 min): `demo.mp4` in repo (52s, SIMULATION/SHIM labelled)
- Web simulation: `web/index.html` in repo (host anywhere static, optional)

## What to check before submitting

- [ ] Repo is public; README renders (logo, thumbnail, mermaid, evidence table)
- [ ] `python3 -m unittest discover -s tests` → 30 tests OK from a clean clone
- [ ] `./forkrace.py demo` runs from a clean clone (fake-vx is executable)
- [ ] Video ≤ 3:00, labels SIMULATION/SHIM visible, thumbnail set
- [ ] No secrets in repo (grep clean — see POC-REPORT / commit notes)
- [ ] Submit before 2 Jan 2027 23:59 CET

## Author

Agung Premana (Lyso) — GitHub @agungvg
