# Source before working on this project on this machine:  source /home/ruiyangw/GAVEL_drone/env.sh
# The code lives in this folder. The root disk (/) is full, so the Python environment, the
# hyperdrone reference clone, the download and compile caches and the run outputs live on
# /mnt/check/ruiyangw/gavel_drone. outputs/ and .venv in this folder are links to it.
export CAMDRONE_REPO=/home/ruiyangw/GAVEL_drone
export CAMDRONE_DATA=/mnt/check/ruiyangw/gavel_drone
export CONDA_PKGS_DIRS=/mnt/check/ruiyangw/conda/pkgs
export TMPDIR=$CAMDRONE_DATA/tmp
mkdir -p "$TMPDIR"
export XDG_CACHE_HOME=$CAMDRONE_DATA/cache
export HYPERLUX_CACHE_DIR=$CAMDRONE_DATA/cache/hyperlux
export PIP_CACHE_DIR=/mnt/check/ruiyangw/pip_cache
export HF_HOME=/mnt/check/ruiyangw/hf_cache
# CUDA 12.4 toolkit (driver 550 supports up to 12.4) for the renderer's first-use compile.
export CAMDRONE_CUDA=/mnt/check/ruiyangw/conda/envs/camdrone-cuda
export CUDACXX=$CAMDRONE_CUDA/bin/nvcc
export CUDA_HOME=$CAMDRONE_CUDA
export PATH=$CAMDRONE_CUDA/bin:$PATH
export HYPERLUX_BACKEND=${HYPERLUX_BACKEND:-OPTIX}
if [ -f "$CAMDRONE_REPO/.venv/bin/activate" ]; then
  . "$CAMDRONE_REPO/.venv/bin/activate"
fi
# LLM endpoint (Qwen3.8-27B served by vLLM, started and stopped by scripts/llm_server.sh).
export CAMDRONE_LLM_BASE_URL=${CAMDRONE_LLM_BASE_URL:-http://127.0.0.1:18766/v1}
export CAMDRONE_LLM_MODEL=${CAMDRONE_LLM_MODEL:-qwen3.8-27b}
# The machine is shared (64 cores). Without a limit, numpy's OpenBLAS and the dynamics' OpenMP pools each start
# one thread per core and a single flight spins 20-30 of them; one drone needs none of that.
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
# Keep the OptiX and CUDA compile caches off the root disk, which fills up on this machine.
export OPTIX_CACHE_PATH=$CAMDRONE_DATA/cache/optix
export CUDA_CACHE_PATH=$CAMDRONE_DATA/cache/nv
mkdir -p "$OPTIX_CACHE_PATH" "$CUDA_CACHE_PATH"
