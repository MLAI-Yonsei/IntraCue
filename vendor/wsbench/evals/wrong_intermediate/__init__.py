from pathlib import Path

from wsbench.judge_config import JudgeConfig
from wsbench.registry import EvalSpec, register

from . import judge
from .prompts import FLAT_TYPES, MULTI_SELECT, PROMPT_VERSION, TASK_NOTE

SPEC = register(
    EvalSpec(
        name="wrong_intermediate",
        title="Wrong-intermediate multihop",
        group="basic",
        bank=Path("evals/wrong_intermediate/items_v4.json"),
        judge=JudgeConfig(prompt_version=PROMPT_VERSION),
        metric="pass_rate",
        higher_is_better=True,
        run=judge.run,
        calls_per_arm="≈ 0.2k (summary: 100 digests + 100 MC calls; native ≈ 1.1k)",

        min_full_positions=9,
        full_contiguous=True,
        task_note=TASK_NOTE,
        flat_types=FLAT_TYPES,
        multi_select=MULTI_SELECT,
        not_in_macro="",
    )
)
