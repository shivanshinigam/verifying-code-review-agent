"""Runs a repo's test suite (or a generated repro snippet) inside a throwaway Docker
container — resource-limited, network-disabled, filesystem-isolated. This is the actual
verification step: an LLM-proposed "logic_bug" finding is only kept if code executed in
here confirms it, not because the model sounded confident."""
from __future__ import annotations
import os
import tarfile
import io
from dataclasses import dataclass

import docker
from docker.errors import ContainerError, ImageNotFound

DEFAULT_IMAGE = "python:3.11-slim"
TIMEOUT_SECONDS = 30
MEMORY_LIMIT = "512m"


@dataclass
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


class Sandbox:
    def __init__(self, image: str = DEFAULT_IMAGE):
        self.client = docker.from_env()
        self.image = image
        self._ensure_image()

    def _ensure_image(self):
        try:
            self.client.images.get(self.image)
        except ImageNotFound:
            self.client.images.pull(self.image)

    def run_repo_command(self, repo_path: str, command: str) -> SandboxResult:
        """Mounts repo_path read-write into a fresh container and runs `command` inside it.
        Network is disabled — a repro test has no legitimate reason to reach the internet,
        and disabling it closes off an entire class of sandbox-escape/exfiltration risk."""
        try:
            container = self.client.containers.run(
                self.image,
                command=["sh", "-c", command],
                volumes={os.path.abspath(repo_path): {"bind": "/repo", "mode": "rw"}},
                working_dir="/repo",
                network_disabled=True,
                mem_limit=MEMORY_LIMIT,
                pids_limit=128,
                detach=True,
            )
            try:
                result = container.wait(timeout=TIMEOUT_SECONDS)
                logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="ignore")
                return SandboxResult(exit_code=result["StatusCode"], stdout=logs, stderr="")
            except Exception:
                container.kill()
                return SandboxResult(exit_code=-1, stdout="", stderr="timed out", timed_out=True)
            finally:
                container.remove(force=True)
        except ContainerError as e:
            return SandboxResult(exit_code=e.exit_status, stdout="", stderr=str(e))

    def run_repro_snippet(self, repo_path: str, snippet: str, target_file_rel: str | None = None) -> SandboxResult:
        """Writes a repro script alongside the repo (so it can import repo modules) and
        executes it. Used for repros that aren't full pytest tests — quick scripts an
        LLM generates to demonstrate a suspected bug."""
        repro_path = os.path.join(repo_path, "_agent_repro.py")
        with open(repro_path, "w") as f:
            f.write(snippet)
        try:
            return self.run_repo_command(repo_path, "python _agent_repro.py")
        finally:
            if os.path.exists(repro_path):
                os.remove(repro_path)

    def run_pytest(self, repo_path: str, test_path: str | None = None) -> SandboxResult:
        install_cmd = "pip install -q -r requirements.txt 2>/dev/null; " if os.path.exists(
            os.path.join(repo_path, "requirements.txt")
        ) else ""
        target = test_path or ""
        return self.run_repo_command(repo_path, f"{install_cmd}pip install -q pytest; pytest {target} -q")
