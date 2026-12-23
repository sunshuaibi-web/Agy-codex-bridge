"""Persistent stdio RPC transport and turn event adapter."""
import random
import itertools
import json
import queue
import re
import subprocess
import threading
import time
from concurrent.futures import Future
from pathlib import Path

from bridge_env import CONFIG, HIDDEN, build_env, find_codex_exe
from store import PROMPTS

EFFORTS=("low","medium","high","xhigh","max","ultra")

class UnknownDelivery(RuntimeError):
    pass

def cli_events(lines):
    for line in lines:
        try:
            msg=json.loads(line)
        except (ValueError,UnicodeError):
            continue  # CLI banners and warnings are not model activity.
        if isinstance(msg,dict):
            yield msg

def time_limits(args):
    idle=int(args.get("idle_timeout_sec",300))
    wall=args.get("max_wall_sec")
    if wall is None:
        wall=max(600,int(args["timeout_sec"])) if "timeout_sec" in args else 3600
    return max(60,min(1800,idle)),max(120,min(7200,int(wall)))


class Watchdog:
    """Use monotonic time for limits, wall time only for the panel."""
    def __init__(self,store,jid,args):
        self.store=store
        self.jid=jid
        self.idle,self.wall=time_limits(args)
        self.start=self.last_activity=time.monotonic()
        self.last_write=self.start
        self.event_ts=time.time()
        self.reason=None

    def activity(self):
        self.last_activity=time.monotonic()
        self.event_ts=time.time()
        if self.store is not None and self.last_activity-self.last_write>=1:
            self.persist()

    def persist(self):
        self.store.execute("UPDATE jobs SET last_event_ts=? WHERE id=?",(self.event_ts,self.jid))
        self.last_write=self.last_activity

    def check(self,cancelled):
        if self.reason:
            return self.reason
        now=time.monotonic()
        if cancelled:
            self.reason="user_cancel"
        elif now-self.start>=self.wall:
            self.reason="max_wall_timeout"
        elif now-self.last_activity>=self.idle:
            self.reason="idle_timeout"
        if self.reason and self.store is not None:
            self.store.execute("UPDATE jobs SET abort_reason=? WHERE id=?",(self.reason,self.jid))
        return self.reason

    def monitor(self,proc):
        while proc.poll() is None:
            if self.check(self.store is not None and self.store.job(self.jid)["status"]=="stopping"):
                proc.kill()
                return
            time.sleep(.25)

    def check_exit(self):
        if self.reason:
            raise InterruptedError(self.reason)


class TurnUsage:
    """Count the first new step, then differences between thread snapshots."""
    def __init__(self,baseline=None):
        self.previous=baseline
        self.value={}
        self.source=None

    def update(self,usage):
        total=usage.get("total") or {}
        last=usage.get("last") or {}
        delta={}
        if total and self.previous is not None:
            delta={k:v-self.previous.get(k,0) for k,v in total.items() if isinstance(v,int)}
            if any(v<0 for v in delta.values()):
                delta={}
        if delta:
            self.source=self.source or "total_delta"
        elif last:
            delta=last
            if self.source!="partial":
                self.source="last_steps" if not total else "first_last_then_delta"
        else:
            self.source="partial"
        for key,value in delta.items():
            if isinstance(value,int):
                self.value[key]=self.value.get(key,0)+value
        # After a last-only step we cannot subtract a stale thread total.
        self.previous=total or None


WINDOWS=("5h","7d")

def quota_valid(q):
    if not isinstance(q,dict) or type(q.get("observed")) not in (float,int):
        return False
    for key in WINDOWS:
        window=q.get(key,{})
        if not isinstance(window,dict):
            return False
        used=window.get("used")
        reset=window.get("reset")
        if type(used) not in (float,int) or not 0<=used<=100:
            return False
        if reset is not None and (type(reset) not in (float,int) or not 0<reset<1e12):
            return False
    return True

def quota_due(q,state,now,force=False):
    if now<state.get("lease_until",0):
        return False
    if force:
        return now>=state.get("manual_at",0)+5
    if now<state.get("retry_at",0):
        return False
    return bool(state.get("failures") or not quota_valid(q) or not 0<=now-q.get("observed",0)<60
                or any(q[k].get("reset") and q[k]["reset"]<=now for k in WINDOWS))

