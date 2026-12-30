# IntraCue

IntraCue learns instructions that a language model can retrieve for each question. The model weights stay fixed. During training, Oracle Lens turns intermediate activations into text that can reveal clues missing from the model’s answer or reasoning.

[Main experiments](#main-experiments) · [Setup](#setup) · [Evaluation](docs/EVALUATION.md) · [Training](docs/OPTIMIZATION.md) · [Data](data/README.md)

## How it works

1. The generator produces an answer (AT) and a reasoning trace (TT). Oracle Lens reads intermediate activations to produce latent readouts (LT).
2. The Meta agent updates the editing strategy. The Base agent uses that strategy, training feedback and reference answers to revise the memory and its retrieval function.
3. Validation selects a checkpoint. At test time, the generator answers each question using instructions retrieved from that checkpoint.

The [contexts/](contexts/) directory contains the selected Markdown documents and `retrieve_context.py` for each experiment. You can evaluate them without training, running the reader or calling an editor.

## Main experiments

The queue runs Qwen3.6-27B with vLLM on two GPUs per main job.

| Benchmark | Job ID | Metrics |
| --- | --- | --- |
| Symptom2Disease | `s2d_main` | Accuracy and macro-F1 on [211 cases](docs/EVALUATION.md#s2d-scoring) |
| MedCalc-Bench-Verified | `med_main` | Accuracy and category macro-accuracy |
| HotpotQA | `hp_main` | Answer EM and F1 |
| MuSiQue | `mu` | Answer EM, answer F1 and support F1 |
| WorkspaceBench Model Multihop | `wb_multi` | Pass rate |
| WorkspaceBench Wrong Intermediate | `wb_wrong` | Pass rate |

Generation runs locally. WorkspaceBench scores stay pending until you supply [matching judge responses](docs/EVALUATION.md#workspacebench-judgments).

## Setup

Use Linux, Bash and Python 3.12. Run the following commands in the same shell.

```bash
git clone --depth 1 https://github.com/MLAI-Yonsei/IntraCue.git
cd IntraCue
python3.12 -m venv ../intracue_vllm
source ../intracue_vllm/bin/activate
python -m pip install -r requirements.txt
sha256sum --check --quiet CHECKSUMS.sha256
```

### Prepare data

Run the setup command once to download Symptom2Disease, MedCalc, HotpotQA and MuSiQue (about 687 MB). It reconstructs the splits, checks file hashes and question order, and verifies the included WorkspaceBench inputs. Subsequent runs reuse verified files. See the [data guide](data/README.md) for offline setup and licenses. Model weights are separate.

```bash
python -B -m tools.setup_data
python -B evaluate.py check
python -B -m unittest discover -s tests -v
```

## Run an experiment

The commands below use the [CUDA 12.9 builds](configs/cu129.txt) on Linux x86-64 with two BF16-capable GPUs. Check your driver with `nvidia-smi`. For a CUDA 13 installation, see [GPU setup](docs/EVALUATION.md#gpu-setup).

Set `MODEL_27B` to a local [Qwen3.6-27B snapshot](https://huggingface.co/Qwen/Qwen3.6-27B/tree/8f33b98937c6031bb49e713dee3e8e185aafd26f) and `GPUS` to your allocated GPU IDs. Create a fresh output directory outside the checkout.

```bash
python -m pip install -r requirements_vllm.txt -c configs/cu129.txt
python -m pip check
export PY_VLLM="$VIRTUAL_ENV/bin/python"
export MODEL_27B="$HOME/models/Qwen3.6-27B"
export MODEL_27B_EVIDENCE="$PWD/configs/models/qwen-27b.json"
export GPUS=0,1
export OUT="$(mktemp -d "$PWD/../intracue-run.XXXXXXXX")"
```

For a single benchmark, choose a job ID from the [table](#main-experiments).

```bash
python -B frozen.py queue --out "$OUT" --gpus "$GPUS" --jobs mu
```

Alternatively, run all main experiments. The queue runs one job at a time on two GPUs and can run multiple jobs if you allocate more GPU pairs.

```bash
python -B frozen.py queue --out "$OUT" --gpus "$GPUS" --wait-seconds 14400 \
  --jobs s2d_main med_main hp_main mu wb_multi wb_wrong
```

After the queue finishes, collect scores and inspect the results.

```bash
python -B frozen.py collect --out "$OUT"
cat "$OUT/scores.csv"
```

See [Evaluation](docs/EVALUATION.md) for GPU layouts, scoring and [additional experiments](docs/EVALUATION.md#additional-experiments).

## Train a new memory

To check the training workflow on CPU, run the synthetic demo. It simulates generation, readout, editing and judging.

```bash
SMOKE=$(mktemp -d "$PWD/../intracue-smoke.XXXXXXXX")
python -B train.py demo --job all --out "$SMOKE/demo"
```

For training with a real generator, Oracle Lens and editors, follow the [optimization guide](docs/OPTIMIZATION.md). See [third-party notices](NOTICE.md) for reuse terms.
