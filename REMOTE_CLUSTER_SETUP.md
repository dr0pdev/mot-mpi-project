# Remote 3-Home Mixed OS (macOS + Windows) MPI Cluster Setup Guide

Because your team has **3 people in 3 different homes** on **mixed macOS + Windows**, this guide uses **Tailscale** (encrypted virtual LAN) + **Ubuntu 24.04 on all 3 nodes** (WSL2 on Windows, Parallels/UTM VM on macOS) so every node runs the **exact same OpenMPI 4.1.6 & `mpi4py` ABI** with zero NAT/port-forwarding headaches.

---

## Step 1: Create Your Shared Tailscale Network (All 3 Homes — 5 mins)
1. One teammate creates a free **Tailscale** account (supports up to 3 users & 100 devices) and invites the other 2 teammates (or all 3 sign in to a shared project Tailnet).
2. Install Tailscale:
   - **Windows teammates:** Install Tailscale on Windows **and/or** inside WSL2 Ubuntu. (If using WSL2 mirrored networking below, Tailscale on Windows works transparently across WSL2!)
   - **macOS teammate:** Install Tailscale inside your Ubuntu 24.04 Parallels VM (`curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up`).
3. Verify all 3 nodes see each other:
   ```bash
   tailscale status
   ```
   Write down the three `100.x.y.z` IPs:
   - Node 0 (Coordinator): e.g. `100.64.0.1`
   - Node 1 (Worker 1): e.g. `100.64.0.2`
   - Node 2 (Worker 2): e.g. `100.64.0.3`

---

## Step 2: Uniform Ubuntu 24.04 Environment (Mixed OS Fix)

### Windows Teammates (WSL2 Ubuntu 24.04 + Mirrored Networking)
1. In Windows PowerShell (Admin):
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
2. Create/edit `C:\Users\<YourName>\.wslconfig` so WSL2 shares Windows' Tailscale IP directly:
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
3. Restart WSL2 (`wsl --shutdown`), open Ubuntu 24.04, and run:
   ```bash
   git clone <YOUR_GITHUB_REPO_URL> ~/mot-mpi-project
   cd ~/mot-mpi-project
   chmod +x setup_ubuntu_node.sh run_cluster.sh package_submission.sh
   ./setup_ubuntu_node.sh
   ```
   *(If SSH port 22 collides with Windows OpenSSH, change `Port 2222` in `/etc/ssh/sshd_config` inside WSL2 and set `Host * Port 2222` in `~/.ssh/config`.)*

### macOS Teammate (Parallels Desktop Ubuntu 24.04 VM)
1. Open **Parallels Desktop** → Create New → **Download Ubuntu Linux (24.04)** (takes ~5 mins).
2. Inside the Ubuntu VM terminal:
   ```bash
   git clone <YOUR_GITHUB_REPO_URL> ~/mot-mpi-project
   cd ~/mot-mpi-project
   chmod +x setup_ubuntu_node.sh run_cluster.sh package_submission.sh
   ./setup_ubuntu_node.sh
   ```
3. *(Optional Bonus UI Trick)*: You can either run the Tkinter GUI directly inside Parallels Ubuntu Desktop (`./run_cluster.sh`), OR start the Coordinator bridge inside Parallels (`NP=3 ./run_cluster.sh --server --port 5055`) and open the native macOS Tkinter GUI with `python3 app.py --connect 127.0.0.1:5055`!

---

## Step 3: Passwordless SSH Between Coordinator (Rank 0) and Workers (Ranks 1 & 2)
On **Coordinator (Rank 0)** only:
```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub
```
Send that one-line public key to Members B & C on Discord. Both Workers run:
```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo "<PASTE_RANK0_PUBLIC_KEY>" >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```
Test from Rank 0:
```bash
ssh 100.64.0.2 hostname
ssh 100.64.0.3 hostname
```

---

## Step 4: Configure `hostfile` & Verify Cross-Home MPI
On **Coordinator (Rank 0)** inside `~/mot-mpi-project`:
```bash
cp hostfile.example hostfile
nano hostfile   # Put Rank 0, Rank 1, Rank 2 Tailscale IPs
```
Run the 3-home MPI sanity test:
```bash
mpirun --hostfile hostfile -np 3 \
  -mca btl_tcp_if_include 100.64.0.0/10 \
  -mca oob_tcp_if_include 100.64.0.0/10 \
  hostname
```
You should immediately see **all 3 distinct hostnames** from the 3 separate homes!

---

## Step 5: Download Dataset & Run Parallel Sharded Import
Each teammate downloads **MOT Testing Data Results (2021)** (NOT the failure item zip) from `data.gov.uk` and unzips the CSVs into `~/mot-mpi-project/data/`.

1. **Quick Dev Test (100k rows/file):**
   ```bash
   mpirun --hostfile hostfile -np 3 \
     -mca btl_tcp_if_include 100.64.0.0/10 \
     -mca oob_tcp_if_include 100.64.0.0/10 \
     python3 import_data.py --dev
   ```
2. **Full-Data Import (for Final Screenshots & +2 ABS Cluster Bonus):**
   ```bash
   mpirun --hostfile hostfile -np 3 \
     -mca btl_tcp_if_include 100.64.0.0/10 \
     -mca oob_tcp_if_include 100.64.0.0/10 \
     python3 import_data.py --all
   ```
   *(Or use default `--limit 1000000` for the 1,000,000 rows/file baseline, then `--all` for the full-data screenshots.)*

---

## Step 6: Launch Distributed Tkinter GUI Across All 3 Homes
On Coordinator (Rank 0):
```bash
./run_cluster.sh
```
1. Check **Tab 3 (Cluster Status)** to verify all 3 ranks, hostnames, Tailscale IPs, and shard counts are online.
2. Run **1-node vs 2-node vs 3-node benchmarks** for the report:
   ```bash
   mpirun --hostfile hostfile -np 1 python3 benchmarks.py
   mpirun --hostfile hostfile -np 2 -mca btl_tcp_if_include 100.64.0.0/10 -mca oob_tcp_if_include 100.64.0.0/10 python3 benchmarks.py
   mpirun --hostfile hostfile -np 3 -mca btl_tcp_if_include 100.64.0.0/10 -mca oob_tcp_if_include 100.64.0.0/10 python3 benchmarks.py
   ```
3. Use the **Required Spec Query Presets** in Tab 1 and **Required Spec Reports** in Tab 2 to capture all **9 full-data screenshots** into `screenshots/`.

---

## Step 7: Package Final Submission (`.zip`)
```bash
./package_submission.sh submission.zip
```
Verify the output shows **CLEAN! No CSV or DB files included** and total size is just a few MB.
