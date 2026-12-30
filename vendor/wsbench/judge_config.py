from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from wsbench.llm import route

DEFAULT_JUDGE = "claude-opus-5-5"
DEFAULT_REASONING = {"effort": "minimal"}
ANTHROPIC_REASONING_KEYS = frozenset({"anthropic_effort"})
ENV_OVERRIDE = "WSBENCH_JUDGE_MODEL"


@dataclass(frozen=True)
class JudgeConfig:
    model: str = DEFAULT_JUDGE
    prompt_version: str = "v1"
    reasoning: dict | None = None
    aux_models: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResolvedJudge:
    model: str
    reasoning: dict | None
    pinned: bool
    source: Literal["flag", "env", "family"]


def resolve(
    config: JudgeConfig, *, flag: str | None = None, env: Mapping[str, str] | None = None
) -> ResolvedJudge:
    env = env or {}
    env_model = env.get(ENV_OVERRIDE, "")
    if flag:
        model, source = flag, "flag"
    elif env_model:
        model, source = env_model, "env"
    else:
        model, source = config.model, "family"


    is_anthropic = route(model) == "anthropic"
    kept = {
        k: v
        for k, v in (config.reasoning or {}).items()
        if (k in ANTHROPIC_REASONING_KEYS) == is_anthropic
    }
    reasoning: dict | None = kept or (None if is_anthropic else dict(DEFAULT_REASONING))
    return ResolvedJudge(
        model=model, reasoning=reasoning, pinned=model == config.model, source=source
    )
