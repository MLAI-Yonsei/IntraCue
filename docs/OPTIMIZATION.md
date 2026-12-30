# Train a new memory

[`train.py`](../train.py) updates the editing strategy, Markdown documents and retrieval function while keeping model weights fixed. To run a published checkpoint directly, follow [Evaluation](EVALUATION.md).

## Check the training inputs

Complete [Setup](../README.md#setup) and [Prepare data](../README.md#prepare-data). Run the commands from the repository root. This example uses Symptom2Disease. Other jobs use the same [training manifest](../data/training.json).

```bash
python -B train.py check
python -B train.py audit --job s2d_main --paths data/training.json
```

The [CPU demo](../README.md#train-a-new-memory) checks the training loop with synthetic components. For local source files, see [Rebuild from local sources](../data/README.md#rebuild-from-local-sources).

## Set up the generator and reader

Use a separate Python 3.12 environment for [training dependencies](../optimization/requirements.txt). The example uses CUDA 12.9 on Linux x86-64. For CUDA 13, follow the [GPU setup](EVALUATION.md#gpu-setup) guidance and omit `-c configs/cu129.txt`. Python retrieval uses Linux bubblewrap (`bwrap`) to run the generated function with read-only access to its documents.

```bash
python3.12 -m venv ../intracue_train
source ../intracue_train/bin/activate
python -m pip install -r optimization/requirements.txt -c configs/cu129.txt
python -m pip check
python -B train.py check --python-retrieval
```

For Qwen3.6-27B jobs with LT, use the [S3D-RL600 adapter](https://huggingface.co/agu18dec/olens_and_ar/tree/74e9dcdceafa3f14c38e223b5217ca9db44b3cba/olens_s3d_rl600). The following command downloads only the adapter configuration and weights (about 467 MB). Skip the download if you already have this revision. Set `ADAPTER` to the directory containing both files. The reader checks the weight hash against [the training configuration](../configs/optimization.json).

```bash
export MODEL="${MODEL_27B:-$HOME/models/Qwen3.6-27B}"
hf download agu18dec/olens_and_ar \
  olens_s3d_rl600/adapter_config.json olens_s3d_rl600/adapter_model.safetensors \
  --revision 74e9dcdceafa3f14c38e223b5217ca9db44b3cba --local-dir "$HOME/models/olens_and_ar"
export ADAPTER="$HOME/models/olens_and_ar/olens_s3d_rl600"
```

<details>
<summary>Reader sources for other backbones</summary>

Use the adapter directory for the job's backbone. Each directory must contain `adapter_config.json` and `adapter_model.safetensors`.

| Jobs | Adapter source |
| --- | --- |
| `s2d_9b`, `med_9b` | [Qwen3.5-9B, step 600](https://huggingface.co/agu18dec/mOre-lenses/tree/b3eab31e7cfafc5f6502a9f5632a726f1dbe1443/qwen3.5-9b/rl/rl.qwen3.5-9b.ddp600.s0/iter_000600) |
| `s2d_gemma` | [Gemma activation oracle](https://huggingface.co/EvilScript/activation-oracle-gemma-4-31B-it/tree/7ba76d7e026eabb0ec098b70a80826acc380e774) |
| `med_gemma` | [Gemma readers](https://huggingface.co/agu18dec/mOre-lenses/tree/b3eab31e7cfafc5f6502a9f5632a726f1dbe1443/gemma-4-31b-it/rl). This revision contains multiple adapters. Confirm the exact subdirectory before reproducing training. |

</details>

Set the following variables in this shell. Each `--out` path must be new and outside the checkout.

| Variable | Value |
| --- | --- |
| `MODEL` | Local generator snapshot with tokenizer and chat template at the [job revision](../configs/jobs.json) |
| `ADAPTER` | Local Oracle Lens adapter for the [training profile](../configs/optimization.json). Omit `--adapter` for jobs without LT. |
| `DEVICES` | Allocated GPU IDs, separated by commas |
| `EDITOR_PORT`, `EDITOR_MODEL` | Port and model name for a [local JSON editor](#editor-interface). Alternatively, use the [S2D Luna editor](#luna-editor-for-s2d). |

The generator uses Transformers by default. With the JSON editor, add `--port "$GEN_PORT"` to use a separate local vLLM completions service that returns exact prompt and generated token IDs. Allocate separate GPUs for the service and reader. The original S2D training used both backends. A new run uses one backend and may produce a different memory.

<details>
<summary>Optional S2D reader check</summary>

The first command verifies the initial prompt token IDs. The second also runs the generator and checks the coordinates, seeds and source of the 15 readouts without calling an editor. For an exact comparison with an earlier preview, supply its local fingerprints with `--reference FILE`.

```bash
python -B -m tools.s2d.preview --paths data/training.json --model "$MODEL"
CUDA_VISIBLE_DEVICES="$DEVICES" python -B -m tools.s2d.preview \
  --paths data/training.json --model "$MODEL" --adapter "$ADAPTER" --live
```

</details>

## Train and evaluate

The following commands use the JSON editor. Confirm that the editor is authorized to process training examples and that you accept any service charges. Keep run files private.

First, check the full S2D workflow with two synthetic examples per split and one memory update. To use two real examples from each of the training and validation splits, replace `--synthetic` with `--paths data/training.json`. This option stops before test evaluation.

```bash
CUDA_VISIBLE_DEVICES="$DEVICES" python -B train.py smoke --job s2d_main --synthetic \
  --model "$MODEL" --adapter "$ADAPTER" \
  --editor-port "$EDITOR_PORT" --editor-model "$EDITOR_MODEL" --out ../s2d_smoke
```

For a full run, optimize on the training split and evaluate the validation-selected checkpoint.

```bash
CUDA_VISIBLE_DEVICES="$DEVICES" python -B train.py run --job s2d_main \
  --paths data/training.json --model "$MODEL" --adapter "$ADAPTER" \
  --editor-port "$EDITOR_PORT" --editor-model "$EDITOR_MODEL" --out ../s2d_fit

CUDA_VISIBLE_DEVICES="$DEVICES" python -B train.py evaluate \
  --run ../s2d_fit --paths data/paths.json --model "$MODEL" --out ../s2d_test
```

Inspect `history.json`, `selection.json` and `selected/` under `../s2d_fit`. Evaluation reloads the selected memory without the reader or editor and writes `../s2d_test/result.json`. S2D uses the same [211 scored cases](EVALUATION.md#s2d-scoring) as the published memories.

**WorkspaceBench** requires `--online-judge` for live training, smoke tests and evaluation of a new memory. This sends data to an external judge and can incur charges. Review the [judge requirements](EVALUATION.md#workspacebench-judgments) before enabling it.

## Training and selection

The [training loop](../optimization/loop.py) evaluates empty memory at epoch 0. Over five epochs, the Meta agent revises the strategy once per epoch. The Base agent updates memory after each batch of up to 50 examples. The [profiles](../configs/optimization.json) specify feedback channels, Meta inputs, reader layers and positions, and decoding limits.

Each epoch starts from the best validation checkpoint so far. The same rule selects the final checkpoint. Medical tasks use accuracy, QA uses answer F1 followed by EM, and WorkspaceBench uses pass rate. Remaining ties favor the earlier epoch.

For new S2D runs with Qwen3.6-27B, all four feedback configurations use the same [20,000-byte context limit](../configs/s2d.json#L14) from the first batch through validation and testing. The [truncation rule](EVALUATION.md#s2d-scoring) keeps complete paragraphs whenever possible.

HotpotQA retrieves with the question, numbered passages and answer format throughout. MuSiQue uses the full input for training and only the question for test retrieval.

## Editor interface

All jobs support a local chat completions endpoint or a trusted executable. To use the latter, replace the two editor flags with `--editor-command "$EDITOR_BIN"`. It reads one JSON object from standard input and writes one reply to standard output. See the [editor implementation](../optimization/editors.py) for the request format and validation rules.

| Role | Required JSON reply |
| --- | --- |
| Meta | `skill` containing the editing strategy in Markdown |
| Base | `write` mapping filenames to complete documents, `delete` listing removals, and `retrieval` defining `retrieval_function(question)` |

The reference editor model is `gpt-6-luna` with high reasoning effort. Other editors can produce different updates.

## Luna editor for S2D

<details>
<summary>Offline checks and optional paid commands for s2d_main</summary>

The built-in `--luna` integration supports `s2d_main` with Transformers and Python retrieval. Put the standalone Codex CLI, `uv` and `bwrap` on `PATH`. Enable Linux user namespaces and local Unix sockets. Set `CATALOG` to a local model catalog containing `gpt-6-luna`. Check the setup without API credentials.

```bash
env -u OPENAI_API_KEY python -B -m tools.s2d.check_luna \
  --paths data/training.json --sandbox --luna-catalog "$CATALOG"
```

**Live editing sends training examples, prompts and tool outputs to the OpenAI Responses API and incurs charges.** Set `OPENAI_API_KEY` only in the parent process. Set `REQUEST_LIMIT` to an approved request count from 1 to 120 for smoke or 1 to 1,500 for training. Charges depend on actual usage.

```bash
CUDA_VISIBLE_DEVICES="$DEVICES" python -B train.py smoke --job s2d_main --synthetic \
  --model "$MODEL" --adapter "$ADAPTER" --device auto --luna --luna-catalog "$CATALOG" \
  --allow-paid-editor --luna-requests "$REQUEST_LIMIT" --out ../luna_smoke
```

For full training, set a separate request budget and use a new directory.

```bash
CUDA_VISIBLE_DEVICES="$DEVICES" python -B train.py run --job s2d_main --paths data/training.json \
  --model "$MODEL" --adapter "$ADAPTER" --device auto --luna --luna-catalog "$CATALOG" \
  --allow-paid-editor --luna-requests "$REQUEST_LIMIT" --out ../luna_fit
```

Use the evaluation command above with `--run ../luna_fit` and a fresh `--out` path.

</details>
