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

exec mpirun \
  --hostfile hostfile \
  -np "${NP}" \
  -mca btl_tcp_if_include 100.64.0.0/10 \
  -mca oob_tcp_if_include 100.64.0.0/10 \
  "${DISPLAY_ARGS[@]}" \
  python3 app.py "$@"
