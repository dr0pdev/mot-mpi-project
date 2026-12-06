#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f "hostfile" ]]; then
  echo "ERROR: 'hostfile' not found. Copy hostfile.example to hostfile and fill in your 3 Tailscale IPs."
  exit 1
fi

NP="${NP:-3}"
DISPLAY_ARGS=()
if [[ -n "${DISPLAY:-}" ]]; then
  DISPLAY_ARGS=(-x DISPLAY)
fi

if ip link show tailscale0 >/dev/null 2>&1; then
  NET_ARGS=(-mca btl_tcp_if_include tailscale0 --prtemca oob_tcp_if_include tailscale0)
else
  NET_ARGS=(-mca btl_tcp_if_include 100.64.0.0/10 -mca oob_tcp_if_include 100.64.0.0/10)
fi

exec mpirun \
  --hostfile hostfile \
  -np "${NP}" \
  --wdir "$(pwd)" \
  "${NET_ARGS[@]}" \
  "${DISPLAY_ARGS[@]}" \
  python3 app.py "$@"
