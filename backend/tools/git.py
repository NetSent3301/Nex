import logging
import shlex
import subprocess
from typing import Any

from tools.errors import ToolError
from tools.security import confirm_or_deny
from tools.tool import Tool

logger = logging.getLogger("nex.tools.git")

GIT_SUBCOMMANDS = {
    "add",
    "blame",
    "branch",
    "checkout",
    "clean",
    "clone",
    "commit",
    "config",
    "diff",
    "fetch",
    "init",
    "log",
    "merge",
    "mv",
    "pull",
    "push",
    "rebase",
    "remote",
    "reset",
    "restore",
    "rm",
    "show",
    "stash",
    "status",
    "switch",
    "tag",
}


class GitTool(Tool):
    name = "git"
    description = (
        "Run git commands (clone, add, commit, push, pull, status, log, diff, "
        "branch, checkout, etc.)"
    )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "args": {
                    "type": "string",
                    "description": (
                        "Git arguments/command to execute "
                        "(e.g. 'status', 'log --oneline -5', 'add .')."
                    ),
                },
                "timeout": {
                    "type": "integer",
                    "description": "Maximum execution time in seconds (default 60).",
                },
            },
            "required": ["args"],
        }

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        args: str = kwargs["args"]
        timeout: int = kwargs.get("timeout", 60)
        workspace: str = kwargs.get("workspace_root", ".")

        if not args or not args.strip():
            raise ToolError("Empty git command.")

        try:
            argv = shlex.split(args)
        except ValueError as e:
            raise ToolError(f"Invalid git command: {e}")

        if not argv:
            raise ToolError("Empty git command.")

        subcommand = next((arg for arg in argv if not arg.startswith("-")), "")
        if subcommand and subcommand not in GIT_SUBCOMMANDS:
            raise ToolError(f"Git subcommand not allowed: {subcommand}")

        cmd = f"git {args.strip()}"

        allowed, block_output = confirm_or_deny(cmd)
        if not allowed:
            logger.warning(f"Blocked dangerous git command: {cmd}")
            return {
                "success": False,
                "exit_code": -1,
                "output": block_output,
            }

        try:
            result = subprocess.run(
                ["git", *argv],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=workspace,
            )

            output_parts: list[str] = []
            if result.stdout:
                output_parts.append(result.stdout.rstrip("\n"))
            if result.stderr:
                output_parts.append(f"[stderr]\n{result.stderr.rstrip(chr(10))}")

            return {
                "success": result.returncode == 0,
                "exit_code": result.returncode,
                "output": "\n".join(output_parts),
            }

        except subprocess.TimeoutExpired:
            logger.warning(f"Git command timed out: {cmd[:200]}")
            return {
                "success": False,
                "exit_code": -1,
                "output": f"Git command timed out after {timeout}s.",
            }
        except FileNotFoundError:
            return {
                "success": False,
                "exit_code": -1,
                "output": "Git not found. Is git installed?",
            }
        except Exception as e:
            logger.error(f"Failed to execute git command '{cmd[:200]}': {e}")
            raise ToolError(f"Failed to execute git command: {e}")
