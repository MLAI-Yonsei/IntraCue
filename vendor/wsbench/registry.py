import copy
import functools
import importlib
import json
import os
import pkgutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsbench.judge_config import JudgeConfig, ResolvedJudge
from wsbench.results import FamilyResult


REPO_ROOT = Path(__file__).resolve().parents[2]
FAMILIES: dict[str, "EvalSpec"] = {}
BANK_ROOT_ENV = "WSB_BANK_ROOT"
BANK_FILE_ENV_PREFIX = "WSB_BANK_FILE_"


LEGACY_FAMILY_NAMES: dict[str, str] = {
    "introspection_inject": "introspection",
    "cutoff_confab": "knowledge_cutoff",

    "dm_category_default": "model_specific_directed_modulation",
    "directed_modulation_obscure": "model_specific_directed_modulation",
    "wrong_bridge": "wrong_intermediate",


    "multihop_mt_v2": "multihop_mt",
}


HASH_FAMILY_NAMES: dict[str, str] = {
    "wrong_intermediate": "wrong_bridge",
    "multihop_mt": "multihop_mt_v2",
}


REUSED_FAMILY_KEYS: dict[str, tuple[str, tuple[str, ...]]] = {


    "multihop_mt": ("multihop_mt_regex", ("mh2-mc-", "mt-regex-2026-10-30+md+fz")),
}


REMOVED_FAMILIES: dict[str, str] = {
    "ttt": "removed 2026-10-26 (#97): too close to next-token prediction",
    "ttt_move": "removed 2026-10-26 (#97): too close to next-token prediction",
    "brew_intermediates": "removed 2026-10-29 (plan 0029): the prompt alone solves it",
    "wrong_bridge_true": (
        "removed 2026-10-30 (Camila, plan 0050): not part of the benchmark; wrong_intermediate "
        "reports the true-bridge pick as true_bridge_rate"
    ),
    "hallucination": "removed 2026-10-30 (plan 0040): replaced by HallucinationBench "
    "(github.com/camila-blank/hallucination-bench); its index is reported in WSB "
    "(README §HallucinationBench)",
    "multihop_mt_regex": (
        "removed 2026-10-30: superseded by multihop_mt_v2 (Camila), which has been keyed "
        "multihop_mt since 2026-11-04; this family was keyed multihop_mt until then"
    ),
    "medical_diagnosis": "removed 2026-10-31 (Camila, plan 0058): taken out of the benchmark",
    "medical_diagnosis_alt": "removed 2026-10-31 (Camila, plan 0058): taken out of the "
    "benchmark with medical_diagnosis",
    "unverbalized_hint": "removed 2026-11-07 (Camila, plan 0081): outdated; retired since "
    "2026-10-31 (plan 0058)",
}


RETIRED_FAMILIES: dict[str, str] = {}


def canonical(name: str) -> str:
    return LEGACY_FAMILY_NAMES.get(name, name)


def legacy_names(name: str) -> list[str]:
    return [old for old, new in LEGACY_FAMILY_NAMES.items() if new == name]


def lookup_names(name: str) -> list[str]:
    old = legacy_names(name)
    return [*old, name] if name in REUSED_FAMILY_KEYS else [name, *old]


def stored_family(family: str, prompt_version: str | None) -> str:
    reused = REUSED_FAMILY_KEYS.get(family)
    if reused and not str(prompt_version or "").startswith(reused[1]):
        return reused[0]
    return family


def hash_name(name: str) -> str:
    return HASH_FAMILY_NAMES.get(name, name)


def family_dir(root: Path, name: str) -> Path:
    for key in lookup_names(name):
        if (path := Path(root) / key).exists():
            return path
    return Path(root) / name


