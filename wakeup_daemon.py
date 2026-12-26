"""Current-user wakeup scheduler. All Codex-owned databases are opened read-only."""
import argparse
import ctypes
import datetime as dt
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import closing

from bridge_env import resolve_cwd,CONFIG,HIDDEN,build_env,find_codex_exe,log_err
from codex_client import Client,cli_command,cli_events,quota_valid,WINDOWS
from store import Store,PROMPTS,pid_dead

BASE=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))
def cwd_key(raw):
    return os.path.normcase(os.path.realpath(raw)).removeprefix("\\\\?\\") if raw else ""

def read_rows(file,sql,args=()):
    with closing(sqlite3.connect((BASE/file).as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.row_factory=sqlite3.Row
        return [dict(r) for r in db.execute(sql,args)]

def has_turn_after(tid,turn):
    try:
        rows=read_rows("thread_history_1.sqlite","""SELECT a.rollout_ordinal anchor, MAX(b.rollout_ordinal) latest
            FROM thread_turns a JOIN thread_turns b ON b.thread_id=a.thread_id
            WHERE a.thread_id=? AND a.turn_id=? GROUP BY a.rollout_ordinal""",(tid,turn))
        if rows and None not in rows[0].values():
            return "yes" if rows[0]["latest"]>rows[0]["anchor"] else "no"
    except (sqlite3.Error,OSError):
        pass
    return "unknown"

def policy_access(policy,cwd):
    p=json.loads(policy)
    if p.get("type") in ("workspaceWrite","workspace-write"):
        allowed={cwd_key(cwd)}
        roots=p.get("writableRoots",p.get("writable_roots",[]))
        if p.get("networkAccess") or p.get("network_access") or any(cwd_key(x) not in allowed for x in roots):
            return None
        return "workspace-write"
    if p.get("type")=="readOnly":
        return "read-only"
    if p.get("type") in PROMPTS:
        return p["type"]
    fs=p.get("file_system",{})
    if p.get("type")!="managed" or fs.get("type")!="restricted":
        return None
    entries=fs.get("entries",[])
    if not entries:
        return None
    writes=[e["path"] for e in entries if e.get("access")=="write"]
    if not writes:
        return "read-only"
    if any(cwd_key(x.get("path",""))==cwd_key(cwd) or x.get("value",{}).get("kind")=="project_roots" for x in writes):
        return "workspace-write"
    return None

def native(tid):
    rows=read_rows("state_5.sqlite","SELECT * FROM threads WHERE id=? AND archived=0 AND (has_user_event=1 OR length(first_user_message)>0) AND source NOT LIKE '%subagent%' LIMIT 1",(tid,))
    return rows[0] if rows else None

def original_context(state,turn):
    """Inspect the original turn context even when a newer client changed thread defaults."""
    try:
        with open(state["rollout_path"],"rb") as f:
            for line in f:
                if b'turn_context' not in line[:110] or turn.encode() not in line:
                    continue
                rec=json.loads(line)
                p=rec.get("payload",{})
                if rec.get("type")=="turn_context" and p.get("turn_id")==turn:
                    return p
    except (OSError,ValueError):
        pass
    return {}

def exact_authority(state,turn):
    p=original_context(state,turn)
    if not p or cwd_key(p.get("cwd",""))!=cwd_key(state["cwd"]):
        return None
    original=p.get("permission_profile") or p.get("sandbox_policy")
    current=json.loads(state["sandbox_policy"])
    if current!=original or state.get("approval_mode")!=p.get("approval_policy"):
        return None
    return policy_access(json.dumps(original),state["cwd"])

def rollout_reset(path,ended):
    try:
        with open(path,"rb") as f:
            f.seek(max(0,os.fstat(f.fileno()).st_size-1500000))
            lines=f.read().splitlines()
        for line in reversed(lines):
            if b'"rate_limits"' not in line:
                continue
            try:
                rec=json.loads(line)
                rl=rec["payload"]["rate_limits"]
                ts=dt.datetime.fromisoformat(rec["timestamp"].replace("Z","+00:00")).timestamp()
                if not rl or rl.get("limit_id") not in ("codex",None) or abs(ts-ended)>180:
                    continue
                for key in ("primary","secondary"):
                    w=rl.get(key) or {}
                    if w.get("window_minutes")==300 and w.get("used_percent",0)>=100 and w.get("resets_at",0)>ended:
                        return w["resets_at"]
            except (ValueError,KeyError,TypeError):
                continue
    except OSError:
        pass
    return None

def recent():
    try:
        return read_rows("state_5.sqlite","""SELECT id,title,cwd FROM threads WHERE archived=0 AND (has_user_event=1 OR length(first_user_message)>0)
            AND source NOT LIKE '%subagent%' ORDER BY updated_at DESC LIMIT 20""")
    except sqlite3.Error:
        return []

def discover(store,tid=None):
    since=store.get("monitor_since",time.time())
    sql="""SELECT thread_id,turn_id,completed_at,error_json FROM thread_turns WHERE status='failed'
        AND error_json IS NOT NULL AND completed_at>=?"""
    args=[0 if tid else since]
    if tid:
        sql+=" AND thread_id=?"
        args.append(tid)
    for r in read_rows("thread_history_1.sqlite",sql+" ORDER BY completed_at DESC LIMIT 60",args):
        err_low=r["error_json"].lower()
        if "usagelimitexceeded" not in err_low and "usage_limit" not in err_low:
            continue
        thread=native(r["thread_id"])
        if not thread or has_turn_after(r["thread_id"],r["turn_id"])!="no":
            continue
        access=exact_authority(thread,r["turn_id"])
        reset=rollout_reset(thread["rollout_path"],r["completed_at"])
        q=store.get("quota_cache_json",{})
        window=q.get("5h",{})
        if not reset and abs(q.get("observed",0)-r["completed_at"])<120 and window.get("used",0)>=100:
            reset=window.get("reset")
        if access in PROMPTS and reset:
            store.reserve(r["thread_id"],r["turn_id"],thread["cwd"],access,reset)
            if tid:
                return
    if tid and not store.rows("SELECT id FROM wakeups WHERE thread_id=? AND status='waiting'",(tid,)):
        raise ValueError("未找到可核实的原任务 5h 中断与权限记录")

def desktop_running():
    # Package GUI runs in app\Codex.exe. resources\codex.exe is the CLI.
    script=r"""$me=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $session=(Get-Process -Id $PID).SessionId
    $apps=Get-CimInstance Win32_Process -Filter "Name='Codex.exe'" -ErrorAction Stop
    foreach($p in $apps){if($p.SessionId -eq $session -and $p.ExecutablePath -match '\\OpenAI\.Codex_[^\\]+\\app\\Codex\.exe$' -and (Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid).Sid -eq $me){'GUI';exit 0}}
    'ABSENT'"""
    p=subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",script],env=build_env(),creationflags=HIDDEN,capture_output=True,timeout=12)
    return {b"GUI":True,b"ABSENT":False}.get(p.stdout.strip())

def queue_state(code,output):
    return "queued" if code==0 else "needs_check"

def no_cli_owner(exclude=0):
    script=f"""$ErrorActionPreference='Stop'
$others=@(Get-CimInstance Win32_Process -Filter "Name='codex.exe'" | Where-Object {{ $_.ProcessId -ne {int(exclude)} }})
if($others.Count -eq 0){{'CLEAR'}}"""
    p=subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",script],env=build_env(),
                     capture_output=True,timeout=12,creationflags=HIDDEN)
    return p.returncode==0 and p.stdout.strip()==b"CLEAR"

def quota_block(q,now):
    if not quota_valid(q):
        return "额度暂未获取"
    if not 0<=now-q.get("observed",0)<=90:
        return "额度已过期"
    for key in WINDOWS:
        if q[key].get("reset") and q[key]["reset"]<=now:
            return key+" 已到重置点，等待读数"
        if q[key]["used"]>=100:
            return key+" 已用尽"
    return ""

def can_run(q,now):
    return not quota_block(q,now)

def preview(store,w,q,state,now,detail=False):
    """Read-only estimate. Never claims the queue or bypasses deliver's final checks."""
    ready=w["resets_at"]+store.get("buffer_seconds")
    reason="等待重置及缓冲" if now<ready else ""
    reason=reason or ("等待读数重试" if state.get("failures") else quota_block(q,now))
    if not reason and detail:
        later=has_turn_after(w["thread_id"],w["interrupted_turn_id"])
        if later!="no":
            reason="已有后续轮次" if later=="yes" else "无法核对后续轮次"
        else:
            try:
                ctx=native(w["thread_id"])
                if not ctx or cwd_key(ctx["cwd"])!=cwd_key(w["cwd"]) or exact_authority(ctx,w["interrupted_turn_id"])!=w["access"]:
                    reason="目录或权限无法确认"
            except (OSError,sqlite3.Error,ValueError,KeyError):
                reason="无法读取原权限"
    return dict(read_only=True,blocked_reason=reason,next_check_at=max(ready,state.get("retry_at",0),now+(3 if w.get("owner") else 12)),
                pending_checks="投递时复查原线程、权限、进程与队列")

def check_wake(store,w,q,now):
    if w["status"]!="waiting" or now<w["resets_at"]+store.get("buffer_seconds") or not can_run(q,now):
        return False
    result=has_turn_after(w["thread_id"],w["interrupted_turn_id"])
    store.execute("UPDATE wakeups SET check_result=?,status=CASE WHEN ?='yes' THEN 'superseded' ELSE status END WHERE id=? AND status='waiting'",(result,result,w["id"]))
    return result=="no"

def request_now(store,wid):
    rows=store.rows("SELECT resets_at FROM wakeups WHERE id=? AND status='waiting'",(wid,))
    if not rows:
        raise ValueError("该预约已处理")
    if time.time()<rows[0]["resets_at"]+store.get("buffer_seconds"):
        raise ValueError("尚未到重置时间加缓冲期")
    store.set("wake_signal",time.time())

def deliver(store,w,q,now,client=None,owner_call=None):
    started=time.monotonic()
    def still_fresh():
        latest=store.get("quota_cache_json",{})
        sample=latest if latest.get("observed",0)>q.get("observed",0) else q
        return can_run(sample,now+time.monotonic()-started) and not store.get("quota_refresh",{}).get("failures")
    if not check_wake(store,w,q,now):
        return
    if w["owner"] and w["owner"]!=os.getpid() and not pid_dead(w["owner"]):
        return
    tid=w["thread_id"]
    state=native(tid)
    if not state or cwd_key(state["cwd"])!=cwd_key(w["cwd"]) or exact_authority(state,w["interrupted_turn_id"])!=w["access"]:
        store.execute("UPDATE wakeups SET status='needs_check' WHERE id=? AND status='waiting'",(w["id"],))
        return
    try:
        if (BASE/"queue_1.sqlite").is_file() and read_rows("queue_1.sqlite","SELECT 1 FROM queued_items WHERE thread_id=? LIMIT 1",(tid,)):
            return
    except (sqlite3.Error,OSError):
        return
    gui=desktop_running() if not owner_call else False
    if gui is None:
        return
    # An external thread's owner cannot be disproved merely from absence of the GUI.
    if not gui and not owner_call:
        if not no_cli_owner(client.proc.pid if client and client.proc else 0):
            return
        # A generic CLI profile cannot reproduce arbitrary custom write roots or deny rules.
        if not w["owner"] and w["access"]=="workspace-write":
            p=original_context(state,w["interrupted_turn_id"]).get("sandbox_policy",{})
            if p.get("type")!="workspace-write" or p.get("writable_roots") or p.get("network_access"):
                return
    # Owner/process checks can outlive the freshness window.
    if not still_fresh():
        return
    if not store.execute("UPDATE wakeups SET status='dispatching',updated=? WHERE id=? AND status='waiting'",(now,w["id"])):
        return
    status="needs_check"
    try:
        if has_turn_after(tid,w["interrupted_turn_id"])!="no":
            return
        if not still_fresh():
            status="waiting"
            return
        if owner_call:
            status=owner_call(w)
        elif (cfg:=store.wake_config(tid,w["interrupted_turn_id"])).get("collaboration_mode")=="plan" or cfg.get("goal"):
            # Neither desktop queue nor exec resume can enforce Plan or native Goal mode.
            return  # finally marks this reservation needs_check
        elif gui:
            cmd=[find_codex_exe(),*CONFIG,"queue","--thread",tid,"--message",w["prompt"],"--resume","-C",w["cwd"]]
            p=subprocess.run(cmd,creationflags=HIDDEN,env=build_env(),capture_output=True,timeout=45)
            status=queue_state(p.returncode,p.stdout+p.stderr)
        else:
            # Only bridge-owned threads can reach this path after confirmed owner exit.
            client.start()
            if not still_fresh() or has_turn_after(tid,w["interrupted_turn_id"])!="no":
                status="waiting"
                return
            cmd=cli_command(w["cwd"],w["access"],"-",tid,**store.wake_config(tid,w["interrupted_turn_id"]))
            p=subprocess.run(cmd,input=w["prompt"].encode(),creationflags=HIDDEN,cwd=w["cwd"],env=build_env(),capture_output=True,timeout=1200)
            if p.returncode==0 and any(x.get("type")=="turn.completed" and not x.get("error") for x in cli_events(p.stdout.splitlines())):
                status="completed"
    finally:
        store.execute("UPDATE wakeups SET status=?,updated=? WHERE id=?",(status,time.time(),w["id"]))

def warmup_allowed(q,now):
    if not can_run(q,now):
        return False
    w=q["5h"]
    reset=w.get("reset")
    # Idle accounts report resetsAt ~= now + 18000s (rolling 5h preview) with used == 0.
    return w["used"]==0 and (reset is None or reset<=now or reset>=now+17880)

def _warmup_in_window(clock,target_hm,window_mins=15):
    try:
        hh,mm=map(int,str(target_hm).split(":"))
    except ValueError:
        return False
    cur=clock.hour*60+clock.minute
    tgt=hh*60+mm
    return 0<=cur-tgt<window_mins

def warmup(store,client,manual=False,clock=None):
    clock=clock or dt.datetime.now().astimezone()
    if not manual and (not store.get("warmup_enabled") or not _warmup_in_window(clock,store.get("warmup_time"))):
        return "disabled_or_not_due"
    day=clock.date().isoformat()
    if not manual:
        with store.db() as db:
            inserted=db.execute("INSERT OR IGNORE INTO settings VALUES (?,?)",("warmup/"+day,'"checking"')).rowcount
        if not inserted:
            return "already_checked"
    quota=client.quota(True)
    if not warmup_allowed(quota,time.time()):
        return "skipped"
    cwd=resolve_cwd(None)
    cmd=cli_command(cwd,"read-only","-",ephemeral=True)
    p=subprocess.run(cmd,input=store.get("warmup_prompt").encode(),creationflags=HIDDEN,cwd=cwd,env=build_env(),capture_output=True,timeout=100)
    if p.returncode==0:
        store.set("warmup/"+day,"completed")
        return "completed"
    return "failed"

def sleep_flags(ac,pending,enabled):
    return 0x80000000 | int(bool(ac and pending and enabled))

def power(store,pending):
    raw=(ctypes.c_ubyte*12)()
    ok=ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(raw))
    flags=sleep_flags(ok and raw[0]==1,pending,store.get("ac_prevent_sleep"))
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint32(flags))

