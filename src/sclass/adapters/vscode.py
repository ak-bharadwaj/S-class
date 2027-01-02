"""S-Class VS Code Adapter (adapters/vscode.py).

Configures VS Code workspace settings (.vscode/settings.json) and MCP configuration
to bind the IDE with S-Class control plane and stdio MCP server.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any



def _strict_json_loads(raw: str) -> Any:
    def _no_dup(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"Duplicate JSON object key rejected: {k!r}")
            out[k] = v
        return out

    def _no_const(tok: str) -> Any:
        raise ValueError(f"Non-standard JSON constant rejected: {tok!r}")

    return json.loads(raw, object_pairs_hook=_no_dup, parse_constant=_no_const)



def _read_product_version() -> str:
    """Read authoritative PRODUCT_VERSION from src/sclass/version.py without <root> import."""
    import ast as _ast

    ver_path = Path(__file__).resolve().parents[1] / "version.py"
    tree = _ast.parse(ver_path.read_text(encoding="utf-8"), filename=str(ver_path))
    for node in tree.body:
        if isinstance(node, _ast.AnnAssign) and isinstance(node.target, _ast.Name) and node.target.id == "PRODUCT_VERSION":
            val = _ast.literal_eval(node.value) if node.value is not None else None
            if type(val) is str and val:
                return val
    raise RuntimeError("PRODUCT_VERSION not found in src/sclass/version.py")


class VSCodeAdapter:
    """Configures VS Code workspace settings and MCP server registrations."""

    def __init__(self, workspace_root: Path | str = "."):
        self.workspace_root = Path(workspace_root).resolve()
        self.vscode_dir = self.workspace_root / ".vscode"
        self.settings_file = self.vscode_dir / "settings.json"
        self.mcp_file = self.workspace_root / ".mcp.json"

    def install_configuration(
        self,
        python_executable: str = "python",
        mcp_script: str | None = None,
    ) -> dict[str, Path]:
        """Writes .vscode/settings.json and workspace .mcp.json for S-Class integration."""
        self.vscode_dir.mkdir(parents=True, exist_ok=True)

        # 1. Workspace settings
        settings: dict[str, Any] = {}
        if self.settings_file.exists():
            try:
                settings = _strict_json_loads(self.settings_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError, ValueError):
                settings = {}

        settings["sclass.enabled"] = True
        settings["sclass.version"] = _read_product_version()
        settings["sclass.enforceGating"] = True
        settings["sclass.dbPath"] = "sclass.sqlite"

        self.settings_file.write_text(json.dumps(settings, indent=2), encoding="utf-8")

        # 2. MCP server registration
        script_path = mcp_script or str(
            (self.workspace_root / "tools" / "mcp" / "sclass_mcp_server.py").resolve()
        )
        mcp_cfg: dict[str, Any] = {
            "mcpServers": {
                "sclass": {
                    "command": python_executable,
                    "args": [script_path],
                    "env": {
                        "SCLASS_INTEGRITY": "development",
                        "PYTHONUNBUFFERED": "1",
                    },
                }
            }
        }
        self.mcp_file.write_text(json.dumps(mcp_cfg, indent=2), encoding="utf-8")

        return {
            "settings": self.settings_file,
            "mcp": self.mcp_file,
        }
