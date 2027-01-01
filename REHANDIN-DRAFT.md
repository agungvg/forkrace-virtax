# ForkRace re-hand-in draft (needs Lyso tap, deadline 2 Jan 23:59 CET)

Update since first hand-in: LIVE Virtax race now PROVEN, no longer
simulation-only evidence.

- Repo: https://github.com/agungvg/forkrace-virtax
- Live demo (simulation, labelled): https://agungvg.github.io/forkrace-virtax/
- Live proof run: https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655
  Single-node Virtax 0.1.27 on GitHub-hosted Ubuntu 26.04 (KVM, kernel 7.0):
  point captured once, 3 forks exec'd live, balanced score 67 wins,
  aggressive score 99 exit 3 correctly loses. Artifact has logs +
  race-report.live.json. Reproduce via .github/workflows/live-kvm.yml.
- Tests: 30/30 unit + CI test job green.
- Demo video: demo.mp4 in repo (48s, 1920×1080, live-proof scenes:
  timing tower balanced 67 kept, aggressive 99 exit 3 void, point ID).
- Web: premium timing-tower redesign (dark graphite/champagne, left rail
  Timing/Live proof/Engine, mobile tab bar) — simulation labelled.

Discord #virtax-hackathon follow-up (post on Lyso tap):
"Update: ForkRace now has a live Virtax race proof — single-node cluster
on a GitHub Actions KVM runner, point forked 3 ways, winner balanced 67,
crashed 99 loses. Run + artifact: https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655"
