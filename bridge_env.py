import uuid
import json
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
LOCAL = Path(os.getenv("LOCALAPPDATA") or HOME/"AppData"/"Local")
DATA_DIR = Path(os.getenv("AGY_CODEX_BRIDGE_DATA_DIR") or LOCAL/"agy-codex-bridge").expanduser().resolve()
PLUGIN_DIR = HOME/".gemini/config/plugins/codex-bridge"
CODEX_HOME = Path(os.getenv("CODEX_HOME") or HOME/".codex").expanduser().resolve()
LOG_FILE = DATA_DIR / "bridge.log"
DEFAULT_CODEX_CWD = Path(os.getenv("AGY_CODEX_BRIDGE_DEFAULT_CWD") or DATA_DIR/"workspace").expanduser().resolve()
DEFAULT_AGY_MODEL = os.getenv("AGY_CODEX_BRIDGE_AGY_MODEL") or "gemini-4-neon-high"


def resolve_cwd(cwd_raw: str | None) -> str:
    raw = (cwd_raw or "").strip().strip('"')
    if not raw:
        DEFAULT_CODEX_CWD.mkdir(parents=True, exist_ok=True)
        return str(DEFAULT_CODEX_CWD)
    p = Path(raw).expanduser()
    if not p.is_dir():
        raise FileNotFoundError(f"工作目录不存在 -> {raw}")
    return norm_cwd(str(p))


def resolve_topic(topic_raw: str | None, *, explicit_session_id: str = "") -> tuple[str, bool]:
    """Ensure unrelated tasks never silently collide into a single shared 'default' thread."""
    raw = (topic_raw or "").strip().lower()
    if not raw or raw == "default":
        if explicit_session_id:
            return "explicit", False
        auto_topic = "task-" + datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:10]
        return auto_topic, True
    return topic_key_norm(raw), False


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log_err(msg: str) -> None:
    line = f"[{now_iso()}] {msg}\n"
    try:
        sys.stderr.write(line)
        sys.stderr.flush()
    except Exception:
        pass
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except Exception:
        pass


def norm_cwd(cwd: str) -> str:
    p = Path(cwd.strip().strip('"')).expanduser()
    try:
        resolved = p.resolve()
    except Exception:
        resolved = p
    return str(resolved)


def topic_key_norm(topic: str | None) -> str:
    raw = (topic or "default").strip().lower()
    cleaned = re.sub(r"[^a-z0-9\u4e00-\u9fff._-]+", "-", raw).strip("-")
    return cleaned[:80] or "default"


def build_env(*, for_agy: bool = False) -> dict[str, str]:
    allow = set(("PATH PATHEXT SYSTEMROOT WINDIR COMSPEC SYSTEMDRIVE USERPROFILE HOME "
                 "APPDATA LOCALAPPDATA HOMEDRIVE HOMEPATH PROGRAMDATA PROGRAMFILES "
                 "PROGRAMFILES(X86) COMMONPROGRAMFILES PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS "
                 "USERNAME USERDOMAIN COMPUTERNAME LANG LC_ALL TEMP TMP").split())
    if not for_agy:
        allow.add("CODEX_HOME")
    env = {k:v for k,v in os.environ.items() if k.upper() in allow}
    # Ensure essential Windows profile dirs exist even if an MCP host sanitizes env vars
    home = Path.home()
    env.setdefault("USERPROFILE", str(home))
    env.setdefault("HOME", str(home))
    env.setdefault("APPDATA", str(home / "AppData" / "Roaming"))
    env.setdefault("LOCALAPPDATA", str(home / "AppData" / "Local"))
    if os.name == "nt":
        drive, tail = os.path.splitdrive(str(home))
        if drive:
            env.setdefault("HOMEDRIVE", drive)
            env.setdefault("HOMEPATH", tail or "\\")
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["TMP"] = env["TEMP"] = str(Path(os.getenv("TEMP") or tempfile.gettempdir()))
    proxy=os.getenv("AGY_CODEX_BRIDGE_PROXY","").strip()
    for key,value in os.environ.items():
        if key.upper()=="NO_PROXY" or (not proxy and key.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY"}):
            env[key.upper()]=value
    if proxy:
        env["HTTP_PROXY"]=env["HTTPS_PROXY"]=env["ALL_PROXY"]=proxy
    env["AGY_CODEX_BRIDGE_DEPTH"] = str(int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH", "0")) + 1)
    return env





def _msix_codex_candidates() -> list[Path]:
    if os.name != "nt":
        return []
    found: list[Path] = []
    try:
        import winreg
        key_path = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as root:
            idx = 0
            while True:
                try:
                    name = winreg.EnumKey(root, idx)
                    idx += 1
                except OSError:
                    break
                if name.lower().startswith("openai.codex_"):
                    try:
                        with winreg.OpenKey(root, name) as sub:
                            root_dir, _ = winreg.QueryValueEx(sub, "PackageRootFolder")
                        exe = Path(root_dir) / "app" / "resources" / "codex.exe"
                        if exe.is_file():
                            found.append(exe)
                    except OSError:
                        continue
    except Exception:
        pass
    return found


def find_codex_exe() -> str:
    env_path = os.environ.get("CODEX_CLI_PATH", "").strip()
    if env_path and Path(env_path).is_absolute() and Path(env_path).is_file():
        return env_path
    candidates: list[Path] = []
    which = shutil.which("codex.exe" if os.name=="nt" else "codex")
    if which and Path(which).is_file():
        return which
    candidates.extend(_msix_codex_candidates())
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        for hit in glob.glob(str(Path(local_app) / "OpenAI" / "Codex" / "bin" / "*" / "codex.exe")):
            candidates.append(Path(hit))
    for hit in glob.glob(str(Path(os.getenv("PROGRAMFILES", LOCAL)) / "WindowsApps/OpenAI.Codex*/app/resources/codex.exe")):
        candidates.append(Path(hit))
    uniq: dict[str, Path] = {}
    for c in candidates:
        if c.is_file():
            uniq[str(c).lower()] = c
    if uniq:
        best = max(uniq.values(), key=lambda p:p.stat().st_mtime_ns)
        return str(best)
    raise FileNotFoundError("未找到 codex.exe，请检查 Codex Desktop 是否已安装或设置 CODEX_CLI_PATH")


def find_agy_exe() -> str:
    env_path = os.environ.get("AGY_CLI_PATH", "").strip()
    if env_path and Path(env_path).is_absolute() and Path(env_path).is_file():
        return env_path
    which = shutil.which("agy.exe" if os.name=="nt" else "agy")
    if which and Path(which).is_file():
        return which
    raise FileNotFoundError("Install agy on PATH or set AGY_CLI_PATH")


HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
def codex_config():
    flags=["-c", 'windows.sandbox="unelevated"', "-c", "mcp_servers.antigravity_bridge.enabled=false"]
    for name in ("model_provider","forced_login_method"):
        value=os.getenv("AGY_CODEX_BRIDGE_"+name.upper(),"").strip()
        if value:
            flags.extend(["-c",name+"="+json.dumps(value,ensure_ascii=False)])
    return flags

CONFIG = codex_config()