def quota_windows(raw):
    buckets=raw.get("rateLimitsByLimitId") or {}
    data=buckets.get("codex") or raw.get("rateLimits") or {}
    result={"observed":time.time()}
    if data.get("limitId") not in (None,"codex"):
        return result
    for name in ("primary","secondary"):
        w=data.get(name) or {}
        label={300:"5h",10080:"7d"}.get(w.get("windowDurationMins"))
        if label and isinstance(w.get("usedPercent"),(float,int)):
            result[label]={"used":w["usedPercent"],"reset":w.get("resetsAt")}
    return result

def cli_command(cwd,access,prompt,thread=None,ephemeral=False,model=None,effort=None):
    cmd=[find_codex_exe(),*CONFIG,"-c",'approval_policy="never"',"-c",f'sandbox_mode="{access}"',"-C",cwd,"exec"]
    if thread:
        cmd+=["resume"]
    cmd+=["--skip-git-repo-check","--json"]
    if ephemeral:
        cmd+=["--ephemeral"]
    if model:
        cmd+=["-m",model]
    if effort:
        cmd+=["-c",f'model_reasoning_effort="{effort}"']
    return cmd+([thread] if thread else [])+[prompt]

SANDBOX_RANK={"read-only":0,"workspace-write":1,"danger-full-access":2}

def sandbox_mode_from_policy(policy):
    if not isinstance(policy,dict):
        return None
    return {"dangerFullAccess":"danger-full-access","workspaceWrite":"workspace-write","readOnly":"read-only"}.get(policy.get("type"))

def sandbox_policy(access,cwd):
    if access=="danger-full-access":
        return {"type":"dangerFullAccess"}
    if access=="workspace-write":
        roots=[cwd]
        return {"type":"workspaceWrite","writableRoots":roots,"networkAccess":False}
    return {"type":"readOnly"}

def resolve_config(catalog,prefs,args,history,validate=True):
    models={m["id"]:m for m in catalog.get("models",[])}
    defaults=catalog.get("defaults",{})
    selected={}
    sources={}
    for key in ("model","effort"):
        fallback=defaults.get(key)
        if key=="model":
            fallback=fallback or next((m["id"] for m in models.values() if m.get("isDefault")),None)
        else:
            entry=models.get(selected["model"],{})
            if selected["model"]!=defaults.get("model") or not fallback:
                fallback=entry.get("defaultReasoningEffort")
        candidates=[("turn",args.get(key) if args.get("override_scope")=="turn" else None),
                    ("pinned",prefs.get(key)),("argument",args.get(key)),("thread",history.get(key)),("default",fallback)]
        sources[key],selected[key]=next(((s,v) for s,v in candidates if v),(None,None))
    if validate:
        model=models.get(selected["model"])
        if not model:
            raise ValueError("模型目录未就绪或模型不可用")
        effort=selected["effort"]
        if effort not in EFFORTS or effort not in model["supportedReasoningEfforts"]:
            raise ValueError(f"{model['id']} 不支持思考强度 {effort}")
    return dict(**selected,source=sources,override_scope=args.get("override_scope"))

class TextStream:
    def __init__(self,emit):
        self.emit=emit
        self.text={}
        self.pending={}
        self.last=0
        self.finals=[]
    def flush(self):
        for item,part in self.pending.items():
            self.emit("delta",part,item)
        self.pending.clear()
        self.last=time.monotonic()
    def delta(self,item,part):
        self.text[item]=self.text.get(item,"")+part
        self.pending[item]=self.pending.get(item,"")+part
        if time.monotonic()-self.last>=.12:
            self.flush()
    def complete(self,item,body,final=False):
        self.pending.pop(item,None)
        self.text[item]=body
        self.emit("message",body,item)
        if final and item not in self.finals:
            self.finals.append(item)
    def answer(self):
        self.flush()
        return "\n\n".join(self.text[k] for k in self.finals or self.text)

