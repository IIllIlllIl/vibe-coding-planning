#!/usr/bin/env bash
# Advance one independent SWE-Verified PCE controller slice through ulhpc-submit.
# Default mode is dry-run. This entry point does not call GEPA or Online code.
set -euo pipefail

SUBMIT=0
CONFIG=""
JOB_NAME="swe-verified-pce-controller"
PARTITION="batch"
TIME_LIMIT="00:10:00"
CPUS="1"
MEM="4G"
REMOTE_DIR="~/hpc_runs/vibe-swe-verified-pce"
REMOTE_DATASET_DIR="~/hpc_datasets/vibe-coding-planning"
REMOTE_RUN_DIR="~/hpc_run_state/vibe-coding-planning"
REMOTE_ENV_FILE=""
REMOTE_APPTAINER_CACHE_DIR=""
REMOTE_APPTAINER_TMP_DIR=""
REMOTE_APPTAINER_SIF_CACHE_DIR=""
ULHPC_CONFIG=""
REQUIRE_CLEAN=0
EXPECTED_MODE="${VIBE_PCE_CONFIG_MODE:-}"
RUNNER_SCRIPT="${VIBE_PCE_RUNNER_SCRIPT:-scripts/run_swe_verified_pce_hpc.py}"
# Historical wrappers with their own controller retain their mode assertion.
if [[ -z "$EXPECTED_MODE" && -n "${VIBE_PCE_RUNNER_SCRIPT:-}" ]]; then
  EXPECTED_MODE=swe_verified_pce
fi
SUBMIT_LABEL="${VIBE_PCE_SUBMIT_LABEL:-swe-verified-pce-submit}"
EVALUATOR_REPAIR_ID=""
EVALUATOR_REPAIR_INSTANCES=()

