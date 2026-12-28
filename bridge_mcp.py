from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
import agy_client
import wakeup_daemon as wake
from bridge_env import (DEFAULT_AGY_MODEL, CONFIG, HIDDEN, build_env, find_agy_exe, find_codex_exe,
                        resolve_cwd, resolve_topic, now_iso, norm_cwd, topic_key_norm, log_err)
from codex_client import quota_due, Client, UnknownDelivery, resolve_config, EFFORTS, STANDARD_EFFORTS, Watchdog, time_limits
from store import ROOT, Store, DEFAULTS, DIRECTIONS, packed, pid_dead

def run_codex_review(args: dict[str, Any]) -> tuple[str, bool]:
    cwd_raw = str(args.get("cwd") or "").strip()
    if not cwd_raw or not Path(cwd_raw).is_dir():
        return f"参数错误：工作目录不存在 -> {cwd_raw}", True
    cwd = norm_cwd(cwd_raw)
    if int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH", "0")) >= 1:
        return "已拦截递归互调：当前进程已处于桥接协作子会话中，禁止嵌套回呼另一端。", True

    prompt = str(args.get("prompt") or "").strip()
    base_branch = str(args.get("base_branch") or "").strip()
    uncommitted = bool(args.get("uncommitted", not bool(base_branch)))
    model = str(args.get("model") or "").strip()
    effort = str(args.get("effort") or "medium").strip().lower()
    if effort not in STANDARD_EFFORTS:
        raise ValueError("不支持的思考强度")

    codex_exe = find_codex_exe()
    env = build_env()
    cmd = [
        codex_exe, *CONFIG, "-c", 'sandbox_mode="read-only"', "review",
        "-c", f'model_reasoning_effort="{effort}"',
        "-c", 'windows.sandbox="unelevated"',
        "-c", "mcp_servers.antigravity_bridge.enabled=false",
    ]
    if model:
        cmd.extend(["-m", model])
    if base_branch:
        cmd.extend(["--base", base_branch])
    elif uncommitted:
        cmd.append("--uncommitted")
    if prompt:
        cmd.append("-")

    started = time.monotonic()
    # Standalone review has no jobs row. Drain both pipes while tracking activity.
    watch=Watchdog(None,None,args)
    def collect(pipe):
        chunks=[]
        while chunk:=pipe.read1(65536):
            watch.activity()
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8","replace").strip()
    with subprocess.Popen(cmd,cwd=cwd,env=env,creationflags=HIDDEN,stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        with ThreadPoolExecutor(3) as pool:
            stdout=pool.submit(collect,proc.stdout)
            stderr=pool.submit(collect,proc.stderr)
            monitor=pool.submit(watch.monitor,proc)
            try:
                with proc.stdin:
                    if prompt:
                        proc.stdin.write(prompt.encode())
            except BrokenPipeError:
                pass
            proc.wait()
            monitor.result()
            out,err=stdout.result(),stderr.result()
    elapsed = time.monotonic() - started
    if watch.reason or proc.returncode:
        reason=watch.reason or "error"
        return f"Codex Review 中止（{reason}，耗时 {elapsed:.1f}s）\n"+(out or err[-1500:]), True
    header = (
        f"### Codex 代码审阅结果（耗时 {elapsed:.1f}s）\n"
        f"- **目录**：`{cwd}` ｜ **范围**：`{'--base ' + base_branch if base_branch else '--uncommitted'}` ｜ **档位**：`{effort}`\n\n---\n\n"
    )
    return header + (out or err or "（无审阅输出）"), False


# ---------------------------------------------------------------------------
# Antigravity Runner (mounted in Codex)
# ---------------------------------------------------------------------------

def run_list_agy_models() -> tuple[str, bool]:
    agy_exe = find_agy_exe()
    env = build_env()
    try:
        proc = subprocess.run(
            [agy_exe, "models"],
            env=env, creationflags=HIDDEN,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode != 0 and not out:
            return f"获取模型列表失败（exit={proc.returncode}）", True
        return "### 本机可用 Antigravity 模型列表\n```\n" + out + "\n```", False
    except Exception as exc:
        return f"获取模型列表异常：{exc}", True


# ---------------------------------------------------------------------------
# Tool Catalogs
# ---------------------------------------------------------------------------

CODEX_TOOLS = [
    {
        "name": "ask_codex",
        "description": (
            "向本机 Codex 发送协作请求或续聊同一任务线程（自动按 cwd+topic 隔离并复用 thread_id，缓存复用取决于服务端，内置 unelevated 沙箱免 UAC 弹窗）。"
            "重要隔离纪律：不同对话/不同任务必须传入专属 topic（如 sample-stats）自动开全新独立线程，禁止复用 default；仅同一任务的后续续聊保持相同 topic。"
            "拿到回复后必须在对话中向用户清晰展示 Codex 的核心原话，重大决策前暂停等用户拍板。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "给 Codex 的精准指令或用户增量审核意见（传文件路径与目标，勿贴长聊天记录）"},
                "topic": {"type": "string", "description": "必填：本次独立任务的专属标识（建议 YYYYMMDD-简短主题，如 sample-fig3）；不同任务务必换新 topic 以开启新线程，同任务续聊保持一致"},
                "cwd": {"type":"string","description":"Project directory. Defaults to the configured bridge workspace."},
                "thread_id": {"type": "string", "description": "可选：显式指定要续聊的 Codex thread UUID"},
                "new_session": {"type": "boolean", "description": "是否强制开新线程（忽略既有绑定）。严禁在遇到写锁/报错重试或仅想换审稿视角时擅自设为 true；仅用户明确要求新开线程时才允许传 true", "default": False},
                "access": {"type": "string", "enum": ["read-only", "workspace-write", "full"], "description": "执行权限：调研/审阅用 read-only，仅用户明确授权时选择 workspace-write 或 full", "default": "read-only"},
                "model": {"type": "string", "description": "可选：指定 Codex 模型（自动同步本机最新可用模型目录，留空沿用面板设定或默认）"},
                "effort": {"type": "string", "enum": list(EFFORTS), "description": "以模型 supportedReasoningEfforts 为准。persistent 表示持续推理，仍受超时限制。会话偏好优先，临时覆盖传 override_scope=turn。"},
                "collaboration_mode": {"type":"string","enum":["default","plan"],"default":"default",
                                       "description":"仅本轮启用原生 Plan 规划，默认只读。支持原生反问与中途回复不中断模式。"},
                "enable_consult": {"type":"boolean","default":True,
                                   "description":"新建线程时是否为 Codex 注册受限只读动态咨询工具 consult_antigravity，允许中途向当前 Antigravity 提问而不中断模式。"},
                "goal": {"type":"string","maxLength":4000,
                         "description":"可选：启用 Codex 原生 /goal 长程多轮模式（thread/goal/set）。提供明确目标后由服务端自动跨 turn 续跑直至 complete/paused/blocked，中途仍支持 steer_codex 与 reply_codex_input 且不中断 Goal。"},
                "goal_budget": {"type":"integer","minimum":10000,
                                "description":"可选：原生 /goal 模式的 tokenBudget 上限。"},
                "override_scope":{"type":"string","enum":["turn"],"description":"仅在用户明确要求本轮临时覆盖时使用"},
                "agy_conversation_id":{"type":"string","format":"uuid"},

            },
            "required": ["prompt", "topic"],
        },
    },
    {
        "name": "codex_review",
        "description": "调用 Codex 原生只读代码审阅（审查未提交变更或对比基准分支），返回完整审阅意见供用户与 Antigravity 把关。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cwd": {"type": "string", "description": "Git 仓库绝对路径"},
                "prompt": {"type": "string", "description": "可选：重点关注项（如安全/并发/边界条件）"},
                "base_branch": {"type": "string", "description": "可选：对比的基准分支名（如 main）；留空则默认审查未提交改动"},
                "uncommitted": {"type": "boolean", "description": "是否审查当前未提交变更（默认 true）", "default": True},
                "model": {"type": "string", "description": "可选：指定模型"},
                "effort": {"type": "string", "enum": list(STANDARD_EFFORTS), "default": "medium"},
            },
            "required": ["cwd"],
        },
    },
    {
        "name": "list_codex_bridge_sessions",
        "description": "查看当前已保存的 Antigravity -> Codex 协作线程绑定（按目录和 topic 隔离），方便续聊或排查。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cwd": {"type": "string", "description": "可选：仅过滤指定工作目录"},
                "limit": {"type": "integer", "default": 15},
            },
        },
    },
    {
        "name": "reset_codex_bridge_session",
        "description": "清除某个 (cwd, topic) 的 Codex 线程绑定，下次 ask_codex 将自动开启全新干净线程。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cwd": {"type": "string", "description": "工作目录绝对路径"},
                "topic": {"type": "string", "default": "default"},
            },
            "required": ["cwd"],
        },
    },
]

