"""Cleanup of captured artifacts from a proxy-owned ComfyUI filesystem."""
from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from .runtime import ManagedComfyUIConfig
from .validation import is_link_like


def managed_artifact_root(config: ManagedComfyUIConfig, kind: str) -> Path | None:
    """Mirror ComfyUI's directory flags without trusting a workflow or history."""
    if not config.enabled or kind not in {"temp", "output"}:
        return None
    arguments = config.arguments
    working = Path(config.working_directory or Path.cwd())

    def argument_path(flag: str) -> Path | None:
        for index, argument in enumerate(arguments):
            if argument == flag:
                value = arguments[index + 1]
            elif argument.startswith(flag + "="):
                value = argument.split("=", 1)[1]
            else:
                continue
            path = Path(value)
            return path if path.is_absolute() else working / path
        return None

    try:
        explicit = argument_path("--" + kind + "-directory")
        if explicit is not None:
            # ComfyUI appends /temp to --temp-directory, but not /output.
            return (explicit / "temp" if kind == "temp" else explicit).resolve()
        base = argument_path("--base-directory")
        if base is None and config.script:
            script = Path(config.script)
            base = (script if script.is_absolute() else working / script).resolve().parent
        return (base / kind).resolve() if base is not None else None
    except (IndexError, OSError, ValueError):
        return None


def captured_artifact_path(root: Path, artifact: dict, captured: Path) -> Path | None:
    """Require a contained regular file with the exact bytes already captured."""
    filename = artifact.get("filename", "")
    subfolder = artifact.get("subfolder", "")
    if not isinstance(filename, str) or not isinstance(subfolder, str):
        return None
    name = PurePosixPath(filename)
    windows_name = PureWindowsPath(filename)
    folder = PurePosixPath(subfolder)
    windows_folder = PureWindowsPath(subfolder)
    if (not filename or filename in {".", ".."} or len(name.parts) != 1 or
            len(windows_name.parts) != 1 or name.is_absolute() or windows_name.drive or
            windows_name.root or folder.is_absolute() or windows_folder.drive or
            windows_folder.root or ".." in folder.parts or ".." in windows_folder.parts or
            "\\" in subfolder or ":" in filename or ":" in subfolder):
        return None
    try:
        root = root.resolve(strict=True)
        target = root / folder / filename
        current = target
        while current != root:
            if is_link_like(current):
                return None
            current = current.parent
        resolved = target.resolve(strict=True)
        resolved.relative_to(root)
        if not resolved.is_file() or not captured.is_file() or captured.stat().st_size == 0:
            return None
        if resolved == captured.resolve() or resolved.stat().st_size != captured.stat().st_size:
            return None

        def digest(path):
            result = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(64 * 1024), b""):
                    result.update(chunk)
            return result.digest()

        if digest(resolved) != digest(captured):
            return None
        return resolved
    except (OSError, ValueError):
        return None


def remove_captured_artifact(root: Path, artifact: dict, captured: Path) -> None:
    """Best effort; cleanup never invalidates a durably captured result."""
    target = captured_artifact_path(root, artifact, captured)
    if target is not None:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
