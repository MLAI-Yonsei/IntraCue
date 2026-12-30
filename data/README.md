# Benchmark data

## Prepare the splits

Complete [Setup](../README.md#setup) and run this command from the repository root.

```bash
python -B -m tools.setup_data
```

The command downloads pinned sources for Symptom2Disease, MedCalc, HotpotQA and MuSiQue. It also verifies the bundled WorkspaceBench items and reader prompts. Each split must match the [manifest](manifest.json) in file hash, row count and ID order. The command reuses verified files and stops on a mismatch.

### Offline setup

A fresh checkout caches about 687 MB under `~/.cache/intracue/sources/`. To share a cache, populate it once on a connected machine with missing splits. On the offline machine, point `--cache` to the same files and add `--offline`.

```bash
python -B -m tools.setup_data --cache "$HOME/benchmark-cache"
python -B -m tools.setup_data --cache "$HOME/benchmark-cache" --offline
```

The [download manifest](../configs/downloads.json) lists source files and hashes. If verification fails, check the reported file before replacing it. Restore missing WorkspaceBench files from the same Git revision.

## Split sizes

| Task | Train | Validation | Test | Files per split |
| --- | ---: | ---: | ---: | --- |
| [Symptom2Disease](manifest.json) | 200 | 50 | 212 | `<split>.jsonl` |
| [MedCalc-Bench-Verified](manifest.json) | 550 | 110 | 1,100 | `<split>.jsonl` |
| [HotpotQA](manifest.json) | 400 | 100 | 1,000 | `<split>.jsonl` and `<split>_gold.jsonl` |
| [MuSiQue-Ans](manifest.json) | 400 | 100 | 1,000 | `<split>.jsonl` |
| [Model Multihop](wb_model_multihop/) | 46 | 12 | 33 | `<split>_items.jsonl` and `<split>_prompts.jsonl` |
| [Wrong Intermediate](wb_wrong_intermediate/) | 48 | 12 | 33 | `<split>_items.jsonl` and `<split>_prompts.jsonl` |
| **Total** | **1,644** | **384** | **3,378** | **27 files, 5,406 split rows** |

Here `<split>` is `train`, `validation` or `test`. The counts treat paired records as one example. They count split membership, so repeated content can occur. For [S2D](../docs/EVALUATION.md#s2d-scoring), the 212 test rows are the generation inputs. The scorer excludes one exact validation overlap and reports **211 scored cases** across all S2D profiles.

### HotpotQA splits

We sampled 100 validation questions, then 400 training questions from the official training split, stratified by type and difficulty. We grouped duplicate questions by normalized text and excluded development IDs and question groups from the training pool. The held-out set contains 1,000 questions from the distractor development split, stratified by type.

The original sampling used seed 42. Setup reads the saved [training and validation IDs](../configs/optimization_splits.json) and [evaluation IDs](../configs/sources.json) in order from the pinned Parquet shards. The upstream validation shard supplies our test set.

## Verify inputs

[training.json](training.json) maps each task to its training and validation files. [paths.json](paths.json) maps evaluation inputs and labels. Use the supplied adapters to keep scoring fields out of generator prompts. The checks below also verify retrieval and input assembly for evaluation.

```bash
python -B evaluate.py audit --paths data/paths.json --out ../input-audit.json
python -B train.py audit --job s2d_main --paths data/training.json
```

## Rebuild from local sources

<details>
<summary>Optional commands for independently obtained benchmark files</summary>

Use [prepare_data.py](../prepare_data.py) to build evaluation files for one or more tasks. Supply only the relevant arguments and choose unused output paths. These commands run locally.

| Task | Evaluation source | Training source |
| --- | --- | --- |
| Symptom2Disease | MCE `test.jsonl` | `train.jsonl` and `--validation` with `val.jsonl` |
| MedCalc | Verified `test_data.csv` | v1.0.8 `train_data.csv` |
| HotpotQA | Distractor v1.1 development JSON array | `hotpot_train_v1.1.json` |
| MuSiQue | MuSiQue-Ans v1.0 development JSONL | MuSiQue-Ans v1.0 training JSONL |
| WorkspaceBench | Model Multihop `items.json` or Wrong Intermediate `items_v4.json` | Matching task bank and reader prompts |

```bash
python -B prepare_data.py --out ../inputs \
  --s2d "$S2D_TEST" --hotpotqa "$HP_DEV" --musique "$MU_DEV" --medcalc "$MED_TEST" \
  --wb-model-multihop "$MULTI_BANK" --wb-wrong-intermediate "$WRONG_BANK" \
  --wb-prompts "$READER_MANIFEST"
python -B evaluate.py audit --paths ../inputs/paths.json --out ../audit.json
```

To use existing exports, adapt [paths.example.json](../configs/paths.example.json) outside the repository and pass it to `evaluate.py audit --paths`. Paths are relative to that JSON file. Preserve the [ordered splits](../configs/splits.json) and pair each input with the corresponding gold or prompt row.

Use `train.py prepare` for training and validation files. This example rebuilds Symptom2Disease.

```bash
python -B train.py prepare --dataset s2d --source "$S2D_TRAIN" \
  --validation "$S2D_VAL" --out ../s2d_inputs
python -B train.py audit --job s2d_main --paths ../s2d_inputs/training.json
```

WorkspaceBench reconstruction requires the original reader prompt manifest with `--wb-prompts` for evaluation or `--prompts` for training. The task banks alone lack those prompts. The included paired files are ready to use.

</details>

## Attribution and changes

The upstream terms below apply to the corresponding data. Preserve attribution and applicable share-alike terms when redistributing an adapted subset. The subsets use the split names and serialization required by the evaluation and optimization code.

| Source | Changes in the benchmark export | Terms |
| --- | --- | --- |
| Gretel, [Symptom to Diagnosis](https://huggingface.co/datasets/gretelai/symptom_to_diagnosis), via the [MCE symptom diagnosis artifact](https://github.com/metaevo-ai/mce-artifact/tree/c63300daef93404e22e2569b3d08e72843e7123b/env/symptom_diagnosis/data) | Retained the artifact's ordered train, validation and test rows. The validation filename is normalized. The loader assigns split-specific IDs. | [Apache 2.0](s2d/LICENSE) |
| [MedCalc-Bench-Verified](https://huggingface.co/datasets/nsk7153/MedCalc-Bench-Verified), nsk7153, [pinned release](https://huggingface.co/datasets/nsk7153/MedCalc-Bench-Verified/tree/47efd4ad80e67bb508bde1f3939326e012924b38) | Selected training and validation rosters from the v1.0.8 training CSV. Converted the verified test CSV and retained calculator, category and scoring fields. | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Yang et al., [HotpotQA](https://hotpotqa.github.io/), 2018 | Used the [pinned distractor version](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab/distractor). Train and validation come from the training split. Test comes from the development split. Numbered sentences and stored scoring labels separately. | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Trivedi et al., [MuSiQue](https://github.com/StonyBrookNLP/musique), 2022 | Selected train and validation from the [MuSiQue-Ans v1.0 training file](https://huggingface.co/datasets/bdsaglam/musique/tree/22873a405dd809893b22ada0b499299fb612d2df) and test from the development file. Formatted passages and retained aliases and support indices. | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Camila Blank, [WorkspaceBench](https://github.com/camila-blank/workspace-bench/tree/9c2eefb57d9c0163672333015c2fe3549fa3d16b), 2026 | Selected the two task banks and paired their ordered item records with the corresponding reader prompts. No judge responses are included. | [MIT](../vendor/LICENSE) · [Upstream notice](https://github.com/camila-blank/workspace-bench/blob/9c2eefb57d9c0163672333015c2fe3549fa3d16b/NOTICE.md) |

The medical records are research benchmark inputs. Do not commit downloaded patient notes or use the benchmark scores as evidence of clinical suitability.
