"""Antigravity NDJSON adapter. Only public agent_response text is persisted."""
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time
import uuid

from bridge_env import PLUGIN_DIR,DEFAULT_AGY_MODEL,HIDDEN,build_env,find_agy_exe
from codex_client import TextStream, Watchdog, time_limits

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
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
            watchdog=Watchdog(store,jid,args)
            threading.Thread(target=watchdog.monitor,args=(proc,),daemon=True).start()
            try:
                for line in proc.stdout:
                    m=json.loads(line)
                    watchdog.activity()
                    event=m.get("event")
                    if event=="init":
                        target=m.get("conversation_id")
                        store.execute("UPDATE jobs SET thread_id=? WHERE id=?",(target,jid))
                        if readonly and m.get("init",{}).get("agent")!="bridge-reader":
                            raise PermissionError("只读 Agent 未生效，已拒绝继续执行")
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
                        if result.get("status","SUCCESS")!="SUCCESS":
                            raise RuntimeError(str(result.get("error") or result["status"]))
                        target=result.get("conversation_id",target)
                code=proc.wait()
                watchdog.check_exit()
                if code or not final and not stream.text:
                    raise RuntimeError("Antigravity 未返回有效正文")
                return dict(reply=stream.answer(),session_id=target,usage=usage,project_id=project,model=model,files=sorted(files))
            finally:
                if proc.poll() is None:
                    proc.kill()
                stream.flush()
                watchdog.persist()
