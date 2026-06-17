"""
model_loader.py — Singleton model loader for the YOLOv11 detector.

Responsibilities
----------------
* Resolve the target compute device (CUDA → MPS → CPU).
* Download / cache the YOLO model via the Ultralytics API.
* Expose a single ``load_model()`` helper so the rest of the codebase
  never has to worry about device selection or repeated instantiation.

Notes
-----
* The module keeps one loaded model in a module-level cache so that
  calling ``load_model()`` multiple times within the same process is free.
* Thread safety: ``load_model()`` is wrapped with a ``threading.Lock``
  so that concurrent first calls don't race and load the model twice.
"""
import logging
import threading
from pathlib import Path

import torch
from ultralytics import YOLO

from detector.config import DetectorConfig

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Module-level model cache (singleton per process)                            #
# --------------------------------------------------------------------------- #
_model_cache: dict[str, YOLO] = {}
_cache_lock = threading.Lock()


# --------------------------------------------------------------------------- #
# Public API                                                                   #
# --------------------------------------------------------------------------- #

def resolve_device(requested: str = "auto") -> str:
    """
    Return the best available PyTorch device string.

    Parameters
    ----------
    requested:
        ``'auto'`` auto-selects CUDA → MPS → CPU.
        Any other value is returned as-is after a basic sanity-check.

    Returns
    -------
    str
        A device string understood by PyTorch / Ultralytics
        (e.g. ``'cuda:0'``, ``'mps'``, ``'cpu'``).
    """
    if requested == "auto":
        if torch.cuda.is_available():
            device = "cuda:0"
            logger.info("GPU detected — using CUDA (%s).", torch.cuda.get_device_name(0))
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            device = "mps"
            logger.info("Apple Silicon GPU detected — using MPS.")
        else:
            device = "cpu"
            logger.info("No GPU found — falling back to CPU.")
        return device

    # Explicit device requested — validate it is usable.
    if requested.startswith("cuda") and not torch.cuda.is_available():
        logger.warning(
            "CUDA was requested but is not available. Falling back to CPU."
        )
        return "cpu"
    if requested == "mps" and not (
        hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
    ):
        logger.warning("MPS was requested but is not available. Falling back to CPU.")
        return "cpu"

    return requested


def load_model(config: DetectorConfig | None = None) -> tuple[YOLO, str]:
    """
    Load (or return cached) YOLO model according to *config*.

    Parameters
    ----------
    config:
        Detector configuration. If ``None``, a default ``DetectorConfig``
        is instantiated.

    Returns
    -------
    tuple[YOLO, str]
        ``(model, device_string)`` — the loaded YOLO model and the device
        it was loaded onto.

    Raises
    ------
    FileNotFoundError
        If *config.model_path* looks like a local file path but the file
        does not exist AND Ultralytics cannot download it.
    RuntimeError
        If the model fails to load for any other reason.
    """
    if config is None:
        config = DetectorConfig()

    device = resolve_device(config.device)
    cache_key = f"{config.model_path}::{device}"

    with _cache_lock:
        if cache_key in _model_cache:
            logger.debug("Returning cached model for key '%s'.", cache_key)
            return _model_cache[cache_key], device

        logger.info(
            "Loading YOLO model '%s' on device '%s' …", config.model_path, device
        )

        model_path = Path(config.model_path)
        if model_path.suffix in {".pt", ".onnx", ".engine"} and not model_path.exists():
            # Ultralytics will attempt to download if it's a hub name like "yolo11n.pt"
            logger.info(
                "Model file '%s' not found locally — Ultralytics will attempt download.",
                config.model_path,
            )

        try:
            model = YOLO(str(config.model_path))
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load YOLO model '{config.model_path}': {exc}"
            ) from exc

        _model_cache[cache_key] = model
        logger.info("Model loaded and cached (key='%s').", cache_key)
        return model, device


def clear_model_cache() -> None:
    """
    Evict all cached models from memory.

    Useful in long-running processes (e.g. during testing) where you need
    to swap models between runs.
    """
    with _cache_lock:
        _model_cache.clear()
    logger.info("Model cache cleared.")
