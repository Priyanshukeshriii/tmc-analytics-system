"""
config_loader.py — JSON file I/O for intersection ROI configurations.

Responsibilities
----------------
* Discover all ``*.json`` intersection config files in a directory.
* Load a single file or all files at once.
* Save / overwrite a configuration file atomically (write to tmp → rename).
* Delete a configuration file.

The loader is intentionally *stateless* — it does not cache anything.
Caching and validation are handled by ``IntersectionManager``.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Default directory for intersection configs (relative to backend/)
DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent / "intersections"


class ConfigLoader:
    """
    Low-level JSON file I/O for intersection configurations.

    Parameters
    ----------
    config_dir:
        Directory that contains (or will contain) ``*.json`` intersection
        config files.  Created automatically if it does not exist.
    """

    def __init__(self, config_dir: str | Path | None = None) -> None:
        self._config_dir = Path(config_dir) if config_dir else DEFAULT_CONFIG_DIR
        self._config_dir.mkdir(parents=True, exist_ok=True)
        logger.info("ConfigLoader initialised | dir=%s", self._config_dir)

    # ------------------------------------------------------------------ #
    # Properties                                                           #
    # ------------------------------------------------------------------ #

    @property
    def config_dir(self) -> Path:
        return self._config_dir

    # ------------------------------------------------------------------ #
    # Read operations                                                      #
    # ------------------------------------------------------------------ #

    def list_ids(self) -> list[str]:
        """
        Return sorted list of intersection IDs (filename stems) found
        in the config directory.

        Example
        -------
        If the directory contains ``main_st.json`` and ``oak_ave.json``,
        this returns ``["main_st", "oak_ave"]``.
        """
        ids = sorted(
            p.stem for p in self._config_dir.glob("*.json")
        )
        return ids

    def load(self, intersection_id: str) -> dict[str, Any]:
        """
        Load and return the raw JSON dict for a single intersection.

        Raises
        ------
        FileNotFoundError
            If no config file exists for the given *intersection_id*.
        json.JSONDecodeError
            If the file contains invalid JSON.
        """
        path = self._resolve_path(intersection_id)
        if not path.exists():
            raise FileNotFoundError(
                f"No intersection config found for '{intersection_id}' "
                f"at {path}"
            )
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.debug("Loaded intersection '%s' from %s", intersection_id, path)
        return data

    def load_all(self) -> dict[str, dict[str, Any]]:
        """
        Load every ``*.json`` file in the config directory.

        Returns
        -------
        dict[str, dict]
            Mapping of ``intersection_id`` → parsed JSON dict.
        """
        result: dict[str, dict[str, Any]] = {}
        for iid in self.list_ids():
            try:
                result[iid] = self.load(iid)
            except (json.JSONDecodeError, FileNotFoundError) as exc:
                logger.warning("Skipping invalid config '%s': %s", iid, exc)
        return result

    # ------------------------------------------------------------------ #
    # Write operations                                                     #
    # ------------------------------------------------------------------ #

    def save(self, intersection_id: str, data: dict[str, Any]) -> Path:
        """
        Atomically write *data* as JSON to ``<intersection_id>.json``.

        Uses a temporary file + rename so that a crash mid-write never
        leaves a half-written file on disk.

        Returns
        -------
        Path
            Absolute path to the saved file.
        """
        target = self._resolve_path(intersection_id)
        fd, tmp_path = tempfile.mkstemp(
            suffix=".json",
            dir=str(self._config_dir),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            # Atomic rename (same filesystem)
            os.replace(tmp_path, target)
        except Exception:
            # Clean up temp file on failure
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

        logger.info("Saved intersection '%s' → %s", intersection_id, target)
        return target

    def delete(self, intersection_id: str) -> None:
        """
        Delete the config file for *intersection_id*.

        Raises
        ------
        FileNotFoundError
            If the file does not exist.
        """
        path = self._resolve_path(intersection_id)
        if not path.exists():
            raise FileNotFoundError(
                f"Cannot delete: no config found for '{intersection_id}'"
            )
        path.unlink()
        logger.info("Deleted intersection '%s' (%s)", intersection_id, path)

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _resolve_path(self, intersection_id: str) -> Path:
        """Return the full path for a given intersection ID."""
        return self._config_dir / f"{intersection_id}.json"
