"""Antigravity NDJSON adapter. Only public agent_response text is persisted."""
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time
import uuid

from bridge_env import PLUGIN_DIR,DEFAULT_AGY_MODEL,HIDDEN,build_env,find_agy_exe
from codex_client import TextStream, Watchdog, UnknownDelivery, cli_events, time_limits

def stderr_summary(pipe,summary):
    # Drain concurrently. Only fixed diagnostic labels may leave the pipe.
    labels=("timeout","permission denied","unauthorized","forbidden","not found",
            "connection refused","rate limit","quota","proxy","sandbox","invalid","error")
    while chunk:=pipe.read(4096):
        text=chunk.decode("utf-8","replace").lower()
        for label in labels:
            if label in text and label not in summary and len(summary)<5:
                summary.append(label)
        if not summary:
            summary.append("stderr 已脱敏")


def run(store,jid,args,saved):
    job=store.job(jid)
    target=args.get("conversation_id") or saved.get("session_id")
    base=hashlib.sha1((job["cwd"].lower()+"::"+job["topic"]).encode()).hexdigest()[:10]
    project=saved.get("project_id") or "bridge-"+base
    if args.get("new_session"):
        project+="-"+uuid.uuid4().hex[:8]
    model=args.get("model") or DEFAULT_AGY_MODEL
    _,timeout=time_limits(args)
    cmd=[find_agy_exe(),"--project",project,"--model",model,"--output-format","stream-json","--print-timeout",f"{timeout+15}s"]
    readonly=job["access"]=="read-only"
    if readonly:
        cmd+=["--agent","bridge-reader","--sandbox"]
    else:
        cmd+=["--mode","auto","--dangerously-skip-permissions"]
    for path in [job["cwd"],*args.get("add_dirs",[])]:
        if Path(path).is_dir():
            cmd+=["--add-dir",str(Path(path).resolve())]
    if target:
        cmd+=["-r",target]
    cmd+=["-p",args["prompt"]]
    stream=TextStream(lambda k,b,i:store.event(jid,k,b,i))
    usage={}
    final=""
    files=set()
    with store.lease("agy",timeout):
        if store.job(jid)["status"]=="stopping":
            raise InterruptedError("已取消")
        env=build_env(for_agy=True)
        if readonly:
            plugin=PLUGIN_DIR
            if not (plugin/"agents/bridge-reader.md").is_file():
                raise PermissionError("缺少只读 Agent 定义文件 agents/bridge-reader.md")
        with subprocess.Popen(cmd,cwd=job["cwd"],env=env,creationflags=HIDDEN,
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            summary=[]
            reader=threading.Thread(target=stderr_summary,args=(proc.stderr,summary),daemon=True)
            reader.start()
            initialized=success=False
            watchdog=Watchdog(store,jid,args)
            threading.Thread(target=watchdog.monitor,args=(proc,),daemon=True).start()
            try:
                for m in cli_events(proc.stdout):
                    event=m.get("event")
                    if not event and "step_update" not in m and "response" not in m:
                        continue
                    watchdog.activity()
                    if event=="init":
                        actual=m.get("conversation_id")
                        if readonly and (m.get("init") or {}).get("agent")!="bridge-reader":
                            raise UnknownDelivery("只读 bridge-reader 初始化不匹配，已停止，请核对原请求")
                        if target and actual and actual!=target:
                            raise UnknownDelivery("返回的会话与指定会话不匹配，请核对")
                        initialized=True
                        target=actual or target
                        store.execute("UPDATE jobs SET thread_id=? WHERE id=?",(target,jid))
                    step=m.get("step_update",{})
                    key=str(step.get("step_index",0))
                    if step.get("step_type")=="agent_response" and step.get("text_delta"):
                        stream.delta(key,step["text_delta"])
                    elif step.get("step_type")=="tool" and step.get("state")=="ACTIVE":
                        store.event(jid,"status","查阅中" if readonly else "处理中")
                        info=step.get("tool_info",{})
                        if info.get("name") in ("write_file","edit_file","replace_file_content","multi_replace_file_content"):
                            path=info.get("parameters",{}).get("Path") or info.get("parameters",{}).get("TargetFile")
                            if path:
                                files.add(path)
                    if event=="result" or "response" in m:
                        result=m.get("result",m)
                        usage=result.get("usage",{})
                        store.execute("UPDATE jobs SET usage=?,usage_source='agy' WHERE id=?",(json.dumps(usage),jid))
                        final=result.get("response","")
                        if final:
                            # Save any public final text even when the CLI subsequently fails.
                            stream.complete(next(reversed(stream.text),"reply"),final,True)
                        actual=result.get("conversation_id") or m.get("conversation_id")
                        if actual and target and actual!=target:
                            raise UnknownDelivery("终态会话不匹配，请核对")
                        target=actual or target
                        success=result.get("status")=="SUCCESS" and not result.get("error") and (initialized or not readonly)
                    if readonly and not initialized and step:
                        raise UnknownDelivery("缺少只读 bridge-reader 初始化，请核对原请求")
                code=proc.wait()
                reader.join(timeout=.5)
                watchdog.check_exit()
                if code or not success or not target or not stream.answer().strip():
                    detail=" · "+", ".join(summary) if summary else ""
                    raise UnknownDelivery(f"Antigravity 未确认成功（退出码 {code}），请核对原请求{detail}")
                return dict(reply=stream.answer(),session_id=target,usage=usage,project_id=project,model=model,files=sorted(files))
            except InterruptedError:
                raise
            except (KeyError,TypeError,AttributeError,ValueError,OSError) as exc:
                raise UnknownDelivery("Antigravity 流异常，请核对原请求") from exc
            finally:
                if proc.poll() is None:
                    proc.kill()
                stream.flush()
                watchdog.persist()
