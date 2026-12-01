#!/usr/bin/env bash
# Build ExecuTorch llama_main natively on the Pi 5, so it links against the Pi's own GLIBC.
# (Official guide, which cross-compiles on x86: https://docs.pytorch.org/executorch/stable/raspberry_pi_llama_tutorial.html)
# NOTE: verify on your device. 8 GB RAM recommended; add swap and keep active cooling on.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
mkdir -p executorch && cd executorch
# keep the checkout folder named "executorch"
[ -d executorch ] || git clone --depth 1 -b release/1.5 --recurse-submodules --shallow-submodules https://github.com/pytorch/executorch.git executorch
cd executorch
python3 -m venv .venv && . .venv/bin/activate
pip install --upgrade pip
./install_executorch.sh
make llama-cpu
BIN=$(find "$PWD/cmake-out" -type f -name llama_main | head -1)
[ -n "$BIN" ] || { echo "llama_main not found; see the build log"; exit 1; }
ln -sf "$BIN" "$ROOT/executorch/llama_main"
cat <<MSG
llama_main built. Now add the model (Meta's Llama licence must be accepted by you):
  1. Download Llama-3.2-1B-Instruct SpinQuant INT4 (consolidated.00.pth, params.json, tokenizer.model)
  2. In $PWD (venv active):
     python -m extension.llm.export.export_llm \\
       --config examples/models/llama/config/llama_xnnpack_spinquant.yaml \\
       +base.model_class="llama3_2" +base.checkpoint=/path/consolidated.00.pth +base.params=/path/params.json
  3. cp llama3_2.pte $ROOT/executorch/ ; cp /path/tokenizer.model $ROOT/executorch/
  4. cd $ROOT && .venv/bin/python scripts/measure.py --llm
If export runs out of memory on the Pi, run step 2 on a laptop and copy llama3_2.pte across.
MSG
