#!/usr/bin/env bash
# ForkRace LIVE proof on a single-node Virtax cluster (e.g. GitHub-hosted
# Ubuntu 26.04 runner, which exposes /dev/kvm). Honest: every step logs to
# live-proof/ ; if any gate fails the script stops and says which.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p live-proof
log() { echo "[live-race] $*" | tee -a live-proof/live.log; }

log "host: $(uname -a)"
log "os: $(. /etc/os-release; echo "$PRETTY_NAME")"
ls -l /dev/kvm | tee -a live-proof/live.log
sudo chmod 666 /dev/kvm || true
./forkrace.py doctor | tee live-proof/doctor.txt || true
grep -q "Verdict: READY" live-proof/doctor.txt || { log "NOT-READY host, stopping (no fake live claim)"; exit 2; }

# Install vx + virtax-install from official release installers.
curl -fsSL https://storage.googleapis.com/virtax-releases/install-vx.sh | sh
curl -fsSL https://storage.googleapis.com/virtax-releases/install-virtax-install.sh | sh
export PATH="$HOME/.local/bin:$PWD:$PATH"
vx --version 2>&1 | tee -a live-proof/live.log || true

# Single-node cluster on this host over SSH to itself.
sudo systemctl start ssh || sudo service ssh start || true
mkdir -p ~/.ssh && chmod 700 ~/.ssh
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519 -q
cat ~/.ssh/id_ed25519.pub >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys
ssh-keyscan -H 127.0.0.1 >> ~/.ssh/known_hosts 2>/dev/null || true

IFACE=$(ip route show default | awk '{print $5; exit}')
ADDR=$(ip -br -4 addr show "$IFACE" | awk '{print $3}' | cut -d/ -f1)
log "iface=$IFACE addr=$ADDR user=$USER"
./virtax-install init --example single-node
# Fill the five documented values for this host.
sed -i "s|ssh = .*|ssh = \"$USER@127.0.0.1\"|" cluster.toml
sed -i "s|at = .*|at = \"$ADDR\"|" cluster.toml
sed -i "s|blocks = .*|blocks = [\"$ADDR/32\"]|g" cluster.toml
sed -i "s|addresses = .*|addresses = [\"$ADDR\"]|" cluster.toml
sed -i "s|outside = .*|outside = \"$IFACE\"|" cluster.toml
# Runner disk is small: shrink pool, keep >20GiB free for worker reserve.
sed -i 's|size = "64GiB"|size = "24GiB"|' cluster.toml || true
df -h . | tee -a live-proof/live.log
./virtax-install up cluster.toml --dry-run | tee live-proof/dry-run.txt
./virtax-install up cluster.toml | tee live-proof/up.txt

# Connect vx with operator key made by up (state dir beside cluster.toml).
KEY=$(grep -RhoE '[A-Za-z0-9._-]{24,}' .virtax-state 2>/dev/null | head -1 || true)
export VIRTAX_API="$ADDR"
[ -n "$KEY" ] && export VIRTAX_API_KEY="$KEY"
vx node list | tee live-proof/nodes.txt

# Base machine from busybox, then race strategies from one captured point.
NET=$(vx network create --name forkrace-net | grep -oE 'net_[A-Za-z0-9]+' | head -1)
DSK=$(vx disk from-image docker.io/library/busybox:1.37 --name forkrace-boot | grep -oE 'dsk_[A-Za-z0-9]+' | head -1)
vx disk wait "$DSK"
MCH=$(vx machine create "$DSK" --name forkrace-base --cpus 1 --memory 512M --net "eth0=$NET" -- sh -c 'sleep 3600' | grep -oE 'mch_[A-Za-z0-9]+' | head -1)
sleep 5
vx machine exec "$MCH" -- hostname | tee live-proof/base-exec.txt
log "net=$NET dsk=$DSK mch=$MCH"

cat > live-proof/strategies.live.json <<JSON
{"base_machine":"$MCH","disk":"$DSK","network":"$NET","timeout_seconds":120,
 "strategies":[
  {"name":"cautious","command":"sh -c 'sleep 2; echo score=41'","score_regex":"score=([0-9.]+)"},
  {"name":"balanced","command":"sh -c 'sleep 1; echo score=67'","score_regex":"score=([0-9.]+)"},
  {"name":"aggressive","command":"sh -c 'echo score=99; exit 3'","score_regex":"score=([0-9.]+)"}]}
JSON
./forkrace.py run --strategies live-proof/strategies.live.json --yes \
  --report live-proof/race-report.live.json | tee live-proof/race.txt
log "LIVE race done"; cat live-proof/race-report.live.json