def reconcile(store):
    for w in store.rows("SELECT * FROM wakeups WHERE status IN ('queued','running','dispatching')"):
        newer=has_turn_after(w["thread_id"],w["interrupted_turn_id"])
        if newer=="yes":
            turns=read_rows("thread_history_1.sqlite","SELECT status FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1",(w["thread_id"],))
            status={"completed":"completed","inProgress":"running","in_progress":"running","running":"running"}.get(turns[0]["status"],"needs_check")
            store.execute("UPDATE wakeups SET status=? WHERE id=?",(status,w["id"]))
        elif w["status"]=="dispatching" and time.time()-w["updated"]>1250:
            store.execute("UPDATE wakeups SET status='needs_check' WHERE id=? AND status='dispatching'",(w["id"],))

def tick(store,client):
    now=time.time()
    store.set("daemon",dict(pid=os.getpid(),heartbeat=now))
    if store.get("auto_detect_5h"):
        discover(store)
    reconcile(store)
    waiting=store.rows("SELECT * FROM wakeups WHERE status='waiting' ORDER BY resets_at")
    due_soon=any(w["resets_at"]+store.get("buffer_seconds")<now+300 for w in waiting)
    active=bool(store.rows("SELECT 1 FROM wakeups WHERE status IN ('running','dispatching') LIMIT 1"))
    warmup_soon=bool(store.get("warmup_enabled")) and _warmup_in_window(dt.datetime.now().astimezone()+dt.timedelta(minutes=15),store.get("warmup_time"),30)
    # Keep AC system awake whenever an overnight waiting wakeup, active dispatch, or imminent daily warmup exists.
    power(store,bool(waiting) or active or warmup_soon)
    if due_soon:
        q=client.quota()
        for w in waiting:
            deliver(store,w,q,time.time(),client)
    warmup(store,client)

def status(store):
    info=store.get("daemon",{})
    return dict(**info,online=bool(info and time.time()-info["heartbeat"]<60 and not pid_dead(info["pid"])),
                warmup_enabled=store.get("warmup_enabled"),warmup_time=store.get("warmup_time"))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["run","run-once","status","warmup-now"])
    op=p.parse_args().action
    store=Store()
    if op=="status":
        print(json.dumps(status(store)))
        return
    client=Client(store)
    if op=="warmup-now":
        print(warmup(store,client,True))
        client.close()
        return
    with store.lease("daemon",0):
        if not store.get("monitor_since"):
            store.set("monitor_since",time.time())
        try:
            while True:
                try:
                    tick(store,client)
                except Exception as exc:
                    store.set("daemon_error",str(exc))
                    log_err(f"wakeup: {exc}")
                    if op=="run-once":
                        raise
                if op=="run-once":
                    return
                signal=store.get("wake_signal")
                for _ in range(12):
                    time.sleep(1)
                    if store.get("wake_signal")!=signal:
                        break
        finally:
            power(store,False)
            client.close()

if __name__=="__main__":
    main()
