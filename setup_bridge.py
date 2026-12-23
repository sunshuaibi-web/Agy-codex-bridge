"""Per-user installation. Read and validate both configurations before writing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

from bridge_env import CODEX_HOME, DATA_DIR, PLUGIN_DIR, find_agy_exe, find_codex_exe

ROOT = Path(__file__).resolve().parent
CONFIG = CODEX_HOME / "config.toml"
BEGIN = "# >>> agy-codex-bridge managed"
END = "# <<< agy-codex-bridge managed"
FILES = ("plugin.json", "agents/bridge-reader.md", "rules/AGENTS.md", "skills/codex-collab/SKILL.md")
MARK = PLUGIN_DIR / ".bridge-managed.json"


def command(mode):
    return {"command": sys.executable, "args": ["-B", "-X", "utf8", "-u", str(ROOT / "bridge_mcp.py"), "--mode", mode]}


def server():
    cfg = json.loads((ROOT / "plugin/mcp_config.template.json").read_text("utf8"))
    item = cfg["mcpServers"]["codex-bridge"]
    item.update(command("codex"))
    return item


def codex_block():
    values = dict(command("antigravity"), startup_timeout_sec=30, tool_timeout_sec=180)
    lines = [BEGIN, "[mcp_servers.antigravity_bridge]"]
    lines.extend(f"{k} = {json.dumps(v,ensure_ascii=False)}" for k,v in values.items())
    return "\n".join(lines+[END])


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2)+"\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    if path.is_symlink():
        raise ValueError(f"Refusing symbolic link at {path.name}")
    return path.read_bytes() if path.exists() else None


def plan(remove):
    mcp = PLUGIN_DIR / "mcp_config.json"
    before = {p: read(p) for p in [CONFIG, mcp, MARK, *(PLUGIN_DIR/f for f in FILES)]}
    after = dict(before)
    manifest = json.loads(before[MARK] or b"{}")
    if manifest and manifest.get("source") != str(ROOT):
        raise ValueError("Another checkout owns this installation. Uninstall there first.")
    if remove and not manifest:
        raise ValueError("No managed installation from this checkout.")
    hashes = {}
    for name in FILES:
        path = PLUGIN_DIR / name
        original = before[path]
        if original is not None and digest(original) != manifest.get("files",{}).get(name):
            raise ValueError(f"Unmanaged or modified plugin file: {name}. Resolve manually.")
        after[path] = None if remove else (ROOT / "plugin" / name).read_bytes()
        if not remove:
            hashes[name] = digest(after[path])

    obj = json.loads(before[mcp] if before[mcp] is not None else b"{}")
    servers = obj.setdefault("mcpServers", {})
    if "codex-bridge" in servers and (not manifest or digest(encode(servers["codex-bridge"])) != manifest.get("server")):
        raise ValueError("Existing codex-bridge server is unmanaged or changed.")
    if remove:
        servers.pop("codex-bridge", None)
    else:
        servers["codex-bridge"] = server()
    created = manifest.get("created_mcp",before[mcp] is None)
    after[mcp] = None if remove and created and obj == {"mcpServers":{}} else encode(obj)

    raw = before[CONFIG] or b""
    text = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    previous = tomllib.loads(text).get("mcp_servers",{}).get("antigravity_bridge")
    if BEGIN in text or END in text:
        if not manifest or text.count(BEGIN)!=1 or text.count(END)!=1:
            raise ValueError("Unowned or damaged managed block in config.toml.")
        i = text.index(BEGIN)
        j = text.index(END,i)+len(END)
        if digest(text[i:j].encode()) != manifest["block"]:
            raise ValueError("Managed TOML block has local edits. Review before changing it.")
        text = text[:i]+text[j:].removeprefix(newline)
    elif previous is not None:
        raise ValueError("Existing antigravity_bridge server is not managed by this installer.")
    block = codex_block().replace("\n",newline)
    if not remove:
        if text and not text.endswith("\n"):
            text += newline
        text += block+newline
    parsed = tomllib.loads(text).get("mcp_servers",{}).get("antigravity_bridge")
    if (remove and parsed is not None) or (not remove and parsed != tomllib.loads(block)["mcp_servers"]["antigravity_bridge"]):
        raise ValueError("TOML merge failed.")
    created_toml = manifest.get("created_toml",before[CONFIG] is None)
    after[CONFIG] = None if remove and created_toml and not text else text.encode(
        "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf8")
    after[MARK] = None if remove else encode(dict(source=str(ROOT),files=hashes,
        server=digest(encode(server())),block=digest(block.encode()),created_mcp=created,created_toml=created_toml))
    return [(p,old,after[p]) for p,old in before.items() if old != after[p]]


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--dry-run",action="store_true")
    ap.add_argument("--remove",action="store_true")
    args=ap.parse_args()
    if args.dry_run:
        print("DRY RUN - no changes")
    missing=[]
    if not args.remove:
        for label,lookup in (("Codex",find_codex_exe),("agy",find_agy_exe)):
            try:
                lookup()
                print(f"[PASS] {label}")
            except OSError:
                missing.append(label)
                print(f"[WARN] {label} missing. Add {label.lower()}.exe to PATH or set {label.upper()}_CLI_PATH.")
    if missing:
        print("[WARN] Bridge unavailable until installed: "+", ".join(missing)+". Restart both clients after installation.")
        print("[WARN] 配置不能替代缺失的 CLI。请补齐 CLI 后重启两个客户端，再运行 python doctor.py。")
    changes=plan(args.remove)
    for path,old,new in changes:
        print("Remove" if new is None else "Update" if old is not None else "Create",path)
    if args.dry_run or not changes:
        return
    backups = DATA_DIR/"backups"
    backups.mkdir(parents=True,exist_ok=True)
    backup=Path(tempfile.mkdtemp(prefix="config-",dir=backups))
    print("Private backup:",backup)
    for path,old,_ in changes:
        if old is not None:
            (backup/path.name).write_bytes(old)
    applied=[]
    try:
        for path,old,new in changes:
            if read(path) != old:
                raise ValueError("Config changed during installation. Retry.")
            replace(path,new)
            applied.append((path,old))
    except Exception:
        for path,old in reversed(applied):
            replace(path,old)
        raise


if __name__=="__main__":
    sys.stdout.reconfigure(errors="replace")
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"[FAIL] {exc}")
