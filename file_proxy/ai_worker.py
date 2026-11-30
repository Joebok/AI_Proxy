"""One immutable AI request, executed by a trusted provider registration."""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import socket
from urllib.request import Request, urlopen
from uuid import uuid4

from .models import iso_utc, utc_now
from .validation import is_link_like, validate_relative_reference


class ProviderError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def write_json(path: Path, value) -> None:
    temporary = path.with_name("." + path.name + "." + uuid4().hex + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    _retry_permission_error(lambda: os.replace(temporary, path))


def _write_stats_error_marker(runtime_dir: Path, message: str | None) -> None:
    marker = runtime_dir / "ollama-stats-error.txt"
    def write_marker() -> None:
        try:
            if message:
                marker.write_text(message[:500], encoding="utf-8")
            else:
                marker.unlink(missing_ok=True)
        except OSError:
            pass
    threading.Thread(target=write_marker, daemon=True).start()


def _retry_permission_error(operation, timeout_seconds: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    delay = 0.05
    while True:
        try:
            operation()
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)


def save_submission(root, submission):
    local = os.environ.get("AI_PROXY_RUNTIME_DIR")
    metadata = {key: submission.get(key) for key in ("prompt_id", "settled", "phase")}
    metadata.update(job_id=root.name, reason="Native ComfyUI submission requires settlement")
    state = os.environ.get("AI_PROXY_EXECUTION_STATE")
    if state:
        write_json(Path(state).with_suffix(".submission.json"), metadata)
    if local:
        guard = Path(local) / "unsettled_comfyui.json"
        if not submission["settled"]:
            write_json(guard, metadata)
        elif is_link_like(guard):
            # Leave link-like guard evidence for the proxy to fail closed on.
            pass
        elif guard.is_file():
            try:
                saved = json.loads(guard.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                # Preserve unreadable safety evidence for proxy-side recovery.
                saved = None
            if isinstance(saved, dict) and saved.get("job_id") == root.name:
                _retry_permission_error(guard.unlink)
    write_json(root / "comfyui_submission.json", submission)


def local_file(root: Path, name: str) -> Path:
    # Reuse the envelope path contract; neither prompts nor outputs choose host paths.
    validate_relative_reference(root, name)
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("AI artifact escapes its job")
    return path


def http_json(url: str, value=None, timeout=60):
    data = json.dumps(value).encode() if value is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"},
                  method="POST" if data is not None else "GET")
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


def validate_structure(value, schema, location="answer"):
    """Validate the structural JSON-schema contract used by provider requests."""
    if schema is True:
        return
    if schema is False:
        raise ValueError(f"{location} is forbidden by its schema")
    for choice in ("anyOf", "oneOf"):
        if choice in schema:
            valid = 0
            for alternative in schema[choice]:
                try:
                    validate_structure(value, alternative, location)
                    valid += 1
                except ValueError:
                    pass
            if not valid or (choice == "oneOf" and valid != 1):
                raise ValueError(f"{location} does not satisfy {choice}")
    types = {"object": dict, "array": list, "string": str, "boolean": bool,
             "integer": int, "number": (int, float), "null": type(None)}
    requested = schema.get("type")
    if requested:
        accepted = requested if isinstance(requested, list) else [requested]
        if not any(isinstance(value, types[kind]) and not (kind in {"number", "integer"} and isinstance(value, bool)) for kind in accepted):
            raise ValueError(f"{location} has the wrong JSON type")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{location} is outside its allowed values")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if set(schema.get("required", [])) - set(value):
            raise ValueError(f"{location} is missing required fields")
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError(f"{location} contains unexpected fields")
        for key, item in value.items():
            if key in properties:
                validate_structure(item, properties[key], location + "." + key)
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            raise ValueError(f"{location} has an invalid item count")
        if isinstance(schema.get("items"), (dict, bool)):
            for index, item in enumerate(value):
                validate_structure(item, schema["items"], f"{location}[{index}]")


def codex_executable() -> str:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        paths = list((Path(os.environ["LOCALAPPDATA"]) / "OpenAI/Codex/bin").glob("*/codex.exe"))
        if paths:
            return str(max(paths, key=lambda path: path.stat().st_mtime_ns))
    path = shutil.which("codex")
    if not path:
        raise RuntimeError("Codex CLI is unavailable on the AI_Proxy machine")
    return path


def run_codex(root, request, output, executable=None):
    prefix = executable if isinstance(executable, list) else [executable or codex_executable()]
    command = [*prefix, "-a", "never", "-s", "read-only", "-m",
               request["model"].removeprefix("codex:"), "-c",
               'model_reasoning_effort=' + json.dumps(request.get("options", {}).get("effort", "high")),
               "-C", str(root.resolve()), "exec", "--ignore-user-config", "--skip-git-repo-check",
               "--ephemeral", "--output-last-message", str(output.resolve())]
    if request.get("schema"):
        schema_path = root / ".response-schema.json"
        write_json(schema_path, request["schema"])
        command += ["--output-schema", str(schema_path.resolve())]
    for item in request.get("images", []):
        command += ["--image", str(local_file(root, item).resolve())]
    completed = subprocess.run(command, input=request.get("system", "") + "\n\n" + request["prompt"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=float(request.get("options", {}).get("timeout_seconds", 1800)),
                               check=False, shell=False)
    if completed.returncode:
        # CLI stderr may include the entire prompt. Surface only an error diagnostic.
        diagnostic = completed.stderr or completed.stdout or ""
        if "usage limit" in diagnostic.lower() or "quota exceeded" in diagnostic.lower():
            raise ProviderError("PROVIDER_QUOTA_EXCEEDED", "Codex usage limit reached. Retry explicitly when capacity is available.")
        errors = [line.strip() for line in diagnostic.splitlines() if line.strip().startswith("ERROR:")]
        message = errors[-1][:600] if errors else f"Codex exited with code {completed.returncode}."
        raise ProviderError("CODEX_EXECUTION_FAILED", message)
    if not output.is_file():
        raise ValueError("Codex did not publish its final answer")
    return {"provider": "codex", "effective_model": request["model"]}


def run_ollama(root, request, output, upstream):
    from .ollama_metrics import extract_metrics, sample_residency
    model = request["model"].removeprefix("ollama:")
    content = {"role": "user", "content": request["prompt"]}
    if request.get("images"):
        content["images"] = [base64.b64encode(local_file(root, name).read_bytes()).decode()
                             for name in request["images"]]
    messages = ([{"role": "system", "content": request["system"]}] if request.get("system") else []) + [content]
    options = request.get("options", {})
    payload = {"model": model, "messages": messages, "stream": False,
               "think": options.get("think", False), "keep_alive": options.get("keep_alive", "5m")}
    if request.get("schema"):
        payload["format"] = request["schema"]
    elif options.get("json_output"):
        payload["format"] = "json"
    payload["options"] = {key: options[key] for key in ("temperature", "num_predict", "num_ctx", "seed") if key in options}
    api = options.get("api", "chat")
    if api not in {"chat", "generate"}:
        raise ValueError("Ollama operation must be chat or generate")
    if api == "generate":
        payload.pop("messages")
        payload.update(prompt=request["prompt"], system=request.get("system", ""))
        if content.get("images"):
            payload["images"] = content["images"]
    dispatched = time.monotonic()
    request["_ollama_dispatched"] = True
    timeout = min(float(options.get("timeout_seconds", 7500)),
                  float(os.environ.get("AI_PROXY_OLLAMA_TIMEOUT_SECONDS", 300)))
    restart_path = Path(os.environ["AI_PROXY_EXECUTION_STATE"]).with_suffix(".ollama-restart.json") if os.environ.get("AI_PROXY_EXECUTION_STATE") else None
    for attempt in range(2):
        dispatched = time.monotonic()
        request["_ollama_dispatched"] = True
        try:
            answer = http_json(upstream.rstrip("/") + "/api/" + api, payload, timeout)
            break
        except (TimeoutError, socket.timeout) as exc:
            if restart_path is None:
                raise ProviderError("OLLAMA_TIMEOUT", f"Ollama exceeded {timeout:g} seconds.") from exc
            ack = restart_path.with_suffix(".ollama-restart.json.ack")
            ack.unlink(missing_ok=True)
            restart_path.write_text(json.dumps({"attempt": attempt + 1, "model": model}), encoding="utf-8")
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and not ack.is_file():
                time.sleep(0.1)
            if not ack.is_file():
                raise ProviderError("OLLAMA_RECOVERY_FAILED", "Timed out waiting for Ollama restart.") from exc
            status = ack.read_text(encoding="utf-8")
            ack.unlink(missing_ok=True)
            if status != "ready":
                raise ProviderError("OLLAMA_RECOVERY_FAILED", status[:400]) from exc
            if attempt:
                raise ProviderError("OLLAMA_TIMEOUT", f"Ollama exceeded {timeout:g} seconds twice.") from exc
    relay_ms = round((time.monotonic() - dispatched) * 1000)
    text = str(answer.get("response") or answer.get("message", {}).get("content") or "")
    output.write_text(text, encoding="utf-8")
    runtime = {"provider": "ollama", "requested_alias": model,
               "effective_alias": answer.get("model", model), "effective_model": answer.get("model", model)}
    runtime.update(extract_metrics(answer, request))
    runtime.update(sample_residency(upstream, model, runtime["effective_model"]))
    runtime["relay_ms"] = relay_ms
    return runtime


def run_comfyui(root, request, output, upstream):
    """Execute a packaged graph; ordered input bindings are explicit node/input pairs."""
    from copy import deepcopy
    from urllib.parse import urlencode
    upstream = upstream.rstrip("/")
    graph = deepcopy(request["workflow"])
    available = http_json(upstream + "/object_info")
    missing = {value.get("class_type") for value in graph.values()} - set(available)
    if missing:
        raise ValueError("ComfyUI is missing required nodes: " + ", ".join(sorted(missing)))
    for binding in request.get("bindings", []):
        path = local_file(root, binding["file"])
        boundary = "proxy" + uuid4().hex
        data = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode() + path.read_bytes()
        data += f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\nfalse\r\n--{boundary}--\r\n'.encode()
        req = Request(upstream + "/upload/image", data=data,
                      headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        with urlopen(req, timeout=60) as response:
            uploaded = json.load(response)
        image = "/".join(part for part in (uploaded.get("subfolder", ""), uploaded["name"]) if part)
        graph[str(binding["node"])]["inputs"][binding.get("input", "image")] = image
    # Persist exact submission identity before sending; an ambiguous submission is never replayed.
    prompt_id = str(uuid4())
    save_submission(root, {"prompt_id": prompt_id, "settled": False, "phase": "PREPARED", "workflow": graph})
    # Record the ambiguity boundary on local storage before sending the POST.
    local = os.environ.get("AI_PROXY_RUNTIME_DIR")
    dispatch = {"job_id": root.name, "prompt_id": prompt_id, "settled": False, "phase": "DISPATCHING"}
    if os.environ.get("AI_PROXY_EXECUTION_STATE"):
        write_json(Path(os.environ["AI_PROXY_EXECUTION_STATE"]).with_suffix(".submission.json"), dispatch)
    if local:
        write_json(Path(local) / "unsettled_comfyui.json", dispatch)
    accepted = http_json(upstream + "/prompt", {"prompt": graph, "prompt_id": prompt_id, "client_id": str(uuid4())})
    prompt_id = accepted.get("prompt_id", prompt_id)
    if not isinstance(prompt_id, str) or not prompt_id:
        raise ValueError("ComfyUI returned an invalid prompt identity; submission remains unresolved")
    save_submission(root, {"prompt_id": prompt_id, "settled": False, "phase": "ACCEPTED", "workflow": graph})
    deadline = time.monotonic() + float(request.get("options", {}).get("timeout_seconds", 7500))
    while time.monotonic() < deadline:
        entry = http_json(upstream + "/history/" + prompt_id).get(prompt_id)
        if entry:
            save_submission(root, {"prompt_id": prompt_id, "settled": True, "phase": "SETTLED", "workflow": graph})
            write_json(root / "comfyui_history.json", entry)
            status = entry.get("status", {})
            if status.get("status_str") not in {"success", "succeeded"}:
                failure = next((message[1] for message in status.get("messages", [])
                                if isinstance(message, list) and len(message) == 2
                                and message[0] == "execution_error" and isinstance(message[1], dict)), {})
                node = str(failure.get("node_id", "unknown"))[:80]
                kind = str(failure.get("exception_type", "execution error"))[:120]
                raise ProviderError("COMFYUI_EXECUTION_FAILED",
                                    f"ComfyUI failed at node {node} ({kind}). See comfyui_history.json for details.")
            images = [image for value in entry.get("outputs", {}).values() for image in value.get("images", [])]
            if not images:
                raise ValueError("ComfyUI returned no output image")
            with urlopen(upstream + "/view?" + urlencode(images[-1]), timeout=60) as response:
                contents = response.read()
            if not contents:
                raise ValueError("ComfyUI returned an empty output image")
            temporary = output.with_name("." + output.name + "-" + uuid4().hex)
            try:
                with temporary.open("wb") as handle:
                    handle.write(contents)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, output)
            finally:
                temporary.unlink(missing_ok=True)
            return {"provider": "comfyui", "effective_model": request["model"], "prompt_id": prompt_id}
        time.sleep(1)
    raise TimeoutError("ComfyUI settlement timed out; submission identity retained")


def legacy_request(root, ask, provider):
    """Read already-published text envelopes without rewriting immutable inputs."""
    return {"version": 1, "provider": provider,
            "model": ask.get("model") or ask.get("ollama_model", ""),
            "prompt": local_file(root, ask["prompt_file"]).read_text(encoding="utf-8"),
            "system": ask.get("ollama_request_options", {}).get("system", ""),
            "images": ask.get("image_files", []), "schema": ask.get("response_schema"),
            "output": ask.get("expected_output", "answer.json"),
            "options": {"think": ask.get("ollama_think", False), "temperature": ask.get("ollama_temperature", 0.2)}}


def execute(root: Path, provider: str, *, codex=None, ollama=None, comfyui=None) -> bool:
    result = {"version": 1, "ask_id": root.name, "worker_id": "ai-proxy-" + provider,
              "started_at": iso_utc(utc_now())}
    try:
        ask = json.loads((root / "ask_manifest.json").read_text(encoding="utf-8"))
        path = root / "ai_request.json"
        request = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else legacy_request(root, ask, provider)
        result.update(ask_id=ask["ask_id"], asset_id=ask.get("asset_id"), source_ask_id=ask.get("source_ask_id", ""),
                      expected_output=request.get("output", "answer.json"), ollama_attempt_id=ask.get("ollama_attempt_id", ask["ask_id"]),
                      requested_model=request.get("model", ""))
        if request.get("version") != 1 or request.get("provider") != provider:
            raise ValueError("Request version/provider does not match trusted worker")
        output = local_file(root, result["expected_output"])
        if provider == "codex":
            runtime = run_codex(root, request, output, codex)
        elif provider == "ollama":
            runtime = run_ollama(root, request, output, ollama or os.environ.get("AI_PROXY_OLLAMA_UPSTREAM", "http://127.0.0.1:11434"))
            if not output.read_text(encoding="utf-8").strip():
                raise ValueError("Ollama returned no answer")
        else:
            runtime = run_comfyui(root, request, output, comfyui or os.environ.get("AI_PROXY_COMFYUI_UPSTREAM", "http://127.0.0.1:8188"))
        if request.get("schema"):
            value = json.loads(output.read_text(encoding="utf-8"))
            validate_structure(value, request["schema"])
        result.update(status="SUCCESS", runtime=runtime, effective_model=runtime.get("effective_model", ""))
        if provider == "comfyui":
            write_json(root / "LOCAL_RENDER_METADATA.json", {**request.get("render_metadata", {}), **runtime,
                       "started_at": result["started_at"], "completed_at": iso_utc(utc_now()), "status": "SUCCESS"})
        if provider == "ollama":
            result["ollama_runtime"] = runtime
    except Exception as exc:
        result.update(status="FAILED", error_type=getattr(exc, "code", type(exc).__name__), error_message=str(exc)[-4000:])
        filename = getattr(exc, "filename", None)
        if isinstance(exc, OSError) and filename and Path(filename).resolve().is_relative_to(root.resolve()):
            result.update(recovery_class="STORAGE_UNAVAILABLE", retryable=True)
    result["completed_at"] = iso_utc(utc_now())
    if provider == "ollama" and isinstance(locals().get("request"), dict) and request.get("_ollama_dispatched"):
        runtime = locals().get("runtime", {})
        if isinstance(runtime, dict):
            result["ollama_runtime"] = runtime
        try:
            from .ollama_stats_store import OllamaStatsStore
            record = {**(runtime if isinstance(runtime, dict) else {}), "dispatch_time": result["started_at"], "source": "native", "job_key": os.environ["AI_PROXY_FILE_JOB_KEY"], "route": "native", "requested_model": request.get("model"), "outcome": "succeeded" if result["status"] == "SUCCESS" else "failed"}
            OllamaStatsStore(Path(os.environ["AI_PROXY_RUNTIME_DIR"])).write(record)
            _write_stats_error_marker(Path(os.environ["AI_PROXY_RUNTIME_DIR"]), None)
        except Exception as exc:
            _write_stats_error_marker(Path(os.environ["AI_PROXY_RUNTIME_DIR"]), str(exc))
    local = os.environ.get("AI_PROXY_EXECUTION_STATE")
    if local:
        write_json(Path(local).with_suffix(".result.json"), result)
    write_json(root / "answer_manifest.json", result)
    write_json(root / "ai_result.json", result)
    if provider == "comfyui" and result["status"] == "SUCCESS" and os.environ.get("AI_PROXY_COMFYUI_TEMP_DIR"):
        from .comfyui_artifacts import remove_captured_artifact
        try:
            history = json.loads((root / "comfyui_history.json").read_text(encoding="utf-8"))
            images = [image for value in history.get("outputs", {}).values() for image in value.get("images", [])]
            if images and images[-1].get("type") == "temp":
                remove_captured_artifact(Path(os.environ["AI_PROXY_COMFYUI_TEMP_DIR"]), images[-1], output)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return result["status"] == "SUCCESS"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-dir", required=True, type=Path)
    parser.add_argument("--provider", required=True, choices=("codex", "ollama", "comfyui"))
    args = parser.parse_args()
    raise SystemExit(0 if execute(args.job_dir, args.provider) else 1)


if __name__ == "__main__":
    main()