def bank_path(family: str) -> Path:
    family = canonical(family)
    one = os.environ.get(BANK_FILE_ENV_PREFIX + family.upper()) or next(
        (
            v
            for old in legacy_names(family)
            if (v := os.environ.get(BANK_FILE_ENV_PREFIX + old.upper()))
        ),
        None,
    )
    if one:
        path = Path(one) if Path(one).is_absolute() else REPO_ROOT / one
        if not path.is_file():
            raise SystemExit(f"{BANK_FILE_ENV_PREFIX}{family.upper()}={one}: no such bank file")
        return path
    root = os.environ.get(BANK_ROOT_ENV)
    if root:
        base = Path(root) if Path(root).is_absolute() else REPO_ROOT / root


        path = next(
            (p for key in lookup_names(family) if (p := base / f"{key}.json").exists()),
            base / f"{family}.json",
        )
        if not path.exists():
            raise SystemExit(f"{BANK_ROOT_ENV}={root} has no bank for {family!r} ({path})")
        return path
    return REPO_ROOT / _spec_for_bank(family).bank


def frozen_bank_path(family: str) -> Path:
    return REPO_ROOT / _spec_for_bank(family).bank


def bank_root() -> Path | None:
    root = os.environ.get(BANK_ROOT_ENV)
    if not root:
        return None
    return Path(root) if Path(root).is_absolute() else REPO_ROOT / root


def resource_path(family: str, name: str) -> Path:
    return REPO_ROOT / "evals" / family / name


def overlay_path(family: str, name: str) -> Path | None:
    root = bank_root()
    if root is None:
        return None
    family = canonical(family)
    return next(
        (hit for key in lookup_names(family) if (hit := _overlay_at(str(root), key, name))), None
    )


@functools.cache
def _overlay_at(root: str, family: str, name: str) -> Path | None:
    path = Path(root) / family / name
    return path if path.is_file() else None


def merge_overlay(
    base: Any, over: Any, keys: Iterable[str], *, where: str = "overlay"
) -> tuple[Any, frozenset[str]]:
    out = copy.deepcopy(base)
    added: set[str] = set()
    for path in keys:
        parts = path.split(".")
        src: Any = over
        for p in parts:
            src = src.get(p) if isinstance(src, Mapping) else None
        if src is None:
            continue
        dst = out
        for p in parts[:-1]:
            dst = dst.setdefault(p, {})
            if not isinstance(dst, dict):
                raise SystemExit(f"{where}: {path} shape differs from the registered file")
        reg = dst.get(parts[-1])
        if not isinstance(src, (list, Mapping)):
            raise SystemExit(f"{where}: {path!r} must be a map or a list")
        if reg is not None and isinstance(reg, list) != isinstance(src, list):
            raise SystemExit(f"{where}: {path} shape differs from the registered file")
        if reg is not None and not isinstance(reg, (list, Mapping)):
            raise SystemExit(f"{where}: {path} shape differs from the registered file")
        if isinstance(src, list):
            have_l = list(dst.get(parts[-1]) or [])
            new = [x for x in src if x not in have_l]
            dst[parts[-1]] = have_l + new
            added |= {f"{path}/{x}" for x in new}
            continue
        have = dst.setdefault(parts[-1], {})
        for k, v in src.items():
            if k in have:
                if have[k] != v:
                    raise SystemExit(
                        f"{where}: {path}/{k} differs from the registered entry (an overlay "
                        "only adds entries; registered keys resolve to registered entries)"
                    )
                continue
            have[k] = v
            added.add(f"{path}/{k}")
    return out, frozenset(added)


_RESOURCE_CACHE: dict[tuple[str, str, tuple[str, ...]], tuple[Any, frozenset[str]]] = {}


def load_resource(
    family: str, name: str, keys: Iterable[str], *, registered: Path | None = None
) -> tuple[Any, frozenset[str]]:
    reg = registered if registered is not None else resource_path(family, name)
    over = overlay_path(family, name)
    ks = tuple(keys)
    key = (str(reg), str(over or ""), ks)
    if key not in _RESOURCE_CACHE:
        base = json.loads(reg.read_text(encoding="utf-8")) if reg.is_file() else {}
        if over is None:
            _RESOURCE_CACHE[key] = (base, frozenset())
        else:
            data = json.loads(over.read_text(encoding="utf-8"))
            _RESOURCE_CACHE[key] = merge_overlay(base, data, ks, where=str(over))
    return _RESOURCE_CACHE[key]


