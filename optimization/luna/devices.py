from collections import Counter

from intracue.memory import require
from optimization.engine import Engine


def workspace_engine(model, adapter, device):
    import torch

    require(device in ("single", "auto"), "Unknown GPU placement")
    count = torch.cuda.device_count()
    require(count > 0, "No CUDA devices visible")
    if device == "single":
        require(count == 1, "Select one GPU or use --device auto for multiple GPUs")
    for index in range(count):
        with torch.cuda.device(index):
            require(torch.cuda.is_bf16_supported(), f"BF16 unavailable on CUDA device {index}")
    torch.set_num_threads(1)
    engine = Engine("s2d_main", model, adapter, device=device)
    engine.workspace_records = True
    sizes = Counter()
    for parameter in engine.net.parameters():
        sizes[str(parameter.device)] += parameter.numel() * parameter.element_size()
    engine.info["parameter_bytes_by_device"] = dict(sorted(sizes.items()))
    return engine
