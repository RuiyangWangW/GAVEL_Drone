#!/usr/bin/env bash
# Start, stop or query the local Qwen3.8-27B server (vLLM, OpenAI-compatible) that camdrone plans with.
#
#   scripts/llm_server.sh start    # launch under setsid, wait until /v1/models answers
#                                  # (exit 0: launched; exit 10: already up or already starting, not launched)
#   scripts/llm_server.sh stop     # SIGTERM to exactly the process group we started, then nvidia-smi
#   scripts/llm_server.sh status
#
# Flags follow the recipe that runs on this machine (4x RTX A5000 24 GB, driver 550): TP=4, no NCCL
# peer-to-peer (the GPUs are on separate PCIe root ports), no custom all-reduce, xgrammar structured
# output without whitespace, MTP speculative decoding. Text only. Memory utilisation is lower than the
# recipe's 0.92 so the renderer and the dynamics fit next to the server on every GPU.
set -uo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
VLLM_ENV=${VLLM_ENV:-/mnt/check/ruiyangw/conda/envs/comres-vlm}
DATA=${CAMDRONE_DATA:-/mnt/check/ruiyangw/gavel_drone}
PORT=${LLM_PORT:-18766}
MODEL=${LLM_WEIGHTS:-Qwen/Qwen3.8-27B}
SERVED_NAME=${CAMDRONE_LLM_MODEL:-qwen3.8-27b}
GPU_UTIL=${LLM_GPU_UTIL:-0.80}
PIDFILE=$DATA/llm/vllm.pid
LOGDIR=$DATA/llm
READY_TIMEOUT=${LLM_READY_TIMEOUT:-1500}

log() { echo "$(date '+%F %T') [llm] $*"; }
up() { curl -sf -o /dev/null -m 5 "http://127.0.0.1:$PORT/v1/models"; }

start() {
  if up; then log "port $PORT already answers"; return 10; fi
  local launched=0
  if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    log "our server (pid $(cat "$PIDFILE")) is alive but not answering yet"
    launched=10
  else
    mkdir -p "$LOGDIR"
    local logfile="$LOGDIR/vllm_$(date +%m%d_%H%M%S).log"
    set +m
    # setsid in a background child of a non-interactive shell does not fork: $! leads the new session
    # and process group, and the TP workers inherit it.
    ( export HF_HOME=${HF_HOME:-/mnt/check/ruiyangw/hf_cache} NCCL_P2P_DISABLE=1 VLLM_ALLREDUCE_USE_FLASHINFER=0 \
             CUDA_VISIBLE_DEVICES=${LLM_GPUS:-0,1,2,3} TMPDIR=$DATA/tmp
      exec setsid "$VLLM_ENV/bin/vllm" serve "$MODEL" \
        --served-model-name "$SERVED_NAME" --host 127.0.0.1 --port "$PORT" \
        --tensor-parallel-size 4 --disable-custom-all-reduce \
        --max-model-len 16384 --gpu-memory-utilization "$GPU_UTIL" --max-num-seqs 4 \
        --reasoning-parser qwen3 \
        --structured-outputs-config '{"backend":"xgrammar","disable_any_whitespace":true}' \
        --speculative-config '{"method":"mtp","num_speculative_tokens":3}' \
        --limit-mm-per-prompt '{"image":0,"video":0}' \
        > "$logfile" 2>&1 < /dev/null ) &
    local pid=$!
    echo "$pid" > "$PIDFILE"
    log "starting: pid/pgid $pid, log $logfile"
  fi
  local pid; pid=$(cat "$PIDFILE")
  local t=0
  while ! up; do
    if ! kill -0 "$pid" 2>/dev/null; then
      log "server died while starting; last log lines:"; tail -30 "$(ls -t "$LOGDIR"/vllm_*.log | head -1)"
      rm -f "$PIDFILE"; return 1
    fi
    if [ "$t" -ge "$READY_TIMEOUT" ]; then log "not ready after ${t}s: stopping it"; stop; return 1; fi
    sleep 10; t=$((t + 10))
  done
  log "ready after ~${t}s"
  return $launched
}

stop() {
  [ -f "$PIDFILE" ] || { log "no pid file: nothing of ours to stop"; return 0; }
  local pid; pid=$(cat "$PIDFILE")
  case "$pid" in ''|*[!0-9]*) log "bad pid file '$pid'"; rm -f "$PIDFILE"; return 1;; esac
  if [ -n "$(ps -o pid= --sid "$pid" 2>/dev/null)" ]; then
    log "stopping process group $pid"
    kill -TERM -- "-$pid" 2>/dev/null
    local t=0
    while [ -n "$(ps -o pid= --sid "$pid" 2>/dev/null)" ] && [ "$t" -lt 90 ]; do sleep 3; t=$((t + 3)); done
    local left; left=$(ps -o pid= --sid "$pid" 2>/dev/null | tr -s ' \n' ' ')
    if [ -n "${left// /}" ]; then
      log "still alive after ${t}s: SIGKILL to $left"
      for p in $left; do kill -KILL "$p" 2>/dev/null; done
      sleep 5
    fi
  fi
  rm -f "$PIDFILE"
  log "stopped; GPUs now:"
  nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader
  nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) if up; then log "up on port $PORT"; else log "down"; fi
          [ -f "$PIDFILE" ] && log "pid file: $(cat "$PIDFILE")" ;;
  *) echo "usage: $0 start|stop|status"; exit 2 ;;
esac