usage() {
  cat <<'USAGE'
Usage:
  bash scripts/hpc_submit_swe_verified_pce.sh --config PATH [options]

Required:
  --config PATH             repository Safe PCE config; its mode selects the dataset

Options:
  --job-name NAME           controller job name
  --time HH:MM:SS           controller slice walltime (default: 00:10:00)
  --remote-dir DIR          remote synced project directory
  --require-clean-worktree  reject an uncommitted source/config identity
  --evaluator-repair-id ID  replay only Evaluate from preserved Plan/Code
  --evaluator-repair-instance ID
                            select one replay case; may be repeated
  --submit                  submit; default is ulhpc-submit dry-run
  --dry-run                 explicitly retain dry-run mode

The worker resources and hard walltime come from the PCE config. Re-run
this same command with the same config to collect or selectively retry the
fingerprinted task batch after the first controller yields.
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config) CONFIG="$2"; shift 2 ;;
    --job-name) JOB_NAME="$2"; shift 2 ;;
    --partition) PARTITION="$2"; shift 2 ;;
    --time) TIME_LIMIT="$2"; shift 2 ;;
    --remote-dir) REMOTE_DIR="$2"; shift 2 ;;
    --remote-dataset-dir) REMOTE_DATASET_DIR="$2"; shift 2 ;;
    --remote-run-dir) REMOTE_RUN_DIR="$2"; shift 2 ;;
    --remote-env-file) REMOTE_ENV_FILE="$2"; shift 2 ;;
    --remote-apptainer-cache-dir) REMOTE_APPTAINER_CACHE_DIR="$2"; shift 2 ;;
    --remote-apptainer-tmp-dir) REMOTE_APPTAINER_TMP_DIR="$2"; shift 2 ;;
    --remote-apptainer-sif-cache-dir) REMOTE_APPTAINER_SIF_CACHE_DIR="$2"; shift 2 ;;
    --ulhpc-config) ULHPC_CONFIG="$2"; shift 2 ;;
    --require-clean-worktree) REQUIRE_CLEAN=1; shift ;;
    --evaluator-repair-id) EVALUATOR_REPAIR_ID="$2"; shift 2 ;;
    --evaluator-repair-instance) EVALUATOR_REPAIR_INSTANCES+=("$2"); shift 2 ;;
    --submit) SUBMIT=1; shift ;;
    --dry-run) SUBMIT=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "ERROR: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -n "$EVALUATOR_REPAIR_ID" ]]; then
  [[ "$EVALUATOR_REPAIR_ID" =~ ^[A-Za-z0-9_.-]+$ ]] || {
    echo "ERROR: invalid evaluator repair ID" >&2; exit 2;
  }
  if [[ ${#EVALUATOR_REPAIR_INSTANCES[@]} -eq 0 ]]; then
    echo "ERROR: evaluator repair requires at least one selected instance" >&2
    exit 2
  fi
  for INSTANCE_ID in "${EVALUATOR_REPAIR_INSTANCES[@]}"; do
    [[ "$INSTANCE_ID" =~ ^[A-Za-z0-9_.-]+$ ]] || {
      echo "ERROR: invalid evaluator repair instance: $INSTANCE_ID" >&2; exit 2;
    }
  done
elif [[ ${#EVALUATOR_REPAIR_INSTANCES[@]} -ne 0 ]]; then
  echo "ERROR: evaluator repair instances require --evaluator-repair-id" >&2
  exit 2
fi

REPO_ROOT="$(
  conda run --no-capture-output -n mini-swe python - "${BASH_SOURCE[0]}" <<'PY'
import sys
from pathlib import Path

print(Path(sys.argv[1]).resolve().parents[1])
PY
)"
if [[ -z "$CONFIG" ]]; then
  echo "ERROR: --config is required" >&2
  exit 2
fi
CONFIG_ABS="$(
  conda run --no-capture-output -n mini-swe python - "$REPO_ROOT" "$CONFIG" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
config = Path(sys.argv[2])
print((config if config.is_absolute() else root / config).resolve())
PY
)"
if [[ ! -f "$CONFIG_ABS" ]]; then
  echo "ERROR: config not found: $CONFIG" >&2
  exit 2
fi
if [[ $REQUIRE_CLEAN -eq 1 ]] && [[ -n "$(git -C "$REPO_ROOT" status --porcelain)" ]]; then
  echo "ERROR: --require-clean-worktree requires a clean Git worktree" >&2
  exit 2
fi
LOCAL_GIT_HEAD="$(git -C "$REPO_ROOT" rev-parse HEAD)"
if [[ -z "$ULHPC_CONFIG" ]]; then
  ULHPC_CONFIG="$REPO_ROOT/configs/ulhpc_submit.yaml"
fi

VALUES="$(conda run --no-capture-output -n mini-swe python - "$REPO_ROOT" "$CONFIG_ABS" "$EXPECTED_MODE" "$RUNNER_SCRIPT" <<'PY'
import os
import sys
from pathlib import Path
import yaml

repo_root, path = map(Path, sys.argv[1:3])
expected_mode, runner = sys.argv[3:]
sys.path.insert(0, str(repo_root))
from src.agents.runtime import credential_envs
from src.pce_dataset import repository_pce_dataset

data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
mode = data.get("mode")
if expected_mode and mode != expected_mode:
    raise SystemExit("config mode must be " + expected_mode)
if runner == "scripts/run_swe_verified_pce_hpc.py":
    repository_pce_dataset(mode)
    names = credential_envs(data[role] for role in ("plan", "code"))
    print("remote_env_file=" + str((data.get("hpc") or {}).get("remote_env_file", "")))
else:
    names = ("DEEPSEEK_API_KEY",)
root = path.parents[1] if path.parent.name == "configs" else Path.cwd()
def resolve(value):
    candidate = Path(os.path.expandvars(str(value))).expanduser()
    # Keep the worktree-relative logical path. The local output tree may be a
    # deliberate symlink to shared evidence; resolving it would make the
    # staged link identity escape this worktree.
    return candidate.absolute() if candidate.is_absolute() else (root / candidate).absolute()
paths = data.get("paths") or {}
container = data.get("container") or {}
print("dataset_snapshot=" + str(resolve(paths["dataset_snapshot"])))
print("image_manifest=" + str(resolve(paths["image_manifest"])))
print("run_dir=" + str(resolve(paths["run_dir"])))
print("sif_cache_dir=" + str(container["sif_cache_dir"]))
print("mode=" + mode)
for name in names:
    print("credential_env=" + name)
PY
)"

DATASET_SNAPSHOT=""
IMAGE_MANIFEST=""
RUN_DIR=""
CONFIG_SIF_CACHE_DIR=""
CONFIG_REMOTE_ENV_FILE=""
CREDENTIAL_ENVS=()
while IFS='=' read -r KEY VALUE; do
  case "$KEY" in
    dataset_snapshot) DATASET_SNAPSHOT="$VALUE" ;;
    image_manifest) IMAGE_MANIFEST="$VALUE" ;;
    run_dir) RUN_DIR="$VALUE" ;;
    sif_cache_dir) CONFIG_SIF_CACHE_DIR="$VALUE" ;;
    remote_env_file) CONFIG_REMOTE_ENV_FILE="$VALUE" ;;
    mode) DATASET_MODE="$VALUE" ;;
    credential_env) CREDENTIAL_ENVS+=("$VALUE") ;;
  esac