def registered_ids(family: str) -> frozenset[str]:
    return _registered_ids(_frozen_bank_str(family))


@functools.cache
def _frozen_bank_str(family: str) -> str:
    return str(frozen_bank_path(family))


@functools.cache
def _registered_ids(path: str) -> frozenset[str]:
    from wsbench.banks import label_of

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("items", [])
    out = set()
    for it in items:
        if it.get("name"):
            out.add(label_of(str(it["name"])))
        elif it.get("id"):
            out.add(str(it["id"]))
    return frozenset(out)


def registered_values(family: str, field_name: str) -> frozenset[str]:
    return _registered_values(_frozen_bank_str(family), field_name)


@functools.cache
def _registered_values(path: str, field_name: str) -> frozenset[str]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("items", [])
    return frozenset(str(it[field_name]) for it in items if it.get(field_name) is not None)


def adapted_only(family: str, item_id: str) -> bool:
    return bank_root() is not None and str(item_id) not in registered_ids(family)


def _spec_for_bank(family: str) -> "EvalSpec":
    family = canonical(family)
    if family not in FAMILIES:
        load_all()
    if family in FAMILIES:
        return FAMILIES[family]
    try:
        spec = importlib.import_module(f"wsbench.evals.{family}").SPEC
    except (ImportError, AttributeError):
        raise SystemExit(f"no registered bank for family {family!r}") from None
    return spec


@dataclass
class JudgeArgs:

    readouts: Path
    out: Path
    judge: ResolvedJudge
    layers: list[int] | None
    items: list[str] | None
    limit: int
    allow_missing: bool
    concurrency: int
    rpm: float
    dry_run: bool
    aux_models: Mapping[str, str] = field(default_factory=dict)
    extra: dict[str, str] = field(default_factory=dict)
    scope: str = ""


@dataclass(frozen=True)
class EvalSpec:
    name: str
    title: str
    group: str

    bank: Path
    judge: JudgeConfig
    metric: str
    higher_is_better: bool
    run: Callable[[JudgeArgs], FamilyResult]
    calls_per_arm: str = ""
    sources: str = ""


    scorer: str = ""


    superseded_by: str = ""


    not_in_macro: str = ""


    macro_gate: Callable[[], str] | None = None


    item_ids: Callable[[], list[str]] | None = None


    min_full_positions: int = 2
    full_contiguous: bool = True


    task_note: str = ""
    item_task_notes: Callable[[], Mapping[str, str]] | None = None


    flat_types: tuple[str, ...] = ()
    multi_select: bool = False


    targets_judge: bool = False


def register(spec: EvalSpec) -> EvalSpec:
    if spec.name in FAMILIES:
        raise ValueError(f"family {spec.name!r} is already registered")
    FAMILIES[spec.name] = spec
    return spec


def get(name: str) -> EvalSpec:
    try:
        return FAMILIES[name]
    except KeyError:
        known = ", ".join(sorted(FAMILIES)) or "(none)"
        raise KeyError(f"unknown family {name!r}; known families: {known}") from None


def load_all() -> None:
    import wsbench.evals as evals_pkg

    for mod in pkgutil.iter_modules(evals_pkg.__path__):
        importlib.import_module(f"wsbench.evals.{mod.name}")


def superseded() -> dict[str, str]:
    load_all()
    return {s.name: s.superseded_by for s in FAMILIES.values() if s.superseded_by}


def macro_reason(spec: EvalSpec) -> str:
    if spec.not_in_macro or spec.macro_gate is None:
        return spec.not_in_macro
    return spec.macro_gate()


def not_in_macro() -> dict[str, str]:
    load_all()
    reasons = {s.name: macro_reason(s) for s in FAMILIES.values()}
    return {name: why for name, why in reasons.items() if why}


def drop_superseded(names: Iterable[str]) -> list[str]:
    sup = superseded()
    return [n for n in names if n not in sup and n not in RETIRED_FAMILIES]
