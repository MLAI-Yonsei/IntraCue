# Evaluate saved memories

[`frozen.py`](../frozen.py) schedules local vLLM services and runs each job with its selected [memory and retrieval function](../contexts/). The generator produces fresh answers. Evaluation needs no training, Oracle Lens adapter or editor.

## Run the queue

Complete [Setup](../README.md#setup) and [Prepare data](../README.md#prepare-data). Run the commands below from the repository root in the same Python 3.12 environment. You can check inputs on CPU before installing vLLM.

```bash
export OUT="$(mktemp -d "$PWD/../intracue-run.XXXXXXXX")"
python -B frozen.py plan
python -B frozen.py check --out "$OUT"
```

### GPU setup

Run `nvidia-smi` to check the NVIDIA driver. The Linux x86-64 commands use [CUDA 12.9 packages](../configs/cu129.txt) for PyTorch and vLLM, including on driver 550. If you use CUDA 13 with a compatible driver (normally 580 or newer), omit `-c configs/cu129.txt` when installing in a fresh environment. See [NVIDIA driver compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html).

Use local snapshots matching the revisions in [jobs.json](../configs/jobs.json). Set `GPUS` to the physical indices or UUIDs allocated to you, up to eight GPUs. The queue checks availability and starts each service on its own devices and local port.

```bash
python -m pip install -r requirements_vllm.txt -c configs/cu129.txt
python -m pip check
export PY_VLLM="$VIRTUAL_ENV/bin/python"
export MODEL_27B="$HOME/models/Qwen3.6-27B"
export MODEL_27B_EVIDENCE="$PWD/configs/models/qwen-27b.json"
export GPUS=0,1
python -B frozen.py queue --out "$OUT" --gpus "$GPUS" --wait-seconds 14400 \
  --jobs s2d_main med_main hp_main mu wb_multi wb_wrong
```

Pass one ID after `--jobs` to run a single experiment. Omitting `--jobs` selects every profile. Monitor `$OUT/status.json` and `$OUT/logs/`. The queue skips existing job directories, including partial runs. Use a fresh `OUT` for a new evaluation or a different release.

If a snapshot lacks revision metadata, the queue verifies its weights using the [Qwen manifests](../configs/models/) shown in the commands. For Gemma, set `MODEL_GEMMA_EVIDENCE` to a trusted JSON file with `revision` and a `sha256` map of shard filenames to hashes.

## Additional experiments

To evaluate memories trained with different feedback channels, use the same queue and Qwen3.6-27B environment.

```bash
python -B frozen.py queue --out "$OUT" --gpus "$GPUS" \
  --jobs s2d_at s2d_at_tt s2d_at_lt hp_at hp_at_tt hp_at_lt
```

For other backbones, set the local model paths and select the jobs you need.

```bash
export MODEL_9B="$HOME/models/Qwen3.5-9B"
export MODEL_9B_EVIDENCE="$PWD/configs/models/qwen-9b.json"
export MODEL_GEMMA="$HOME/models/gemma-4-31B-it"
python -B frozen.py queue --out "$OUT" --gpus "$GPUS" \
  --jobs s2d_9b med_9b s2d_gemma med_gemma
```

## GPU layouts

TP is the number of GPUs used for tensor parallelism per model instance. The queue uses one instance per job. The individual runner, [`evaluate.py`](../evaluate.py), supports the reference layouts below. Placement and software versions can affect generated tokens.

| Jobs | Queue | Individual runner |
| --- | --- | --- |
| `med_main`, `wb_wrong` | TP2 | TP1 |
| `med_gemma` | In-process TP2 | In-process TP1 |
| `s2d_9b`, `med_9b` | TP1 | TP1 |
| `s2d_main` | TP2 | One or four TP2 services |
| All other jobs | TP2 | TP2 |

See the [service flags](../configs/services.json), [job settings](../configs/jobs.json), [S2D settings](../configs/s2d.json) and [environment versions](../configs/environments.json) for the exact configurations.

<details>
<summary>Run an individual job or use four S2D services</summary>

For MuSiQue, check the launch command and start the service in one terminal. Use the same vLLM environment in both terminals.

```bash
python -B evaluate.py serve --job mu --model "$MODEL_27B" --port 8010 --print-only
CUDA_VISIBLE_DEVICES="$GPUS" python -B evaluate.py serve --job mu --model "$MODEL_27B" --port 8010
```

In the second terminal, use a new output path. Stop the service when the client finishes.

```bash
python -B evaluate.py run --job mu --data data/musique/test.jsonl --port 8010 --out ../runs/mu
```

For other jobs, use the file arguments in [paths.json](../data/paths.json) and the corresponding job ID on both sides. MedCalc and WorkspaceBench also require `--model` on the client. Gemma on MedCalc runs in process without a server or port. For CPU input checks, use `prepare` with only the job and file arguments.

For eight-GPU S2D, launch four `s2d_main` services on separate GPU pairs and ports 8100–8103. The client assigns consecutive groups of 59, 51, 51 and 51 questions and restores their order before scoring.

```bash
python -B evaluate.py run --job s2d_main --data data/s2d/test.jsonl \
  --replica-ports 8100 8101 8102 8103 --out ../runs/s2d_main
python -B evaluate.py collect --root ../runs --out ../summary.json
```

</details>

## WorkspaceBench judgments

Each task generates one answer for each of 33 items. The zero-based draw index is 2 for Model Multihop and 1 for Wrong Intermediate. The queue leaves scores pending until matching judge responses are available.

For offline scoring, set each variable below to a directory containing `digest.jsonl` and the corresponding `mmh_pick.jsonl` or `wb_pick.jsonl`. Each record must contain the exact request `body` and response `text`. Run only the commands for which you have matching files, then collect the scores.

```bash
python -B frozen.py judge --out "$OUT" --job wb_multi --receipts "$MULTI_RECEIPTS"
python -B frozen.py judge --out "$OUT" --job wb_wrong --receipts "$WRONG_RECEIPTS"
```

The separate `evaluate.py judge` command accepts outputs from the queue and the individual runner. It checks the saved profile and draw before scoring. For saved responses, use `--receipts`. The optional `--online` mode sends prompts and readouts to the OpenAI Responses API and can incur charges. Use it only with authorization, the OpenAI SDK, `OPENAI_API_KEY` and access to the [configured judge](../configs/jobs.json). See `python -B evaluate.py judge --help` for the required input paths.

## Interpret results

```bash
python -B frozen.py collect --out "$OUT"
cat "$OUT/scores.csv"
```

The queue writes `summary.json` and per-job files under `$OUT/runs/`. For an independent summary, run `python -B evaluate.py collect --root "$OUT/runs" --out "$OUT/independent_summary.json"` with an unused output path.

| Benchmark | Scores | Retrieval input |
| --- | --- | --- |
| Symptom2Disease | Accuracy and macro-F1 over 22 classes | Symptom description |
| MedCalc | Accuracy and the unweighted mean of seven category accuracies | Clinical question |
| HotpotQA | Answer exact match and F1 | Question, numbered passages and answer format |
| MuSiQue | Answer exact match, answer F1 and support F1 | Question only. The generator also receives the passages. |
| WorkspaceBench | Pass rate after judgment | Reader prompt |

MedCalc also reports a separate average over 55 calculators. Use the category average for category macro-accuracy.

### S2D scoring

All S2D profiles generate 212 answers. The [scorer](../intracue/s2d.py) excludes [one exact validation overlap](../configs/s2d.json#L51) and reports 211 cases. The `full` field in `metrics.json` retains the 212-case scores.

At test time, all Qwen3.6-27B S2D profiles use a [20,000-byte context budget](../configs/s2d.json#L14). The [evaluator](../intracue/memory.py#L53) truncates oversized contexts at the last paragraph boundary that fits, falling back to a line or UTF-8 character boundary. [Gemma](../intracue/inputs.py#L41) uses a separate truncation rule.

```bash
python -B -m tools.s2d.overlap --test data/s2d/test.jsonl \
  --validation data/s2d/validation.jsonl --run "$OUT/runs/s2d_main"
```
