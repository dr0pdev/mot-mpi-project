#!/usr/bin/env bash
set -euo pipefail

OUT_ZIP="${1:-submission.zip}"
rm -f "${OUT_ZIP}"

zip -r "${OUT_ZIP}" \
  import_data.py \
  app.py \
  benchmarks.py \
  requirements.txt \
  hostfile.example \
  run_cluster.sh \
  setup_ubuntu_node.sh \
  package_submission.sh \
  REMOTE_CLUSTER_SETUP.md \
  video_link.txt \
  src/ \
  tests/ \
  scripts/ \
  screenshots/ \
  report/ \
  presentation/ \
  -x "*.csv" "*.zip" "*.db" "*.db-wal" "*.db-shm" "*.pkl" "*__pycache__*" "*.pyc" "*.DS_Store"

echo ""
echo "=== Verifying Submission Zip Contents ==="
unzip -l "${OUT_ZIP}"
echo ""
ls -lh "${OUT_ZIP}"
echo "Confirming ZERO .csv or .db files are inside ${OUT_ZIP}:"
if unzip -l "${OUT_ZIP}" | grep -E '\.(csv|db|db-wal|db-shm)$'; then
  echo "ERROR: Prohibited data/database files found in zip!"
  exit 1
else
  echo "CLEAN! No CSV or DB files included."
fi
