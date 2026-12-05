#!/usr/bin/env bash
set -euo pipefail

echo "=== Installing Ubuntu 24.04 MPI + Python + Tkinter + SSH dependencies ==="
sudo apt-get update
sudo apt-get install -y \
  openmpi-bin \
  libopenmpi-dev \
  python3-mpi4py \
  python3-matplotlib \
  python3-tk \
  openssh-server \
  curl \
  unzip

sudo systemctl enable --now ssh || sudo service ssh start

echo ""
echo "=== Node Versions ==="
mpirun --version | head -n 1
python3 --version
python3 -c "import mpi4py, matplotlib, tkinter, sqlite3; print('All Python modules OK!')"

echo ""
echo "Next steps:"
echo "1. Install Tailscale if not yet installed: curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up"
echo "2. Check your Tailscale IP with: tailscale ip -4"
echo "3. Clone/place this repo at ~/mot-mpi-project so all 3 nodes share identical relative paths."
