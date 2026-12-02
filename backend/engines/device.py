import logging
from dataclasses import dataclass

import ctranslate2

log = logging.getLogger(__name__)

# Best compute type per device: int8 weights on CPU, int8 weights + fp16 math on GPU.
_DEFAULT_COMPUTE = {"cpu": "int8", "cuda": "int8_float16"}


@dataclass(frozen=True)
class DeviceChoice:
    device: str  # "cpu" | "cuda"
    compute_type: str


def resolve_device(requested: str = "auto", compute_type: str = "auto") -> DeviceChoice:
    """Pick the device. 'auto' = GPU if CUDA sees one, else CPU."""
    gpu_count = ctranslate2.get_cuda_device_count()
    if requested == "cuda" and gpu_count == 0:
        raise RuntimeError("STT_DEVICE=cuda but no CUDA device is visible")
    device = "cuda" if requested in ("auto", "cuda") and gpu_count > 0 else "cpu"
    ctype = _DEFAULT_COMPUTE[device] if compute_type == "auto" else compute_type
    if ctype not in ctranslate2.get_supported_compute_types(device):
        log.warning("compute_type %s not supported on %s, using default", ctype, device)
        ctype = _DEFAULT_COMPUTE[device]
    return DeviceChoice(device, ctype)
