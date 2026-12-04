#!/usr/bin/env bash
# Preheat SWE-bench Pro SIFs using compute-node-local Apptainer scratch.
set -euo pipefail

MANIFEST="configs/frozen_swe_bench_pro_quick25/v1-20260904/image-request-manifest.json"
INSTANCE_ID="instance_internetarchive__openlibrary-5069b09e5f64428dce59b33455c8bb17fe577070-v8717e18970bcdc4e0d2cea3b1527752b21e74866"
ULHPC_CONFIG="configs/ulhpc_submit.yaml"
REMOTE_DIR="/scratch/users/twang/vibe-coding-planning/runs/swe-bench-pro-preheat-node-tmp-smoke-v1-20260906"
SIF_CACHE="/scratch/users/twang/vibe-coding-planning/shared/sif-cache"
APPTAINER_CACHE="/scratch/users/twang/vibe-coding-planning/operations/swe-bench-pro-python-quick25-v1-20260904/apptainer-cache"
LOCK_FILE="/scratch/users/twang/vibe-coding-planning/shared/sif-cache/.single-writer-preheat.lock"
JOB_NAME="pro-q25-node-tmp-smoke"
WALLTIME="02:00:00"
MEMORY="4G"
CPUS=1
ALL_MISSING=0
SUBMIT=0
WINDOW_REQUESTS=""
LIVE_WINDOW=0
WINDOW=2
RUN_ID=""
MIN_TMP_FREE_GIB=12

usage() {
  cat <<'USAGE'
Usage: bash scripts/hpc_submit_swe_bench_pro_preheat_smoke.sh [options]

Options:
  --instance-id ID       One exact request from the frozen quick25 manifest
  --all-missing          Visit all frozen requests and pull only missing SIFs
  --window-requests TSV  Pro v2 image tag and pinned OCI ref, one tab-separated pair per row
  --live-window-requests TSV  Live image, pinned OCI ref, instance ID, base SHA and node/scratch staging per row
  --run-id ID            Name of a new remote operation directory for windowed preheat
  --window N             Maximum active pulls and transfers (default: 2)
  --min-tmp-free-gib N   Per-node free space required to begin a pull (default: 12)
  --cpus N               Slurm CPUs per element (default: 1)
  --mem SIZE             Slurm memory (default: 4G)
  --time HH:MM:SS        Slurm wall time (default: 02:00:00)
  --submit               Submit to HPC; default is a dry run
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --instance-id) INSTANCE_ID="$2"; shift 2 ;;
    --all-missing) ALL_MISSING=1; shift ;;
    --window-requests|--live-window-requests)
      [[ -z "$WINDOW_REQUESTS" ]] || { echo "ERROR: choose one window request list" >&2; exit 2; }
      if [[ "$1" == --live-window-requests ]]; then LIVE_WINDOW=1; fi
      WINDOW_REQUESTS="$2"; shift 2 ;;
    --run-id) RUN_ID="$2"; shift 2 ;;
    --window) WINDOW="$2"; shift 2 ;;
    --min-tmp-free-gib) MIN_TMP_FREE_GIB="$2"; shift 2 ;;
    --cpus) CPUS="$2"; shift 2 ;;
    --mem) MEMORY="$2"; shift 2 ;;
    --time) WALLTIME="$2"; shift 2 ;;
    --submit) SUBMIT=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "ERROR: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
test -f "$ULHPC_CONFIG" || { echo "ERROR: worktree-local ULHPC config not found" >&2; exit 2; }
[[ "$CPUS" =~ ^[1-9][0-9]*$ ]] || { echo "ERROR: --cpus must be positive" >&2; exit 2; }
WINDOWED=0
WINDOW_SETUP=""

