"""Executes a :class:`~planner.Plan` against the live system.

Handles root enforcement, package installation, service management,
file writes (with executable bits) and backups. In ``dry_run`` mode every
step is reported but nothing is executed or written.
"""

from __future__ import annotations

import os
from typing import List

from . import logging
from .errors import SetupError
from .planner import Plan, PlanStep
from .runner import CommandRunner


class Executor:
    """Apply a plan, step by step, reporting progress."""

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner

    def apply(self, plan: Plan) -> None:
        """Execute every step of the plan in order."""
        if not plan.steps:
            logging.info("Nothing to do.")
            return

        if not self.runner.dry_run:
            self.runner.require_root()

        for index, step in enumerate(plan.steps, start=1):
            logging.info(f"[{index}/{len(plan.steps)}] {step.description}")
            try:
                self._execute(step)
            except SetupError as exc:
                if exc.hint:
                    logging.error(f"hint: {exc.hint}")
                raise
            logging.ok(step.description)
        logging.ok(f"Plan applied ({len(plan.steps)} step{'s' if len(plan.steps) != 1 else ''}).")

    def _execute(self, step: PlanStep) -> None:
        if step.kind == "install_packages":
            self.runner.run(["pkg", "install", "-y", *step.packages], check=True)
        elif step.kind == "enable_services":
            self._enable_services(step.services)
        elif step.kind == "run_command":
            self.runner.run(list(step.command), check=True)
        elif step.kind == "backup_file":
            self._backup(step.file_path)
        elif step.kind == "write_file":
            self._write_file(step.file_path, step.content, executable=step.executable)
        else:
            raise SetupError(f"unknown plan step kind: {step.kind!r}")

    def _enable_services(self, services: List[str]) -> None:
        for service in services:
            self.runner.run(["sysrc", f"{service}_enable=YES"], check=True)
            result = self.runner.run(["service", service, "start"])
            if not result.ok and not self.runner.dry_run:
                logging.log.warning(f"service {service} started with non-zero status")

    def _backup(self, path: str) -> None:
        backup = f"{path}.freebsd-setup.bak"
        if self.runner.path_exists(backup):
            logging.info(f"Backup already exists: {backup}")
            return
        if self.runner.dry_run:
            logging.debug(f"DRY-RUN: would copy {path} -> {backup}")
            return
        self.runner.run(["cp", "-p", path, backup], check=True)

    def _write_file(self, path: str, content: str, *, executable: bool = False) -> None:
        directory = os.path.dirname(path)
        if self.runner.dry_run:
            logging.log.debug(f"DRY-RUN: would write {path} ({len(content)} bytes)")
            return
        os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        if executable:
            os.chmod(path, 0o755)