AGY_TOOLS = [
    {
        "name": "ask_antigravity",
        "description": (
            "向本机 Antigravity (Gemini) 发送协作请求或续聊同一对话（自动按 cwd+topic 隔离并复用 conversation_id，缓存复用取决于服务端，内置单路锁防并发撞库）。"
            "不同任务务必传专属 topic（如 ui-review）自动开新对话。"
            "拿到回复后必须在 Codex 对话框原样展示关键回复并停下等用户提出审核意见。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "给 Antigravity 的精准指令或用户增量审核意见（传文件路径指针，勿贴大段聊天记录）"},
                "topic": {"type": "string", "description": "必填：本次独立任务的专属标识（建议 YYYYMMDD-简短主题）；不同任务务必换新 topic 以开启新对话，同任务续聊保持一致"},
                "cwd": {"type":"string","description":"Project directory. Defaults to the configured bridge workspace."},
                "conversation_id": {"type": "string", "description": "可选：显式指定续聊的 Antigravity conversation UUID"},
                "new_session": {"type": "boolean", "description": "是否强制新建全新对话", "default": False},
                "access": {"type": "string", "enum": ["read-only", "write"], "description": "执行权限：调研/设计/评审用 read-only，授权写文件用 write", "default": "read-only"},
                "model": {"type": "string", "description": "模型 ID", "default": DEFAULT_AGY_MODEL},
                "add_dirs": {"type": "array", "items": {"type": "string"}, "description": "可选：额外授权读取的目录列表"},

            },
            "required": ["prompt", "topic"],
        },
    },
    {
        "name": "list_antigravity_models",
        "description": "列出当前本机 agy CLI 可用的全部模型 ID（如 gemini-4-neon-high / gemini-4-hydrogen-xhigh 等）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_antigravity_bridge_sessions",
        "description": "查看当前已保存的 Codex -> Antigravity 协作对话绑定（按目录和 topic 隔离）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cwd": {"type": "string", "description": "可选：仅过滤指定工作目录"},
                "limit": {"type": "integer", "default": 15},
            },
        },
    },
    {
        "name": "reset_antigravity_bridge_session",
        "description": "清除某个 (cwd, topic) 的 Antigravity 对话绑定，下次 ask_antigravity 将开启全新干净对话。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cwd": {"type": "string", "description": "工作目录绝对路径"},
                "topic": {"type": "string", "default": "default"},
            },
            "required": ["cwd"],
        },
    },
]


def format_sessions_md(direction: str, items: list[dict[str, Any]]) -> str:
    if not items:
        return f"暂无已保存的 `{direction}` 协作线程绑定。"
    lines = [f"### 已保存的 `{direction}` 协作线程（共 {len(items)} 条）"]
    for rec in items:
        alias = str(rec.get("display_name") or "").strip()
        title = f"**{alias}**（`{rec.get('topic')}`）" if alias else f"**{rec.get('topic')}**"
        lines.append(
            f"- {title} ｜ 目录：`{rec.get('cwd')}` ｜ ID：`{rec.get('session_id')}` "
            f"｜ 模型：`{rec.get('model') or '默认'}` ｜ 轮次：{rec.get('turns', 1)} ｜ 更新：{rec.get('updated_at', '')}"
        )
    return "\n".join(lines)