done <<< "$VALUES"

for required in "$DATASET_SNAPSHOT/manifest.json" "$IMAGE_MANIFEST"; do
  if [[ ! -f "$required" ]]; then
    echo "ERROR: required frozen input missing: $required" >&2
    exit 2
  fi
done
case "$DATASET_SNAPSHOT" in "$REPO_ROOT"/*) ;; *)
  echo "ERROR: dataset_snapshot must be inside the repository" >&2; exit 2;; esac
case "$IMAGE_MANIFEST" in "$REPO_ROOT"/*) ;; *)
  echo "ERROR: image_manifest must be inside the repository" >&2; exit 2;; esac
case "$RUN_DIR" in "$REPO_ROOT"/*) ;; *)
  echo "ERROR: run_dir must be inside the repository" >&2; exit 2;; esac
case "$CONFIG_ABS" in "$REPO_ROOT"/*) ;; *)
  echo "ERROR: config must be inside the repository" >&2; exit 2;; esac

ULHPC_SUBMIT_BIN="${ULHPC_SUBMIT_BIN:-}"
if [[ -z "$ULHPC_SUBMIT_BIN" ]] && command -v ulhpc-submit >/dev/null 2>&1; then
  ULHPC_SUBMIT_BIN="$(command -v ulhpc-submit)"
fi
if [[ -z "$ULHPC_SUBMIT_BIN" && -n "${CONDA_EXE:-}" ]]; then
  CANDIDATE="$(dirname "$CONDA_EXE")/ulhpc-submit"
  [[ -x "$CANDIDATE" ]] && ULHPC_SUBMIT_BIN="$CANDIDATE"
fi
if [[ -z "$ULHPC_SUBMIT_BIN" || ! -x "$ULHPC_SUBMIT_BIN" ]]; then
  echo "ERROR: ulhpc-submit not found" >&2
  exit 127
fi

REMOTE_USER="$(conda run --no-capture-output -n mini-swe python - "$ULHPC_CONFIG" <<'PY'
import os, sys, yaml
from pathlib import Path
p = Path(sys.argv[1])
d = yaml.safe_load(p.read_text()) if p.is_file() else {}
print(os.environ.get("ULHPC_USER") or (d or {}).get("user") or "")
PY
)"
if [[ -z "$REMOTE_USER" ]]; then
  echo "ERROR: ULHPC user is unavailable" >&2
  exit 2
fi
export ULHPC_USER="${ULHPC_USER:-$REMOTE_USER}"
HPC_ROOT="/scratch/users/${REMOTE_USER}/vibe-coding-planning"
CONFIG_SIF_CACHE_DIR="${CONFIG_SIF_CACHE_DIR//\$\{USER\}/$REMOTE_USER}"
REMOTE_APPTAINER_CACHE_DIR="${REMOTE_APPTAINER_CACHE_DIR:-$HPC_ROOT/shared/apptainer-cache}"
REMOTE_APPTAINER_TMP_DIR="${REMOTE_APPTAINER_TMP_DIR:-$HPC_ROOT/shared/apptainer-tmp}"
REMOTE_APPTAINER_SIF_CACHE_DIR="${REMOTE_APPTAINER_SIF_CACHE_DIR:-$CONFIG_SIF_CACHE_DIR}"

DATASET_REL="${DATASET_SNAPSHOT#$REPO_ROOT/}"
RUN_REL="${RUN_DIR#$REPO_ROOT/}"
CONFIG_REL="${CONFIG_ABS#$REPO_ROOT/}"
REMOTE_DATASET="$REMOTE_DATASET_DIR/$DATASET_REL"
REMOTE_RUN="$REMOTE_RUN_DIR/$RUN_REL"

REMOTE_RUNNER_COMMAND="python3 $RUNNER_SCRIPT --config $CONFIG_REL"
if [[ -n "$EVALUATOR_REPAIR_ID" ]]; then
  REMOTE_RUNNER_COMMAND="python3 scripts/resume_swe_verified_pce_evaluator.py --config $CONFIG_REL --repair-id $EVALUATOR_REPAIR_ID"
  for INSTANCE_ID in "${EVALUATOR_REPAIR_INSTANCES[@]}"; do
    REMOTE_RUNNER_COMMAND+=" --instance-id $INSTANCE_ID"
  done
fi

REMOTE_CREDENTIAL_SETUP=""
if [[ ${#CREDENTIAL_ENVS[@]} -gt 0 ]]; then
  REMOTE_ENV_FILE="${REMOTE_ENV_FILE:-${CONFIG_REMOTE_ENV_FILE:-\~/.config/vibe-coding-planning/deepseek.env}}"
  printf -v REMOTE_ENV_FILE_ARG '%q' "$REMOTE_ENV_FILE"
  REMOTE_CREDENTIAL_SETUP=$(cat <<EOF
REMOTE_ENV_FILE=$REMOTE_ENV_FILE_ARG
if [[ "\$REMOTE_ENV_FILE" == "~/"* ]]; then
  REMOTE_ENV_FILE="\$HOME/\${REMOTE_ENV_FILE#\~/}"
fi
set +x
source "\$REMOTE_ENV_FILE"
EOF
)
  for NAME in "${CREDENTIAL_ENVS[@]}"; do
    REMOTE_CREDENTIAL_SETUP+=$'\n'"test -n \"\${${NAME}:-}\" || exit 2"
  done
fi

REMOTE_SCRIPT=$(cat <<EOF
set -euo pipefail
export APPTAINER_CACHEDIR="$REMOTE_APPTAINER_CACHE_DIR"
export APPTAINER_TMPDIR="$REMOTE_APPTAINER_TMP_DIR"
export ULHPC_APPTAINER_SIF_CACHE_DIR="$REMOTE_APPTAINER_SIF_CACHE_DIR"
export VIBE_CONTROLLER_GIT_HEAD="$LOCAL_GIT_HEAD"
RUN_MANIFEST="$RUN_REL/run_manifest.json"
if [[ -f "\$RUN_MANIFEST" ]]; then
  VIBE_PROJECT_GIT_HEAD="\$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["project_git_head"])' "\$RUN_MANIFEST")"
else
  VIBE_PROJECT_GIT_HEAD="$LOCAL_GIT_HEAD"
fi
export VIBE_PROJECT_GIT_HEAD
echo "[pce-controller] controller_git_head=\$VIBE_CONTROLLER_GIT_HEAD run_git_head=\$VIBE_PROJECT_GIT_HEAD"
mkdir -p "\$APPTAINER_CACHEDIR" "\$APPTAINER_TMPDIR"
$REMOTE_CREDENTIAL_SETUP
$REMOTE_RUNNER_COMMAND
EOF
)

CMD=(
  "$ULHPC_SUBMIT_BIN" --submit-only --json
  --local-dir "$REPO_ROOT" --remote-dir "$REMOTE_DIR"
  --job-name "$JOB_NAME" --partition "$PARTITION"
  --cpus "$CPUS" --mem "$MEM" --time "$TIME_LIMIT" --gpus 0
  --module lang/Python/3.11 --module tools/Apptainer --python python3 --no-conda
  --stage-data "$DATASET_SNAPSHOT:$REMOTE_DATASET" --link-as "$DATASET_REL"
  --persistent-output "$RUN_REL:$REMOTE_RUN"
  --apptainer-cache-dir "$REMOTE_APPTAINER_CACHE_DIR"
  --apptainer-tmp-dir "$REMOTE_APPTAINER_TMP_DIR"
  --apptainer-sif-cache-dir "$REMOTE_APPTAINER_SIF_CACHE_DIR"
  --remote-ignore-extra --config "$ULHPC_CONFIG"
)
[[ $SUBMIT -eq 0 ]] && CMD+=(--dry-run)
CMD+=(-- bash -c "$REMOTE_SCRIPT")

echo "[$SUBMIT_LABEL] mode=$([[ $SUBMIT -eq 1 ]] && echo submit || echo dry-run)"
echo "[$SUBMIT_LABEL] config=$CONFIG_REL"
echo "[$SUBMIT_LABEL] dataset_mode=$DATASET_MODE"
echo "[$SUBMIT_LABEL] dataset=$DATASET_REL"
echo "[$SUBMIT_LABEL] run=$RUN_REL"
echo "[$SUBMIT_LABEL] controller_resources=$CPUS CPU/$MEM/$TIME_LIMIT"
if [[ -n "$EVALUATOR_REPAIR_ID" ]]; then
  echo "[$SUBMIT_LABEL] evaluator_repair=$EVALUATOR_REPAIR_ID instances=${#EVALUATOR_REPAIR_INSTANCES[@]}"
fi
conda run --no-capture-output -n mini-swe python \
  "$REPO_ROOT/scripts/tools/run_with_file_lock.py" \
  --lock "$REPO_ROOT/.local/hpc-supervisor/ulhpc-submit.lock" \
  -- "${CMD[@]}"