class Client:
    def __init__(self,store):
        self.store=store
        self.lifecycle=threading.RLock()
        self.lock=threading.RLock()
        self.ids=itertools.count(1)
        self.pending={}
        self.channels={}
        self.proc=None
        self.exe=None
        self.started_at=0.0
        self.identity=None
        self.catalog_lock=threading.Lock()
        self.refreshing={}
    def close(self):
        with self.lifecycle:
            if self.proc:
                self.proc.terminate() if self.proc.poll() is None else None
                self.proc.wait(timeout=10)
                self.reader.join(timeout=5)
                self.proc.stdin.close()
                self.proc.stdout.close()
                self.proc=None
            self.exe=None
            self.started_at=0.0
            self.identity=None
    def start(self,force_restart=False):
        with self.lifecycle:
            exe=find_codex_exe()
            if self.proc and self.proc.poll() is None and self.identity:
                upgraded=bool(self.exe and self.exe.lower()!=exe.lower())
                if not force_restart and not upgraded:
                    return
                with self.lock:
                    if self.channels:
                        return
            self.close()
            self.proc=subprocess.Popen([exe,"app-server","--stdio",*CONFIG],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=build_env(),creationflags=HIDDEN)
            self.exe=exe
            self.started_at=time.time()
            self.reader=threading.Thread(target=self._read,args=(self.proc,),daemon=True)
            self.reader.start()
            try:
                self.rpc("initialize",{"clientInfo":{"name":"agy_bridge","version":"2.1.0"}})
                self.send({"method":"initialized"})
                account=self.rpc("account/read",{"refreshToken":False}).get("account") or {}
                if account.get("type")!="chatgpt":
                    raise PermissionError("需要官方 ChatGPT 登录")
                self.identity=account["type"]
            except Exception:
                self.close()
                raise
    def send(self,obj):
        with self.lock:
            self.proc.stdin.write((json.dumps(obj)+"\n").encode())
            self.proc.stdin.flush()
    def rpc(self,method,params,timeout=20):
        rid=next(self.ids)
        f=Future()
        with self.lock:
            self.pending[rid]=f
        try:
            self.send(dict(id=rid,method=method,params=params))
            return f.result(timeout)
        finally:
            with self.lock:
                self.pending.pop(rid,None)
    def _read(self,proc):
        try:
            for line in proc.stdout:
                msg=json.loads(line)
                with self.lock:
                    if "method" not in msg:
                        f=self.pending.get(msg.get("id"))
                        if f and not f.done():
                            if "error" in msg:
                                f.set_exception(RuntimeError(str(msg["error"].get("message","RPC error"))))
                            else:
                                f.set_result(msg.get("result",{}))
                        continue
                    if "id" in msg:
                        self.send({"id":msg["id"],"error":{"code":-32601,"message":"Unattended request declined"}})
                        continue
                    params=msg.get("params",{})
                    chan=self.channels.get(params.get("threadId"))
                    if chan:
                        chan.put((msg["method"],params))
                if msg["method"]=="account/rateLimits/updated":
                    update=quota_windows(params)
                    if quota_valid(update) and all(not update[k].get("reset") or update[k]["reset"]>update["observed"] for k in WINDOWS):
                        self._quota_state(value=update)
        finally:
            with self.lock:
                for f in self.pending.values():
                    if not f.done():
                        f.set_exception(ConnectionError("app-server disconnected"))
                for chan in self.channels.values():
                    chan.put(("disconnect",{}))
    @staticmethod
    def _models_source_sig():
        import os
        cache=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"models_cache.json"
        try:
            st=cache.stat()
            cache_sig=f"{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            cache_sig=""
        try:
            exe=find_codex_exe().lower()
        except Exception:
            exe=""
        return f"{exe}|{cache_sig}"
    def _fetch_model_entries(self):
        entries=[]
        params={}
        while True:
            page=self.rpc("model/list",params)
            for row in page["data"]:
                if row.get("hidden"):
                    continue
                model={k:row.get(k) for k in ("id","displayName","isDefault","defaultReasoningEffort")}
                model["supportedReasoningEfforts"]=[x["reasoningEffort"] if isinstance(x,dict) else x for x in row["supportedReasoningEfforts"]]
                entries.append(model)
            cursor=page.get("nextCursor")
            if not cursor:
                break
            params={"cursor":cursor}
        return entries
    def models(self,force=False,cwd=None,wait=False):
        key="model_catalog/"+str(cwd or "").casefold()
        cached=self.store.get(key,{})
        now=time.time()
        sig=self._models_source_sig()
        sig_changed=bool(cached.get("source_sig") and cached.get("source_sig")!=sig)
        if not force and not sig_changed and (now-cached.get("observed",0)<300 or cached.get("retry_at",0)>now):
            return cached
        def refresh():
            try:
                was_running=bool(self.proc and self.proc.poll() is None and self.identity)
                before_sig=self._models_source_sig()
                if force:
                    self.start(force_restart=True)
                else:
                    self.start()
                entries=self._fetch_model_entries()
                # app-server refreshes /models asynchronously right after startup; briefly wait so new releases are captured.
                if (force or not was_running) and self.proc is not None:
                    deadline=time.monotonic()+3.2
                    while time.monotonic()<deadline:
                        time.sleep(0.45)
                        cur_sig=self._models_source_sig()
                        fresh=self._fetch_model_entries()
                        if fresh:
                            changed=[m["id"] for m in fresh]!=[m["id"] for m in entries]
                            entries=fresh
                            if changed or (cur_sig and cur_sig!=before_sig):
                                break
                if not entries:
                    raise ValueError("模型目录为空")
                cfg=self.rpc("config/read",{"cwd":cwd} if cwd else {})["config"]
                self.store.set(key,dict(models=entries,defaults=dict(model=cfg.get("model"),effort=cfg.get("model_reasoning_effort")),
                                        observed=time.time(),source_sig=self._models_source_sig()))
            except Exception as exc:
                # A concurrent MCP process may already have refreshed the same workspace.
                with self.store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    row=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
                    last=json.loads(row[0]) if row else cached
                    if last.get("observed",0)<=cached.get("observed",0):
                        last.update(error=str(exc) or type(exc).__name__,retry_at=time.time()+30)
                        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(key,json.dumps(last)))
            finally:
                with self.catalog_lock:
                    self.refreshing.pop(key,None)
        with self.catalog_lock:
            worker=self.refreshing.get(key)
            if worker is None:
                worker=threading.Thread(target=refresh,daemon=True)
                self.refreshing[key]=worker
                worker.start()
        if wait:
            worker.join()
            return self.store.get(key,{})
        return cached
    def _quota_state(self,*,claim=False,force=False,token=None,value=None):
        # A short SQLite lease coordinates independent panel, owner and daemon processes.
        # Never hold the transaction across app-server I/O. A push supersedes an older RPC.
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            def read(key):
                row=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
                return json.loads(row[0]) if row else {}
            def write(key,data):
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(key,json.dumps(data)))
            state=read("quota_refresh")
            cached=read("quota_cache_json")
            now=time.time()
            if claim:
                if not quota_due(cached,state,now,force):
                    return None,{} if state.get("failures") else cached
                if force:
                    state["manual_at"]=now
                state.update(lease_until=now+60,token=time.time_ns())
                write("quota_refresh",state)
                return state["token"],None
            if token is not None and state.get("token")!=token:
                return {} if state.get("failures") else cached
            state.pop("token",None)
            state.pop("lease_until",None)
            if value is None:
                n=state.get("failures",0)+1
                delay=(15,30,60,120)[min(3,n-1)]
                state.update(failures=n,retry_at=now+delay+random.uniform(0,delay*.1))
                write("quota_error","额度读取失败")
            else:
                state.update(failures=0,retry_at=0)
                write("quota_cache_json",value)
                write("quota_error",None)
            write("quota_refresh",state)
            return value or {}

    def quota(self,force=False):
        cached=self.store.get("quota_cache_json",{})
        state=self.store.get("quota_refresh",{})
        if not quota_due(cached,state,time.time(),force):
            return {} if state.get("failures") else cached
        token,cached=self._quota_state(claim=True,force=force)
        if token is None:
            return cached
        try:
            self.start()
            value=quota_windows(self.rpc("account/rateLimits/read",{}))
            if not quota_valid(value) or any(w.get("reset") and w["reset"]<=value["observed"]
                                             for w in (value[k] for k in WINDOWS)):
                raise ValueError("Incomplete or expired quota")
        except Exception:
            return self._quota_state(token=token)
        return self._quota_state(token=token,value=value)
    def run(self,jid,args,tid=None):
        job=self.store.job(jid)
        access={"full":"danger-full-access"}.get(job["access"],job["access"])
        try:
            self.start()
        except PermissionError:
            raise
        except Exception:
            result=subprocess.run([find_codex_exe(),*CONFIG,"login","status"],env=build_env(),creationflags=HIDDEN,capture_output=True,timeout=10)
            if result.returncode or b"chatgpt" not in (result.stdout+result.stderr).lower():
                raise PermissionError("回退通道未确认 ChatGPT 登录")
            return self._fallback(jid,args,tid,job,access)
        existing_tid=bool(tid)
        params={"cwd":job["cwd"],"modelProvider":"openai"}
        if args.get("model"):
            params["model"]=args["model"]
        if existing_tid:
            params["threadId"]=tid
        else:
            params["sandbox"]=access
            params["approvalPolicy"]="never"
        params["config"]={"model_reasoning_effort":args["effort"]}
        try:
            res=self.rpc("thread/resume" if existing_tid else "thread/start",params)
            tid=res["thread"]["id"]
        except RuntimeError as exc:
            detail=str(exc)
            if "already has an active writer" in detail.lower():
                raise RuntimeError(
                    f"原线程 {tid or ''} 正被 Codex Desktop 或其他客户端占用写锁（already has an active writer）；"
                    "请先在 Codex Desktop 切离或关闭该线程后再原线程重试，切勿擅自传 new_session=true 另开新线程。"
                ) from exc
            raise RuntimeError(f"线程启动/续接被拒绝：{detail}") from exc
        except Exception as exc:
            raise UnknownDelivery(f"线程回执待核对（{type(exc).__name__}: {exc}）") from exc
        if res.get("modelProvider","openai")!="openai":
            raise PermissionError("非官方 provider")
        prior_sandbox=sandbox_mode_from_policy(res.get("sandbox")) if existing_tid else None
        prior_approval=res.get("approvalPolicy") if existing_tid else None

        chan=queue.Queue()
        with self.lock:
            if tid in self.channels:
                raise RuntimeError("原线程正在执行")
            self.channels[tid]=chan
        stream=TextStream(lambda k,b,i:self.store.event(jid,k,b,i))
        watchdog=None
        try:
            self.store.started(jid,tid,{k:res.get(k) for k in ("model","reasoningEffort")})
            if self.store.job(jid)["status"]=="stopping":
                raise InterruptedError("已取消")
            start={"threadId":tid,"input":[{"type":"text","text":args["prompt"]}],
                   "cwd":job["cwd"],"approvalPolicy":"never","sandboxPolicy":sandbox_policy(access,job["cwd"]),
                   "effort":args.get("effort") or "medium"}
            if args.get("model"):
                start["model"]=args["model"]
            try:
                turn=self.rpc("turn/start",start)["turn"]["id"]
            except Exception as exc:
                raise UnknownDelivery("turn/start 回执不明") from exc
            self.store.execute("UPDATE jobs SET turn_id=? WHERE id=?",(turn,jid))
            watchdog=Watchdog(self.store,jid,args)
            baseline=(res["thread"].get("tokenUsage") or {}).get("total") if existing_tid else {}
            usage=TurnUsage(baseline)
            interrupt_deadline=None
            next_cancel_check=0
            changes=[]
            while True:
                now=time.monotonic()
                cancelled=False
                if now>=next_cancel_check:
                    cancelled=self.store.job(jid)["status"]=="stopping"
                    next_cancel_check=now+.25
                if interrupt_deadline is None and watchdog.check(cancelled):
                    interrupt_deadline=time.monotonic()+15
                    try:
                        self.rpc("turn/interrupt",dict(threadId=tid,turnId=turn))
                    except (RuntimeError,TimeoutError,ConnectionError):
                        # A terminal notification may already be queued.
                        pass
                if interrupt_deadline is not None and time.monotonic()>interrupt_deadline:
                    raise UnknownDelivery("中止回执待核对")
                try:
                    method,p=chan.get(timeout=.25)
                except queue.Empty:
                    stream.flush()
                    continue
                if method=="disconnect":
                    raise UnknownDelivery("运行中连接中断")
                event_turn=p.get("turnId") or (p.get("turn") or {}).get("id")
                if event_turn and event_turn!=turn:
                    continue
                if method.startswith(("item/","turn/","thread/tokenUsage/","thread/status/","tool/","reasoning/","command/")):
                    watchdog.activity()
                item=p.get("item",{})
                if method=="item/agentMessage/delta":
                    stream.delta(p["itemId"],p["delta"])
                elif method=="item/started":
                    self.store.event(jid,"status",{"agentMessage":"撰写中","reasoning":"思考中","fileChange":"修改中"}.get(item.get("type"),"查阅中"))
                elif method=="item/completed" and item.get("type")=="agentMessage":
                    stream.complete(item["id"],item.get("text") or stream.text.get(item["id"],""),item.get("phase")=="final_answer")
                elif method=="item/completed" and item.get("type")=="fileChange":
                    changes.extend(c.get("path","") for c in item.get("changes",[]))
                elif method=="thread/tokenUsage/updated":
                    usage.update(p.get("tokenUsage") or {})
                    self.store.execute("UPDATE jobs SET usage=?,usage_source=? WHERE id=?",
                                       (json.dumps(usage.value),usage.source,jid))
                elif method=="turn/completed" and p["turn"]["id"]==turn:
                    ended=p["turn"]
                    if ended["status"]=="interrupted":
                        raise InterruptedError(watchdog.reason or "已中止")
                    if ended["status"]!="completed":
                        if re.search(r"usage.?limit",json.dumps(ended.get("error") or ""),re.I) and job["access"] in PROMPTS:
                            q=self.quota(True)
                            win=q.get("5h",{})
                            if self.store.get("auto_detect_5h") and win.get("used",0)>=100 and win.get("reset"):
                                import os
                                self.store.reserve(tid,turn,job["cwd"],job["access"],win["reset"],os.getpid())
                        raise RuntimeError(str(ended.get("error") or ended["status"]))
                    return dict(reply=stream.answer(),session_id=tid,model=args["model"],effort=args["effort"],usage=usage.value,files=changes)
        finally:
            try:
                self.rpc("thread/unsubscribe",{"threadId":tid})
            except Exception:
                pass
            if existing_tid and prior_sandbox and SANDBOX_RANK.get(prior_sandbox,-1)>SANDBOX_RANK.get(access,-1):
                try:
                    restore={"threadId":tid,"cwd":job["cwd"],"sandbox":prior_sandbox,"excludeTurns":True}
                    if prior_approval is not None:
                        restore["approvalPolicy"]=prior_approval
                    self.rpc("thread/resume",restore)
                    self.rpc("thread/unsubscribe",{"threadId":tid})
                except Exception:
                    pass
            with self.lock:
                self.channels.pop(tid,None)
            stream.flush()
            if watchdog:
                watchdog.persist()
    def _fallback(self,jid,args,tid,job,access):
        cmd=cli_command(job["cwd"],access,"-",tid,model=args.get("model"),effort=args.get("effort"))
        with subprocess.Popen(cmd,env=build_env(),cwd=job["cwd"],creationflags=HIDDEN,stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
            stream=TextStream(lambda k,b,i:self.store.event(jid,k,b,i))
            watchdog=Watchdog(self.store,jid,args)
            try:
                threading.Thread(target=watchdog.monitor,args=(proc,),daemon=True).start()
                proc.stdin.write(args["prompt"].encode())
                proc.stdin.close()
                usage={}
                completed=False
                for msg in cli_events(proc.stdout):
                    if not msg.get("type"):
                        continue
                    watchdog.activity()
                    if msg["type"]=="turn.completed":
                        completed=not msg.get("error")
                    elif msg["type"]=="turn.failed":
                        raise UnknownDelivery("exec 回退失败，需核对原线程")
                    elif msg["type"]=="turn.started":
                        completed=False
                    if msg.get("type")=="thread.started":
                        tid=msg["thread_id"]
                        self.store.started(jid,tid,{})
                    item=msg.get("item",{})
                    if msg.get("type")=="item.agent_message.delta":
                        stream.delta(msg.get("item_id","reply"),msg.get("delta",""))
                    if msg.get("type")=="item.completed" and item.get("type")=="agent_message":
                        stream.complete(item.get("id","reply"),item["text"])
                    if msg.get("usage"):
                        usage=msg["usage"]
                        self.store.execute("UPDATE jobs SET usage=?,usage_source='cli' WHERE id=?",(json.dumps(usage),jid))
                code=proc.wait()
                watchdog.check_exit()
                if code or not completed or not tid or not stream.answer().strip():
                    raise UnknownDelivery("exec 回退已投递，终态需核对")
                return dict(reply=stream.answer(),session_id=tid,model=args["model"],effort=args["effort"],usage=usage)
            except InterruptedError:
                raise
            except (OSError,ValueError,KeyError,AttributeError,TypeError) as exc:
                raise UnknownDelivery("exec 回退流异常，需核对原线程") from exc
            finally:
                if proc.poll() is None:
                    proc.kill()
                stream.flush()
                watchdog.persist()