def read_rpc_message() -> tuple[dict[str, Any] | None, str]:
    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline()
        if not line:
            return None, "ndjson"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stdin.read(length)
            return json.loads(body.decode("utf-8")), "lsp"
        return json.loads(stripped.decode("utf-8")), "ndjson"


def write_rpc_message(payload: dict[str, Any], framing: str) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stdout = sys.stdout.buffer
    if framing == "lsp":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stdout.write(header + raw)
    else:
        stdout.write(raw + b"\n")
    stdout.flush()


URI="ui://bridge/panel.html"
MIME="text/html;profile=mcp-app"
_STDOUT_LOCK=threading.Lock()
FINAL={"completed","failed","cancelled","needs_check"}
HOLD={"waiting_for_input"}

def tool(name,props,required=(),meta=None,desc=None):
    out={"name":name,"description":desc or name,"inputSchema":{"type":"object","properties":props,"required":list(required)}}
    if meta:
        out["_meta"]=meta
    return out

string={"type":"string"}
app_only={"ui":{"visibility":["app"]}}
pane={"ui":{"resourceUri":URI},"com.google.antigravity/ui":{"entrypoints":[
    {"type":"aux_pane","title":"双 Agent 实时对话"},{"type":"global","title":"Codex 额度与唤醒"}]}}
CODEX_TOOLS[0]["inputSchema"]["properties"]["request_id"]={
    "type":"string","description":"可选：幂等请求键（重试或长任务跟踪时沿用原 request_id，防止重复投递）"}
CODEX_TOOLS.extend([
    tool("steer_codex",dict(job_id=string,message={"type":"string","minLength":1}),["job_id","message"],
         desc="向本进程运行中的 Codex 任务追加指令，沿用同一回合和当前模式（Plan/Persistent/Goal 均不中断）。传原 job_id 与 message，回执不明时先核对任务，勿重复发送。"),
    tool("reply_codex_input",dict(
             input_id={"type":"string","description":"待答请求 ID（来自 waiting_for_input 返回的 pending_input.id）"},
             answer={"type":"string","description":"纯文本回复（适用于动态咨询、异步问题或单题反问）"},
             answers_map={"type":"object","description":"可选：多题 request_user_input 结构化映射 {question_id: answer 或 [answers]}"}
         ),["input_id"],
         desc="回复 Codex 运行中发起的原生反问（requestUserInput）、动态咨询（consult_antigravity）或异步问题，原位恢复同一回合与当前模式而不中断。"),
    tool("manage_codex_goal",dict(
             action={"type":"string","enum":["status","pause","resume","clear"],"description":"目标控制动作"},
             job_id={"type":"string","description":"可选：任务 job_id（自动解析其 thread_id）"},
             thread_id={"type":"string","description":"可选：显式指定 Codex thread_id"},
             objective={"type":"string","maxLength":4000,"description":"可选：resume 时更新目标描述"},
             token_budget={"type":"integer","minimum":10000,"description":"可选：更新 tokenBudget"}
         ),["action"],
         desc="查询、暂停、恢复或清除 Codex 原生 /goal 目标状态（thread/goal/get|set|clear）。"),
    tool("open_bridge_panel",{
             "view":{"type":"string","enum":["dialogue","wake"],"description":"可选：默认打开页签（dialogue=实时对话，wake=额度与唤醒）"},
             "agy_conversation_id":{"type":"string","description":"可选：当前 Antigravity 对话窗口 UUID；传入后面板自动定向到该窗口绑定的 Codex 会话"},
             "topic":{"type":"string","description":"可选：精确主题名"},
             "conversation_id":{"type":"integer"},
         },meta=pane,
         desc="打开或定向更新右侧「双 Agent 实时对话」或「Codex 额度与唤醒」交互面板。传入当前对话的 agy_conversation_id 可让该对话的侧边面板自动锁定其绑定的 Codex 线程。"),
    tool("panel_poll",{"conversation_id":{"type":"integer"},"topic":string,"cursor":{"type":"integer"},"force_quota":{"type":"boolean"},"agy_conversation_id":string},meta=app_only,
         desc="供前端面板轮询的内部零 Token 聚合接口。"),
    tool("panel_action",{"action":string,"payload":{"type":"object"}},["action"],app_only,
         desc="供前端面板执行设置保存、预约/取消续跑、立即预热、插话或取消任务的内部接口。"),
    tool("get_codex_task_status",{"job_id":{"type":"string","description":"ask_codex 120s 交接返回的 job_id"},"cursor":{"type":"integer","description":"可选：增量事件游标 seq"}},["job_id"],
         desc="查询 120 秒交接后仍在后台运行的 Codex 任务状态、增量回复与最终结果。"),
    tool("cancel_codex_task",{"job_id":{"type":"string","description":"要中止的后台任务 job_id"}},["job_id"],
         desc="取消排队中或运行中的 Codex 桥接任务。")])
AGY_TOOLS[0]["inputSchema"]["properties"]["request_id"]={
    "type":"string","description":"可选：幂等请求键（防止长任务重复投递）"}
AGY_TOOLS.extend([
    tool("get_antigravity_task_status",{"job_id":{"type":"string","description":"ask_antigravity 120s 交接返回的 job_id"},"cursor":{"type":"integer","description":"可选：增量事件游标 seq"}},["job_id"],
         desc="查询 120 秒交接后仍在后台运行的 Antigravity 任务状态与最终结果。"),
    tool("cancel_antigravity_task",{"job_id":{"type":"string","description":"要中止的后台任务 job_id"}},["job_id"],
         desc="取消排队中或运行中的 Antigravity 桥接任务。")])

for request in (CODEX_TOOLS[0],CODEX_TOOLS[1],AGY_TOOLS[0]):
    request["inputSchema"]["properties"].update(
        idle_timeout_sec=dict(type="integer",minimum=60,maximum=1800,default=300,
                              description="连续无活跃事件的等待秒数，每次进展重新计时（未显式传入时：low/medium 默认 300s，high/xhigh 默认 600s，max/ultra/persistent/goal 默认 900s）"),
        max_wall_sec=dict(type="integer",minimum=120,maximum=7200,
                          description="单次执行安全上限，默认 3600 秒"),
        timeout_sec=dict(type="integer",description="旧参数，仅在未指定 max_wall_sec 时作为上限，至少 600 秒"))