if [[ -n "$WINDOW_REQUESTS" ]]; then
  WINDOWED=1
  [[ "$RUN_ID" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ && "$WINDOW" =~ ^[1-9][0-9]*$ && "$MIN_TMP_FREE_GIB" =~ ^[1-9][0-9]*$ ]] || {
    echo "ERROR: windowed mode requires a safe --run-id and positive window and disk floor" >&2; exit 2;
  }
  REQUEST_COUNT=$(awk -F '\t' -v live="$LIVE_WINDOW" '
    {
      if (live) {
        instance_image = tolower($3)
        sub(/__/, "_1776_", instance_image)
        valid = NF == 5 && $3 ~ /^[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+$/ &&
          $1 == "starryzhang/sweb.eval.x86_64." instance_image &&
          $4 ~ /^[0-9a-f]+$/ && length($4) == 40 && ($5 == "node" || $5 == "scratch")
        pinned_prefix = "docker.io/" $1 "@sha256:"
      } else {
        valid = NF == 2 && $1 ~ /^ghcr\.io\/scaleapi\/swe-bench_pro-v2:instance_[A-Za-z0-9_.-]+$/
        pinned_prefix = "ghcr.io/scaleapi/swe-bench_pro-v2@sha256:"
      }
      if (!valid || index($2, pinned_prefix) != 1 ||
          substr($2, length(pinned_prefix) + 1) !~ /^[0-9a-f]+$/ ||
          length($2) != length(pinned_prefix) + 64 || seen[$1]++) {
        print "ERROR: invalid or duplicate pinned request on line " NR > "/dev/stderr"; exit 2
      }
    }
    END { if (NR == 0) exit 2; print NR }
  ' "$WINDOW_REQUESTS")
  REMOTE_DIR="${SIF_CACHE%/shared/sif-cache}/operations/$RUN_ID"
  OFFICIAL_CACHE="$SIF_CACHE"
  SIF_CACHE='$SHARD_DIR'
  LOCK_FILE='$SHARD_DIR/.lock'
  APPTAINER_CACHE='$NODE_TMP/oci-cache'
  REQUEST_COMMANDS='pull_one "$pinned_image" "$sif_filename" "${case_id:-${official_image##*:}}"'
  WINDOW_SETUP=$(cat <<'WINDOW_WORKER'
umask 077
run_dir=${1:?missing operation directory}
SHARD_DIR=$(mktemp -d "$run_dir/shard-${SLURM_ARRAY_TASK_ID:?}.XXXXXXXX")
row=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$run_dir/requests.tsv")
IFS=$(printf '\t') read -r official_image pinned_image case_id expected_base staging <<< "$row"
test -n "$official_image" && test -n "$pinned_image"
sif_filename=${official_image//\//_}
sif_filename=${sif_filename//:/_}.sif
module load tools/Apptainer
WINDOW_WORKER
)
else
  test -f "$MANIFEST" || { echo "ERROR: frozen manifest not found" >&2; exit 2; }
  OFFICIAL_CACHE="$SIF_CACHE"
  REQUEST_COMMANDS=$(conda run -n mini-swe python -c '
import json
import shlex
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
rows = manifest["requests"] if sys.argv[3] == "1" else [
    row for row in manifest["requests"] if row["instance_id"] == sys.argv[2]
]
if not rows or (sys.argv[3] == "0" and len(rows) != 1):
    raise SystemExit("instance_id must identify exactly one frozen quick25 request")
for row in rows:
    image = row["image_ref"]
    sif = row["sif_filename"]
    if not image.startswith("jefzda/sweap-images:"):
        raise SystemExit("unexpected image ref")
    if not sif.endswith(".sif") or "/" in sif:
        raise SystemExit("unsafe SIF filename")
    print(shlex.join(["pull_one", image, sif, row["instance_id"]]))
' "$MANIFEST" "$INSTANCE_ID" "$ALL_MISSING")
  REQUEST_COUNT=$(printf '%s\n' "$REQUEST_COMMANDS" | wc -l | tr -d ' ')
  FIRST_IMAGE=$(printf '%s\n' "$REQUEST_COMMANDS" | sed -n '1s/^pull_one \([^ ]*\).*/\1/p')

  if [[ "$ALL_MISSING" -eq 1 ]]; then
    REMOTE_DIR="/scratch/users/twang/vibe-coding-planning/runs/swe-bench-pro-preheat-node-tmp-recovery-v1-20260906"
    JOB_NAME="pro-q25-node-tmp-recovery"
  fi
fi

REMOTE_SCRIPT=$(cat <<EOF
set -euo pipefail
$WINDOW_SETUP
echo "[pro-preheat-smoke] started_at=\$(date --iso-8601=seconds) host=\$(hostname) job_id=\${SLURM_JOB_ID}"
if [[ "$LIVE_WINDOW" -eq 1 && "\${staging:-}" == scratch ]]; then
  NODE_TMP=\$(mktemp -d "\$SHARD_DIR/vibe-pro-preheat-\${SLURM_JOB_ID}.XXXXXXXX")
else
  NODE_TMP=\$(mktemp -d "/tmp/vibe-pro-preheat-\${SLURM_JOB_ID}.XXXXXXXX")
fi
PARTIAL_SIF=""
cleanup() {
  rm -rf "\$NODE_TMP"
  if [[ -n "\$PARTIAL_SIF" ]]; then rm -f "\$PARTIAL_SIF"; fi
}
trap cleanup EXIT
mkdir -p "\$NODE_TMP" "$SIF_CACHE" "$APPTAINER_CACHE"
chmod 700 "\$NODE_TMP"
export APPTAINER_TMPDIR="\$NODE_TMP"
export APPTAINER_CACHEDIR="$APPTAINER_CACHE"
if [[ "$WINDOWED" -eq 1 ]]; then
  export APPTAINER_CONFIGDIR="\$NODE_TMP/anonymous-config"
  mkdir "\$APPTAINER_CONFIGDIR"
  test "\$(stat -c %d "$SIF_CACHE")" = "\$(stat -c %d "$OFFICIAL_CACHE")"
  while (( \$(df -Pk "\$NODE_TMP" | awk 'NR == 2 { print \$4 }') < $MIN_TMP_FREE_GIB * 1024 * 1024 )); do
    echo '[pro-preheat-smoke] waiting for node-local free space'
    sleep 15
  done
fi
echo "[pro-preheat-smoke] node_tmp=\$NODE_TMP"
df -h "\$NODE_TMP"
df -i "\$NODE_TMP"
exec 9>"$LOCK_FILE"
flock -n 9 || { echo "[pro-preheat-smoke] single-writer lock busy" >&2; exit 75; }
cached=0
pulled=0
failures=0
pull_one() {
  image_ref="\$1"
  sif_name="\$2"
  instance_id="\$3"
  final_sif="$SIF_CACHE/\$sif_name"
  PARTIAL_SIF="$SIF_CACHE/.\$sif_name.partial.\${SLURM_JOB_ID}"
  if [[ -f "\$final_sif" ]]; then
    apptainer inspect "\$final_sif" >/dev/null
    cached=\$((cached + 1))
    echo "[pro-preheat-smoke] cached instance_id=\$instance_id bytes=\$(stat -c %s "\$final_sif")"
    return
  fi
  pull_sif="\$PARTIAL_SIF"
  if [[ "$WINDOWED" -eq 1 ]]; then pull_sif="\$NODE_TMP/image.sif"; fi
  echo "[pro-preheat-smoke] pulling epoch=\$(date +%s.%N) instance_id=\$instance_id image=\$image_ref"
  if ! apptainer pull "\$pull_sif" "docker://\$image_ref"; then
    failures=\$((failures + 1))
    echo "[pro-preheat-smoke] failed instance_id=\$instance_id" >&2
    rm -f "\$PARTIAL_SIF"
    find "\$NODE_TMP" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
    PARTIAL_SIF=""
    return
  fi
  if [[ "$WINDOWED" -eq 1 ]]; then
    source_ref=\$(apptainer inspect --json "\$pull_sif" | jq -er '.data.attributes.labels["org.label-schema.usage.singularity.deffile.from"]')
    source_image=\${source_ref#docker://}
    if [[ "$LIVE_WINDOW" -eq 1 ]]; then
      source_image=\${source_image#docker.io/}
      source_image=\${source_image#index.docker.io/}
      test "\$source_image" = "\${image_ref#docker.io/}"
      repository_receipt=\$(apptainer exec --cleanenv --containall "\$pull_sif" sh -ec '
        repo=/testbed
        if [ ! -e "\$repo/.git" ]; then
          matches=\$(find "\$repo" -mindepth 2 -maxdepth 2 -name .git)
          [ -n "\$matches" ] && [ "\$(printf "%s\\n" "\$matches" | wc -l)" -eq 1 ]
          repo=\${matches%/.git}
        fi
        hash=\$(git -c "safe.directory=\$repo" -C "\$repo" rev-parse --verify HEAD)
        printf "%s\\t%s\\n" "\$hash" "\$repo"
      ')
      IFS=\$'\t' read -r actual_base repository_path <<< "\$repository_receipt"
      if [[ "\$actual_base" != "\$expected_base" ]]; then
        echo "[sif-preheat] base mismatch instance_id=\$instance_id expected=\$expected_base actual=\$actual_base" >&2
        return 1
      fi
      echo "[sif-preheat] base_verified instance_id=\$instance_id commit=\$actual_base repository=\$repository_path"
    else
      test "\$source_image" = "\$image_ref"
    fi
    local_hash=\$(sha256sum "\$pull_sif" | awk '{print \$1}')
    echo "[pro-preheat-smoke] transfer_started epoch=\$(date +%s.%N) instance_id=\$instance_id"
    if [[ "$LIVE_WINDOW" -eq 1 && "\${staging:-}" == scratch ]]; then
      mv -- "\$pull_sif" "\$PARTIAL_SIF"
    else
      cp -- "\$pull_sif" "\$PARTIAL_SIF"
    fi
    stage_hash=\$(sha256sum "\$PARTIAL_SIF" | awk '{print \$1}')
    test "\$local_hash" = "\$stage_hash"
    rm -f -- "\$pull_sif"
    echo "[pro-preheat-smoke] transfer_verified epoch=\$(date +%s.%N) instance_id=\$instance_id"
  else
    apptainer inspect "\$PARTIAL_SIF" >/dev/null
    stage_hash=\$(sha256sum "\$PARTIAL_SIF" | awk '{print \$1}')
  fi
  echo "[pro-preheat-smoke] sif_sha256=\$stage_hash instance_id=\$instance_id"
  echo "[pro-preheat-smoke] sif_bytes=\$(stat -c %s "\$PARTIAL_SIF") instance_id=\$instance_id"
  mv "\$PARTIAL_SIF" "\$final_sif"
  PARTIAL_SIF=""
  if [[ "$WINDOWED" -eq 1 ]]; then
    (
      flock -x 8
      flock -x 7
      published="$OFFICIAL_CACHE/\$sif_name"
      test ! -e "\$published" || { echo "ERROR: SIF already exists at \$published" >&2; exit 1; }
      jq -n --arg requested "\$official_image" --arg source "\$source_ref" --arg digest "\${image_ref##*@}" \\
        --arg hash "\$stage_hash" --arg path "\$published" --arg job_id "\$SLURM_JOB_ID" \\
        --arg base "\${expected_base:-}" --arg instance "\$instance_id" --arg repository "\${repository_path:-}" \\
        --argjson bytes "\$(stat -c %s "\$final_sif")" --arg time "\$(date -u --iso-8601=seconds)" \\
        '{status:"pulled",provenance_strength:"pull_attested",digest_observation:"digest_pinned_at_pull",requested_ref:\$requested,source_ref:\$source,oci_digest:\$digest,sif_sha256:\$hash,sif_path:\$path,sif_bytes:\$bytes,slurm_job_id:\$job_id,recorded_at:\$time} |
         if \$base == "" then . else . + {instance_id:\$instance,repository_path:\$repository,base_commit:\$base,base_commit_verified:true} end' > "\$SHARD_DIR/accepted.json.tmp"
      mv -T -n -- "\$final_sif" "\$published"
      test ! -e "\$final_sif"
      mv -T -- "\$SHARD_DIR/accepted.json.tmp" "\$SHARD_DIR/accepted.json"
      echo "[pro-preheat-smoke] published epoch=\$(date +%s.%N) instance_id=\$instance_id"
    ) 8<>"$OFFICIAL_CACHE/.preheat.lock" 7<>"$OFFICIAL_CACHE/.single-writer-preheat.lock"
  fi
  pulled=\$((pulled + 1))
}
$REQUEST_COMMANDS
echo "[pro-preheat-smoke] summary cached=\$cached pulled=\$pulled failed=\$failures requested=$([[ "$WINDOWED" -eq 1 ]] && echo 1 || echo "$REQUEST_COUNT")"
echo "[pro-preheat-smoke] completed_at=\$(date --iso-8601=seconds)"
if [[ "\$failures" -ne 0 ]]; then exit 1; fi
EOF
)

if [[ "$WINDOWED" -eq 1 ]]; then
  JOB_NAME=pro-v2-sif-window
  if [[ "$LIVE_WINDOW" -eq 1 ]]; then JOB_NAME=live-multilang-sif; fi
  array="0-$((REQUEST_COUNT - 1))%$WINDOW"
  echo "[pro-preheat-smoke] array=$array requests=$REQUEST_COUNT resources=${CPUS}cpu/$MEMORY/$WALLTIME"
  if [[ "$SUBMIT" -eq 0 ]]; then
    printf '%s\n' "$REMOTE_SCRIPT"
    exit 0
  fi
  ssh_settings=$(conda run -n mini-swe python -c '
from pathlib import Path
import sys
from scripts.tools.login_apptainer_sif_preheat import _ssh_config
print(*_ssh_config(Path(sys.argv[1])), sep="\t")
' "$ULHPC_CONFIG")
  IFS=$'\t' read -r ssh_target ssh_port ssh_key <<< "$ssh_settings"
  ssh_cmd=(ssh -o BatchMode=yes -p "$ssh_port")
  if [[ -n "$ssh_key" ]]; then ssh_cmd+=(-i "${ssh_key/#\~/$HOME}"); fi
  stage=$(mktemp -d)
  trap 'rm -rf -- "$stage"' EXIT
  printf '#!/bin/bash -l\n%s\n' "$REMOTE_SCRIPT" > "$stage/run.sbatch"
  bash -n "$stage/run.sbatch"
  cp -- "$WINDOW_REQUESTS" "$stage/requests.tsv"
  remote_submit=$(cat <<'SUBMIT_ARRAY'
set -euo pipefail
umask 077
run_dir=$1
mkdir -m 700 "$run_dir"
tar -xf - -C "$run_dir"
touch "$run_dir/.vibe-private-artifacts"
args=(--job-name="$6" --partition=batch --nodes=1 --ntasks=1
      --array="$2" --cpus-per-task="$3" --mem="$4" --time="$5"
      --output="$run_dir/slurm-%A_%a.log" "$run_dir/run.sbatch" "$run_dir")
sbatch --test-only "${args[@]}" >&2
job=$(sbatch --parsable "${args[@]}")
printf '%s\n' "$job" > "$run_dir/JOB_ID"
printf 'array_job=%s remote_dir=%s\n' "$job" "$run_dir"
SUBMIT_ARRAY
)
  printf -v transport 'bash -c %q bash %q %q %q %q %q %q' "$remote_submit" "$REMOTE_DIR" "$array" "$CPUS" "$MEMORY" "$WALLTIME" "$JOB_NAME"
  tar -C "$stage" -cf - run.sbatch requests.tsv | "${ssh_cmd[@]}" "$ssh_target" "$transport"
  exit 0
fi

EMPTY_PROJECT="$REPO_ROOT/.tmp_hpc_smoke/pro-preheat-empty-project"
mkdir -p "$EMPTY_PROJECT"
ULHPC_CMD=(
  ulhpc-submit
  --submit-only
  --json
  --config "$ULHPC_CONFIG"
  --local-dir "$EMPTY_PROJECT"
  --no-sync
  --remote-dir "$REMOTE_DIR"
  --job-name "$JOB_NAME"
  --partition batch
  --nodes 1
  --ntasks 1
  --cpus "$CPUS"
  --mem "$MEMORY"
  --time "$WALLTIME"
  --gpus 0
  --module tools/Apptainer
  --python python3
  --no-conda
  --apptainer-cache-dir "$APPTAINER_CACHE"
  --apptainer-sif-cache-dir "$SIF_CACHE"
)
if [[ "$SUBMIT" -eq 0 ]]; then
  ULHPC_CMD+=(--dry-run)
fi
ULHPC_CMD+=(-- bash -c "$REMOTE_SCRIPT")

echo "[pro-preheat-smoke] mode=$([[ "$SUBMIT" -eq 1 ]] && echo submit || echo dry-run)"
echo "[pro-preheat-smoke] selection=$([[ "$ALL_MISSING" -eq 1 ]] && echo all-missing || echo "$INSTANCE_ID")"
echo "[pro-preheat-smoke] request_count=$REQUEST_COUNT first_image=$FIRST_IMAGE"
echo "[pro-preheat-smoke] resources=${CPUS}cpu/$MEMORY/$WALLTIME"
exec "${ULHPC_CMD[@]}"
