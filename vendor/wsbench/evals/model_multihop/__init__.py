from pathlib import Path

from wsbench.judge_config import JudgeConfig
from wsbench.registry import EvalSpec, register

from . import judge
from .prompts import PROMPT_VERSION, TASK_NOTE

SPEC = register(
    EvalSpec(
        name="model_multihop",
        title="Model-specific multihop",
        group="model_specific",
        bank=Path("evals/model_multihop/items.json"),

        judge=JudgeConfig(
            prompt_version=PROMPT_VERSION,
            reasoning={"anthropic_effort": "default"},
            aux_models={judge.FALLBACK_ROLE: "claude-sonnet-5-5"},
        ),
        metric="pass_rate",
        higher_is_better=True,
        run=judge.run,
        calls_per_arm=(
            "summary: 283 items x read layers per-layer digests + 283 MC calls; native: "
            "283 x (layers + 1) summarizer + concept-judge call pairs"
        ),
        sources="",

        min_full_positions=16,
        full_contiguous=True,
        task_note=TASK_NOTE,
        item_task_notes=judge.item_task_notes,
    )
)