class Bridge:
    def __init__(self,mode="codex",store=None,wait=120):
        self.mode=mode
        self.store=store or Store()
        self.client=Client(self.store)
        self.work=ThreadPoolExecutor(4,thread_name_prefix="turn")
        self.control=ThreadPoolExecutor(4,thread_name_prefix="control")
        self.refresh_lock=threading.Lock()
        self.wait=wait
        self.stop=threading.Event()
        self.recover()
    def recover(self):
        for row in self.store.rows("SELECT id,owner FROM jobs WHERE status IN ('queued','running','waiting_for_input','stopping')"):
            if pid_dead(row["owner"]):
                partial=self.store.partial(row["id"])
                self.store.expire_job_inputs(row["id"],"expired")
                self.store.execute("""UPDATE jobs SET status='needs_check',result=?,partial_reply=?,
                    abort_reason=coalesce(abort_reason,'error'),duration_sec=max(0,last_event_ts-started_at)
                    WHERE id=? AND owner=? AND status IN ('queued','running','waiting_for_input','stopping')""",
                    ("原进程已退出，待核对\n"+partial,partial,row["id"],row["owner"]))
    def submit(self,args,receipt=None):
        if int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH","0")):
            raise PermissionError("已拦截递归互调")
        if not isinstance(args.get("prompt"),str) or not args["prompt"].strip():
            raise ValueError("prompt 不能为空")
        cwd=resolve_cwd(args.get("cwd"))
        explicit=args.get("thread_id") or args.get("conversation_id")
        topic,_=resolve_topic(args.get("topic"),explicit_session_id=explicit or "")
        if explicit and not args.get("topic"):
            topic="explicit-"+explicit
        access=args.get("access","read-only")
        if self.mode=="codex":
            if args.get("collaboration_mode","default") not in ("default","plan"):
                raise ValueError("collaboration_mode 仅支持 default 或 plan")
            if "persistent" in args:
                raise ValueError('请使用 effort="persistent"')
            if "goal" in args and args.get("goal") is not None:
                if not isinstance(args["goal"],str) or not args["goal"].strip():
                    raise ValueError("goal 必须为非空字符串")
                if len(args["goal"].strip())>4000:
                    raise ValueError("goal 长度不能超过 4000 字符")
            if args.get("goal_budget") is not None:
                if isinstance(args["goal_budget"],bool) or int(args["goal_budget"])<10000:
                    raise ValueError("goal_budget 需为不少于 10000 的整数")
            if args.get("collaboration_mode")=="plan" and "access" not in args:
                access="read-only"
        allowed=("read-only","full","workspace-write") if self.mode=="codex" else ("read-only","write")
        if access not in allowed:
            raise ValueError("不支持的 access")
        jid,new=self.store.submit(DIRECTIONS[self.mode],args,cwd,topic,access,receipt)
        if new:
            self.work.submit(self.run,jid,args)
        return jid
    def run(self,jid,args):
        if not self.store.execute("UPDATE jobs SET status='running',started_at=?,last_event_ts=? WHERE id=? AND status='queued'",(time.time(),time.time(),jid)):
            return
        job=self.store.job(jid)
        tic=time.monotonic()
        partial=None
        reason=None
        try:
            with self.store.lease(self.mode+"/"+job["cwd"].lower()+"/"+job["topic"],1200):
                if self.store.job(jid)["status"]=="stopping":
                    raise InterruptedError("已取消")
                self.store.event(jid,"status","思考中")
                saved={} if args.get("new_session") else self.store.binding(self.mode,job["cwd"],job["topic"])
                if self.mode=="codex":
                    row=self.store.rows("SELECT codex_prefs FROM conversations WHERE cwd=? AND topic=?",(job["cwd"],job["topic"]))[0]
                    prefs=json.loads(row["codex_prefs"] or "{}")
                    tid=saved.get("session_id") if args.get("agy_conversation_id") and saved.get("session_id") else args.get("thread_id") or saved.get("session_id")
                    history=saved.get("baseline",saved) if tid==saved.get("session_id") else {}
                    catalog=self.client.models(cwd=job["cwd"],wait=True)
                    if args.get("override_scope") not in (None,"turn"):
                        raise ValueError("未知 override_scope")
                    meta=resolve_config(catalog,prefs,args,history)
                    meta["collaboration_mode"]=args.get("collaboration_mode","default")
                    meta["enable_consult"]=bool(args.get("enable_consult",True))
                    if args.get("goal"):
                        meta["goal"]=args["goal"].strip()
                        meta["goal_status"]="active"
                    if args.get("goal_budget") is not None:
                        meta["goal_budget"]=int(args["goal_budget"])
                    base=resolve_config(catalog,prefs,{} if meta["override_scope"] else args,history,False)
                    meta["baseline"]={k:base[k] for k in ("model","effort")}
                    self.store.execute("UPDATE jobs SET meta=? WHERE id=?",(packed(meta),jid))
                    args=dict(args,model=meta["model"],effort=meta["effort"])
                    result=self.client.run(jid,args,tid)
                else:
                    meta=dict(model=args.get("model") or DEFAULT_AGY_MODEL,effort=None)
                    self.store.execute("UPDATE jobs SET meta=? WHERE id=?",(packed(meta),jid))
                    result=agy_client.run(self.store,jid,args,saved)
                sid=result.get("session_id")
                if sid:
                    rec=dict(direction=self.mode,cwd=job["cwd"],topic=job["topic"],session_id=sid,
                             turns=(saved.get("turns",0) if saved.get("session_id")==sid else 0)+1,
                             created_at=saved.get("created_at",now_iso()),updated_at=now_iso(),model=result.get("model"),
                             effort=args.get("effort"),last_usage=result.get("usage",{}),project_id=result.get("project_id"))
                    if self.mode=="codex":
                        rec.update(baseline=meta["baseline"],model=meta["model"])
                    with self.store.db() as db:
                        self.store.bind(db,rec)
                model_label=f"{meta['model']} · {meta['effort']}" if self.mode=="codex" else (result.get("model") or "默认模型")
                goal_note=f" ｜ Goal:{result['goal_status']}({result.get('goal_turns',0)}轮)" if result.get("goal_status") else ""
                msg=result["reply"]+"\n\n"+f"会话 {sid} ｜ {job['topic']} ｜ {model_label}{goal_note} ｜ {time.monotonic()-tic:.1f}s ｜ 用量 {packed(result.get('usage',{}))}"
                if result.get("files"):
                    msg+="\n涉及文件："+", ".join(result["files"])
                status="completed"
        except Exception as exc:
            current=self.store.job(jid)
            reason=current["abort_reason"] or ("user_cancel" if current["status"]=="stopping" else "error")
            if isinstance(exc,UnknownDelivery):
                status="needs_check"
            elif reason=="user_cancel":
                status="cancelled"
            else:
                status="failed"
            partial=self.store.partial(jid)
            detail=str(exc).strip()
            if reason=="idle_timeout" and detail in ("","idle_timeout"):
                idle_s,_=time_limits(args)
                msg=f"idle_timeout · 连续 {idle_s} 秒无进展且探活未检测到活动线程，已中止本轮（可在原线程核对产出后续跑）"
            elif detail and detail!=reason:
                msg=f"{reason} · {detail}"
            else:
                msg=reason
            self.store.event(jid,"error",msg)
            if partial:
                msg+="\n\n已保留的部分回复：\n"+partial
        self.store.execute("""UPDATE jobs SET status=?,result=?,duration_sec=?,partial_reply=?,abort_reason=?
                              WHERE id=?""",(status,msg,time.monotonic()-tic,partial,reason,jid))
    def cancel(self,jid):
        self.store.execute("""UPDATE jobs SET abort_reason='user_cancel',
            duration_sec=CASE WHEN status='queued' THEN 0 ELSE duration_sec END,
            status=CASE status WHEN 'queued' THEN 'cancelled' ELSE 'stopping' END
            WHERE id=? AND status IN ('queued','running','waiting_for_input')""",(jid,))
        return self.store.job(jid)
    def refresh(self,force=False):
        if not self.refresh_lock.acquire(False):
            return
        def worker():
            try:
                self.client.quota(force)
            except Exception as exc:
                self.store.set("quota_error",str(exc))
            finally:
                self.refresh_lock.release()
        threading.Thread(target=worker,daemon=True).start()
    def panel(self,args):
        s=self.store
        topics=s.rows("""SELECT c.id,c.session_uid,c.topic,c.display_name,c.agy_conversation_id,c.cwd,c.codex,c.codex_prefs,max(e.seq) last
            FROM conversations c LEFT JOIN events e ON e.conversation=c.id
            GROUP BY c.id ORDER BY last DESC,c.id DESC""")
        key=str(args.get("topic") or "")
        win=str(args.get("agy_conversation_id") or "").strip().lower()
        explicit=args.get("conversation_id")
        scope=next((c for c in topics if c["id"]==explicit),None) if explicit is not None else next(
            (c for c in topics if c["topic"]==key),None)
        if explicit is None and not scope and win:
            scope=next((c for c in topics if str(c.get("agy_conversation_id") or "").lower()==win),None)
        if explicit is None and not scope and topics and not key:
            scope=topics[0]
        cid=scope["id"] if scope else -1
        catalogs={}
        for t in topics:
            cwd=t["cwd"]
            if cwd not in catalogs:
                catalogs[cwd]=self.client.models(cwd=cwd)
            prefs=json.loads(t.pop("codex_prefs") or "{}")
            bound=json.loads(t.pop("codex") or "{}")
            cfg=resolve_config(catalogs[cwd],prefs,{},bound.get("baseline",bound),False)
            t.update(effective_model=cfg["model"],effective_effort=cfg["effort"],
                     previous_effort=prefs.get("previous_effort"),pinned=bool(prefs))
        events=s.panel_events(cid,int(args.get("cursor") or 0))
        active_rows=s.rows("SELECT id,conversation FROM jobs WHERE status IN ('queued','running','waiting_for_input','stopping') ORDER BY created DESC LIMIT 1")
        active_job=active_rows[0] if active_rows else None
        pending_inputs=s.active_pending_inputs(conversation=cid) if cid>=0 else []
        quota=s.get("quota_cache_json",{})
        refresh=s.get("quota_refresh",{})
        queue=s.rows("SELECT * FROM wakeups ORDER BY id DESC LIMIT 50")
        for w in queue:
            if w["status"]=="waiting":
                w.update(wake.preview(s,w,quota,refresh,time.time()))
        if quota_due(quota,refresh,time.time(),bool(args.get("force_quota"))):
            self.refresh(bool(args.get("force_quota")))
        return dict(models=catalogs.get(scope["cwd"],{}) if scope else {},topics=topics,conversation=cid,
                    active_job_id=active_job["id"] if active_job else "",
                    active_conversation=active_job["conversation"] if active_job else -1,
                    pending_inputs=pending_inputs,
                    dismissed_limit_jobs=s.get("dismissed_limit_jobs",[]),
                    events=events,cursor=max((e["seq"] for e in events),default=args.get("cursor",0)),
                    jobs=s.rows("""SELECT id,status,thread_id,access,started_at,last_event_ts,abort_reason,
                        coalesce(duration_sec,? - started_at) duration_sec,
                        json_extract(meta,'$.model') model,json_extract(meta,'$.effort') effort,
                        json_extract(meta,'$.collaboration_mode') collaboration_mode,
                        json_extract(meta,'$.goal') goal,
                        json_extract(meta,'$.goal_status') goal_status,
                        json_extract(meta,'$.goal_turns') goal_turns,
                        (status IN ('running','waiting_for_input') AND direction='agy_to_codex' AND owner=? AND turn_id IS NOT NULL) can_steer,
                        (status IN ('running','waiting_for_input') AND direction='agy_to_codex' AND owner=? AND json_extract(meta,'$.goal_status')='active') can_manage_goal
                        FROM jobs WHERE conversation=? ORDER BY created DESC""",(time.time(),os.getpid(),os.getpid(),cid)),
                    quota=quota,quota_refresh={k:refresh.get(k,0) for k in ("failures","retry_at")},quota_error=s.get("quota_error"),settings={k:s.get(k) for k in DEFAULTS if k!="quota_cache_json"},
                    wakeups=queue,recent=wake.recent(),daemon=wake.status(s))
    def action(self,a):
        action=a["action"]
        p=a.get("payload") or {}
        uid=p.get("session_uid")
        if action in {"set_topic_config","delete_conversation","rename_conversation"} and not uid:
            raise ValueError("缺少会话标识，请重新打开面板")
        if action=="preview_wakeup":
            s=self.store
            rows=s.rows("SELECT * FROM wakeups WHERE id=? AND status='waiting'",(int(p["id"]),))
            if not rows:
                raise ValueError("预约已处理")
            return wake.preview(s,rows[0],s.get("quota_cache_json",{}),s.get("quota_refresh",{}),time.time(),True)
        if action=="preview_recovery":
            rows=self.store.rows("""SELECT j.*,c.codex_prefs FROM jobs j JOIN conversations c ON j.conversation=c.id
                WHERE j.id=? AND j.conversation=? AND j.status IN ('failed','cancelled','needs_check')""",
                (p["job_id"],int(p["conversation_id"])))
            if not rows:
                raise ValueError("无可预览的中断任务")
            j=rows[0]
            original=self.store.rows("SELECT id,status FROM jobs WHERE request_id=?",(j["request_id"],))
            match=original==[dict(id=j["id"],status=j["status"])]
            forward=j["direction"]=="agy_to_codex"
            later="unknown"
            if forward and j["thread_id"] and j["turn_id"]:
                later=wake.has_turn_after(j["thread_id"],j["turn_id"])
            meta=json.loads(j["meta"] or "{}")
            cfg=dict(meta.get("baseline",meta))
            if forward:
                cfg.update(json.loads(j["codex_prefs"] or "{}"))
            pending=self.store.rows("""SELECT id FROM wakeups WHERE thread_id=? AND interrupted_turn_id=?
                AND status IN ('waiting','dispatching','queued','running','needs_check')""",(j["thread_id"],j["turn_id"]))
            safe=match and j["status"]!="needs_check" and later=="no" and not pending
            return dict(request_id=j["request_id"],reserved=bool(pending),matched=match,status=j["status"],later=later,
                        partial=j["partial_reply"] or self.store.partial(j["id"]),reason=j["abort_reason"] or j["status"],
                        last_event_ts=j["last_event_ts"],access=j["access"],model=cfg.get("model"),effort=cfg.get("effort"),
                        prompt="请在原线程核对已有产出，只补齐中断时尚未完成的部分。保持原授权范围，不重复执行已完成的操作。" if safe else "")
        if action=="refresh_models":
            cwd=None
            if p.get("conversation_id") is not None:
                rows=self.store.rows("SELECT cwd FROM conversations WHERE id=?",(int(p["conversation_id"]),))
                if rows:
                    cwd=rows[0]["cwd"]
            cat=self.client.models(force=True,cwd=cwd,wait=True)
            if cat.get("error"):
                if not cat.get("models"):
                    raise RuntimeError("模型目录刷新失败，暂无可用缓存")
                stamp=dt.datetime.fromtimestamp(cat["observed"]).strftime("%Y-%m-%d %H:%M") if cat.get("observed") else "时间未知"
                raise RuntimeError(f"模型目录刷新失败，已保留上次读数（{stamp}）")
            return {"ok":True,"observed":cat.get("observed"),"models":[m.get("displayName") or m["id"] for m in cat.get("models",[])]}
        if action=="set_topic_config":
            cid=int(p["conversation_id"])
            row=self.store.rows("SELECT cwd,codex FROM conversations WHERE id=? AND session_uid=?",(cid,uid))
            if not row:
                raise ValueError("会话不存在")
            values={k:p[k] for k in ("model","effort") if p.get(k)}
            catalog=self.client.models(cwd=row[0]["cwd"],wait=bool(values))
            bound=json.loads(row[0]["codex"] or "{}")
            cfg=resolve_config(catalog,values,{},bound.get("baseline",bound),bool(values))
            if values.get("effort")=="persistent" and p.get("previous_effort") in STANDARD_EFFORTS:
                values["previous_effort"]=p["previous_effort"]
            if not self.store.execute("UPDATE conversations SET codex_prefs=? WHERE id=? AND session_uid=?",(packed(dict(values,updated_at=now_iso())) if values else None,cid,uid)):
                raise ValueError("会话不存在")
            return cfg
        if action=="settings":
            for k,v in p.items():
                if k in ("auto_detect_5h","warmup_enabled","ac_prevent_sleep") and type(v) is bool:
                    continue
                if k=="warmup_time" and isinstance(v,str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",v):
                    continue
                raise ValueError("设置值无效")
            with self.store.db() as db:
                db.executemany("UPDATE settings SET value=? WHERE key=?",[(packed(v),k) for k,v in p.items()])
        elif action=="reserve":
            wake.discover(self.store,p["thread_id"])
        elif action=="dismiss_limit":
            jid=str(p.get("job_id") or "").strip()
            if not jid:
                raise ValueError("缺少 job_id")
            items=[x for x in (self.store.get("dismissed_limit_jobs",[]) or []) if isinstance(x,str) and x!=jid]
            items.append(jid)
            self.store.set("dismissed_limit_jobs",items[-100:])
            return {"ok":True}
        elif action=="cancel_wakeup":
            if not self.store.execute("UPDATE wakeups SET status='cancelled' WHERE id=? AND status='waiting'",(int(p["id"]),)):
                raise ValueError("仅待投递项可取消")
        elif action=="wake_now":
            wake.request_now(self.store,int(p["id"]))
        elif action=="warmup_now":
            return {"status":wake.warmup(self.store,self.client,True)}
        elif action=="steer_job":
            if not uid or not self.store.rows("""SELECT 1 FROM jobs j JOIN conversations c ON c.id=j.conversation
                    WHERE j.id=? AND c.id=? AND c.session_uid=?""",(p.get("job_id"),p.get("conversation_id"),uid)):
                raise ValueError("会话与任务不匹配，请刷新面板")
            return self.dispatch("steer_codex",p)
        elif action=="reply_input":
            if not uid or not self.store.rows("""SELECT 1 FROM pending_inputs pi JOIN conversations c ON c.id=pi.conversation
                    WHERE pi.id=? AND c.id=? AND c.session_uid=?""",(p.get("input_id"),p.get("conversation_id"),uid)):
                raise ValueError("会话与待答请求不匹配，请刷新面板")
            return self.client.reply_input(p.get("input_id"),p.get("answer"),p.get("answers_map"),author="用户")
        elif action=="goal_control":
            if not uid or not self.store.rows("""SELECT 1 FROM jobs j JOIN conversations c ON c.id=j.conversation
                    WHERE j.id=? AND c.id=? AND c.session_uid=?""",(p.get("job_id"),p.get("conversation_id"),uid)):
                raise ValueError("会话与任务不匹配，请刷新面板")
            return self.dispatch("manage_codex_goal",dict(job_id=p.get("job_id"),action=p.get("goal_action") or p.get("action")))
        elif action=="cancel_job":
            return self.cancel(p["job_id"])
        elif action=="rename_conversation":
            cid=int(p["conversation_id"])
            name=re.sub(r"\s+"," ",str(p.get("display_name") or "")).strip()[:80]
            if not self.store.execute("UPDATE conversations SET display_name=? WHERE id=? AND session_uid=?",(name or None,cid,uid)):
                raise ValueError("该对话条目不存在或已删除")
            return {"ok":True,"display_name":name}
        elif action=="delete_conversation":
            self.store.delete_topic(int(p["conversation_id"]),uid)
        else:
            raise ValueError("未知操作")
        return {"ok":True}
    def owner_loop(self):
        while not self.stop.wait(3):
            try:
                for w in self.store.rows("SELECT * FROM wakeups WHERE owner=? AND status='waiting' AND resets_at<=?",(os.getpid(),time.time())):
                    def resume(w):
                        args=dict(thread_id=w["thread_id"],cwd=w["cwd"],access=w["access"],prompt=w["prompt"],
                                  request_id="wake/"+w["interrupted_turn_id"])
                        prior=self.store.rows("""SELECT c.topic FROM jobs j JOIN conversations c ON c.id=j.conversation
                            WHERE j.thread_id=? AND j.turn_id=?""",(w["thread_id"],w["interrupted_turn_id"]))
                        if not prior:
                            return "needs_check"
                        args["topic"]=prior[0]["topic"]
                        args.update(self.store.wake_config(w["thread_id"],w["interrupted_turn_id"]))
                        self.submit(args)
                        return "queued"
                    wake.deliver(self.store,w,self.client.quota(),time.time(),self.client,resume)
            except Exception as exc:
                log_err(f"owner reconciliation: {exc}")
    def request_pool(self,msg):
        name=(msg.get("params") or {}).get("name")
        return self.work if name in ("codex_review","list_antigravity_models") else self.control

    def dispatch(self,name,args):
        if name=="steer_codex" and self.mode=="codex":
            if int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH","0")):
                raise PermissionError("已拦截递归互调")
            jid=args.get("job_id")
            if not isinstance(jid,str) or not jid.strip():
                raise ValueError("job_id 不能为空")
            job=self.store.job(jid)
            if job["status"] not in ("running","waiting_for_input"):
                raise ValueError(f"任务未运行（{job['status']}）")
            if not self.store.rows("SELECT 1 FROM jobs WHERE id=? AND direction='agy_to_codex' AND owner=?",(jid,os.getpid())):
                raise ValueError("请通过发起该 Codex 任务的桥接进程插话")
            if not job["thread_id"] or not job["turn_id"]:
                raise ValueError("turn_id 尚未就绪，请稍后重试。CLI 回退通道不支持插话")
            return self.client.steer(job["thread_id"],job["turn_id"],args.get("message"))
        if name=="reply_codex_input" and self.mode=="codex":
            if int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH","0")):
                raise PermissionError("已拦截递归互调")
            iid=args.get("input_id")
            if not isinstance(iid,str) or not iid.strip():
                raise ValueError("input_id 不能为空")
            return self.client.reply_input(iid,args.get("answer"),args.get("answers_map"),author="Antigravity")
        if name=="manage_codex_goal" and self.mode=="codex":
            if int(os.environ.get("AGY_CODEX_BRIDGE_DEPTH","0")):
                raise PermissionError("已拦截递归互调")
            tid=args.get("thread_id")
            if not tid and args.get("job_id"):
                tid=self.store.job(args["job_id"]).get("thread_id")
            if not isinstance(tid,str) or not tid.strip():
                raise ValueError("请提供有效 thread_id 或已就绪的 job_id")
            return self.client.manage_goal(tid,args.get("action"),args.get("objective"),args.get("token_budget"))
        if name=="open_bridge_panel":
            a=args if isinstance(args,dict) else {}
            view="wake" if a.get("view")=="wake" else "dialogue"
            out={"view":view}
            win=str(a.get("agy_conversation_id") or "").strip().lower()
            topic_arg=str(a.get("topic") or "").strip()
            if a.get("conversation_id") is not None:
                out["conversation_id"]=int(a["conversation_id"])
            elif win:
                out["agy_conversation_id"]=win
                rows=self.store.rows("SELECT id FROM conversations WHERE lower(agy_conversation_id)=? ORDER BY id DESC LIMIT 1",(win,))
                if rows:
                    out["conversation_id"]=rows[0]["id"]
            if "conversation_id" not in out and topic_arg:
                rows=self.store.rows("SELECT id FROM conversations WHERE topic=? ORDER BY id DESC LIMIT 1",(topic_arg,))
                if rows:
                    out["conversation_id"]=rows[0]["id"]
            return out
        if name=="panel_poll":
            return self.panel(args)
        if name=="panel_action":
            return self.action(args)
        if name in ("get_codex_task_status","get_antigravity_task_status"):
            job=self.store.job(args["job_id"])
            job["events"]=self.store.rows("SELECT * FROM events WHERE job_id=? AND seq>? ORDER BY seq LIMIT 100",(args["job_id"],int(args.get("cursor",0))))
            if job["events"]:
                job["cursor"]=job["events"][-1]["seq"]
            return job
        if name in ("cancel_codex_task","cancel_antigravity_task"):
            return self.cancel(args["job_id"])
        if name=="codex_review":
            cfg=resolve_config(self.client.models(cwd=args.get("cwd"),wait=True),{},args,{})
            msg,err=run_codex_review(dict(args,model=cfg["model"],effort=cfg["effort"]))
            if err:
                raise ValueError(msg)
            return msg
        if name=="list_antigravity_models":
            msg,err=run_list_agy_models()
            if err:
                raise ValueError(msg)
            return msg
        col=self.mode
        if name.startswith("list_"):
            rows=self.store.rows(f"SELECT {col} AS data, display_name FROM conversations WHERE {col} IS NOT NULL")
            records=[]
            for r in rows:
                rec=json.loads(r["data"])
                if r.get("display_name"):
                    rec["display_name"]=r["display_name"]
                records.append(rec)
            if args.get("cwd"):
                records=[r for r in records if norm_cwd(r["cwd"]).lower()==norm_cwd(args["cwd"]).lower()]
            records.sort(key=lambda r:r.get("updated_at",""),reverse=True)
            return format_sessions_md(col,records[:max(1,min(50,int(args.get("limit",15))))])
        if name.startswith("reset_"):
            count=self.store.execute(f"UPDATE conversations SET {col}=NULL WHERE cwd=? AND topic=? AND {col} IS NOT NULL",
                                     (resolve_cwd(args.get("cwd")),topic_key_norm(args.get("topic"))))
            return {"removed":bool(count)}
        raise ValueError("未知工具")
    def rpc(self,msg):
        method=msg["method"]
        p=msg.get("params") or {}
        tools=CODEX_TOOLS if self.mode=="codex" else AGY_TOOLS
        resource=dict(uri=URI,name="双 Agent 实时对话",mimeType=MIME,_meta={"ui":{"prefersBorder":False}})
        if method=="initialize":
            return dict(protocolVersion=p.get("protocolVersion","2025-06-18"),capabilities={"tools":{"listChanged":False},"resources":{}},
                        serverInfo={"name":self.mode+"-bridge","version":"2.1.0"})
        if method=="tools/list":
            return {"tools":tools}
        if method=="resources/list":
            return {"resources":[resource] if self.mode=="codex" else []}
        if method=="resources/read" and self.mode=="codex" and p.get("uri")==URI:
            return {"contents":[dict(resource,text=(ROOT/"ui/dist/panel.html").read_text(encoding="utf-8"))]}
        if method=="ping":
            return {}
        if method=="prompts/list":
            return {"prompts":[]}
        if method=="tools/call" and p["name"] in {t["name"] for t in tools}:
            try:
                return tool_result(self.dispatch(p["name"],p.get("arguments",{})))
            except Exception as exc:
                return tool_result(str(exc),True)
        raise ValueError("不支持的 MCP 方法或资源")
def tool_result(value,error=False):
    out={"content":[{"type":"text","text":value if isinstance(value,str) else packed(value)}],"isError":error}
    if isinstance(value,dict):
        out["structuredContent"]=value
    return out

def poll_pending(store,pending,send):
    for rid,(jid,frame,deadline,token) in list(pending.items()):
        try:
            job=store.job(jid)
            if job["status"] not in FINAL and job["status"] not in HOLD and time.monotonic()<deadline:
                continue
            result=finish_result(job)
        except Exception:
            result=tool_result(f"无法读取任务 job_id={jid}，请核对原 request_id，勿重复投递",True)
        try:
            send(rid,frame,result)
            store.execute("DELETE FROM pending_replies WHERE token=?",(token,))
        except Exception as exc:
            log_err(f"任务回执异常 {jid}: {type(exc).__name__}")
        finally:
            pending.pop(rid,None)

def serve(mode):
    b=Bridge(mode)
    pending={}
    guard=threading.Lock()
    def send(rid,frame,result=None,error=None):
        msg={"jsonrpc":"2.0","id":rid}
        msg.update({"error":error} if error else {"result":result})
        with _STDOUT_LOCK:
            write_rpc_message(msg,frame)
    def poll():
        while not b.stop.wait(.12):
            with guard:
                poll_pending(b.store,pending,send)
    def process(msg,frame,received):
        rid=msg["id"]
        try:
            p=msg.get("params",{})
            if msg["method"]=="tools/call" and p.get("name")=="ask_"+mode:
                token=uuid.uuid4().hex
                jid=b.submit(p.get("arguments",{}),receipt=token)
                with guard:
                    pending[rid]=(jid,frame,received+b.wait,token)
            else:
                send(rid,frame,b.rpc(msg))
        except Exception as exc:
            if msg["method"]=="tools/call":
                send(rid,frame,tool_result(str(exc),True))
            else:
                send(rid,frame,error={"code":-32601,"message":str(exc)})
    threading.Thread(target=poll,daemon=True).start()
    if mode=="codex":
        threading.Thread(target=b.owner_loop,daemon=True).start()
    try:
        while True:
            msg,frame=read_rpc_message()
            if msg is None:
                break
            if "id" not in msg:
                continue
            pool=b.request_pool(msg)
            pool.submit(process,msg,frame,time.monotonic())
    finally:
        b.stop.set()
        b.control.shutdown()
        b.work.shutdown()
        b.client.close()

def finish_result(job):
    if job["status"] in FINAL:
        response=tool_result(job["result"] or job["status"],job["status"]!="completed")
        response["structuredContent"]={k:v for k,v in job.items() if k!="result"}
        return response
    out={k:job[k] for k in ("job_id","topic","thread_id","turn_id","status","cursor","goal_status","goal_turns") if job.get(k) is not None}
    if job.get("pending_input"):
        out["pending_input"]=job["pending_input"]
        out["hint"]="Codex 正在等待回复（未中断当前模式），请调用 reply_codex_input(input_id=..., answer=...) 原位续跑。"
    return tool_result(out)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=["codex","antigravity"],required=True)
    serve(parser.parse_args().mode)
