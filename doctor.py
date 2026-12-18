"""Local diagnostics. Never initialize the store, launch clients or print config content."""
import sys
sys.dont_write_bytecode = True

if sys.version_info < (3, 11):
    sys.exit("[FAIL] Install Python 3.11 or newer.")

import json
import os
from pathlib import Path
import tomllib

from bridge_env import DATA_DIR, PLUGIN_DIR, find_agy_exe, find_codex_exe
from setup_bridge import CONFIG, ROOT, FILES, command


def main():
    failed = False

    def report(level, message):
        nonlocal failed
        failed |= level == "FAIL"
        print(f"[{level}] {message}")

    report("PASS", "Python " + sys.version.split()[0])
    for label,lookup,var in (("Codex",find_codex_exe,"CODEX_CLI_PATH"), ("agy",find_agy_exe,"AGY_CLI_PATH")):
        try:
            exe=Path(lookup())
            if not exe.is_file() or not os.access(exe,os.X_OK):
                raise OSError
            report("PASS",label+" executable found (authentication unchecked)")
        except OSError:
            report("FAIL",f"{label} CLI missing. Install it or set {var}.")

    try:
        html=(ROOT/"ui/dist/panel.html").read_text("utf8")
        ok=all(part in html for part in ("<script>", "expandMessages", "collapseAll", "modelRow")) and "<script src" not in html
    except (OSError,UnicodeError):
        ok=False
    report("PASS" if ok else "FAIL","Offline panel" if ok else "Rebuild with install.ps1 -RebuildUI")

    try:
        settings=json.loads((PLUGIN_DIR/"mcp_config.json").read_bytes())
        actual=settings["mcpServers"]["codex-bridge"]
        if not all((PLUGIN_DIR/name).is_file() for name in FILES) or any(actual.get(k)!=v for k,v in command("codex").items()):
            raise ValueError
        report("PASS","Antigravity plugin and forward MCP registration")
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        report("FAIL","Check native plugin files and mcp_config.json. Run install.ps1 -DryRun.")
    try:
        srv=tomllib.loads(CONFIG.read_text("utf-8-sig"))["mcp_servers"]["antigravity_bridge"]
        if srv.get("enabled") is False or any(srv.get(k)!=v for k,v in command("antigravity").items()):
            raise ValueError
        report("PASS","Codex reverse MCP registration")
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        report("FAIL","Check Codex config.toml. Run install.ps1 -DryRun.")

    runtime=DATA_DIR/"runtime"
    db=runtime/"bridge.sqlite3"
    try:
        parent=next(p for p in (runtime,*runtime.parents) if p.exists())
        if not parent.is_dir() or not os.access(parent,os.R_OK | os.W_OK):
            raise PermissionError
        if db.exists():
            if not os.access(db,os.R_OK | os.W_OK):
                raise PermissionError
            with db.open("rb") as f:
                if f.read(16)!=b"SQLite format 3\x00":
                    raise ValueError
            report("PASS","SQLite header and basic access checks")
        else:
            report("WARN","SQLite not initialized. Start the bridge once. Parent access looks OK.")
    except (OSError,ValueError,StopIteration):
        report("FAIL","Check data directory permissions and SQLite header. Back up before repair.")
    return int(failed)


if __name__=="__main__":
    sys.exit(main())
