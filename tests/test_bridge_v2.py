import concurrent.futures
import contextlib
import io
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import shutil
import uuid
import tempfile
import time
import unittest
from unittest.mock import Mock,patch

import agy_client
import bridge_mcp as mcp
from bridge_env import build_env,resolve_topic,HIDDEN
from codex_client import TextStream,quota_windows,cli_command,Watchdog,TurnUsage,time_limits
from store import Store,PROMPTS,ROOT
import wakeup_daemon as wake

def add_events(root,jid,count):
    s=Store(root)
    for i in range(count):
        s.event(jid,"delta",str(i),"m")

class TestBridge(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.gettempdir())/("bridge-test-"+uuid.uuid4().hex)
        self.root.mkdir()
        self.addCleanup(shutil.rmtree,self.root)
        self.enterContext(patch.object(wake,"BASE",self.root))
        self.enterContext(patch.dict(os.environ,{"CODEX_HOME":str(self.root),"AGY_CODEX_BRIDGE_DEPTH":"0"}))
        self.s=Store(self.root)
        self.bridge=mcp.Bridge(store=self.s)
        self.enterContext(patch("codex_client.find_codex_exe",return_value=sys.executable))
        self.addCleanup(self.bridge.control.shutdown)
        self.addCleanup(self.bridge.work.shutdown)
    def uid(self,cid):
        return self.s.rows("SELECT session_uid FROM conversations WHERE id=?",(cid,))[0]["session_uid"]
    def submit(self,args=None):
        return self.s.submit("agy_to_codex",args or {"prompt":"test"},str(self.root),"test","read-only")[0]
    def test_delete_receipt_dedup_and_scoped_wake(self):
        args=dict(request_id="example-key",prompt="not retained")
        submit=lambda: self.s.submit("agy_to_codex",args,str(self.root),"old","read-only","receipt")
        jid=submit()[0]
        uid=self.uid(1)
        for status in ("queued","running","stopping","needs_check","completed"):
            self.s.execute("UPDATE jobs SET status=?,thread_id='t',turn_id='a'",(status,))
            with self.assertRaises(ValueError):
                self.s.delete_topic(1,uid)
        for turn in ("a","b"):
            self.s.reserve("t",turn,str(self.root),"read-only",1)
        sent=[]
        pending={1:("missing",None,0,"unknown"),2:(jid,None,0,"receipt")}
        mcp.poll_pending(self.s,pending,lambda rid,frame,res: sent.append(res["isError"]))
        self.assertEqual((pending,sent),({},[True,False]))
        self.s.delete_topic(1,uid)
        self.s.reserve("t","a",str(self.root),"read-only",1)
        self.assertEqual(self.s.rows("SELECT interrupted_turn_id FROM wakeups WHERE status='waiting'"),
                         [{"interrupted_turn_id":"b"}])
        self.assertFalse(self.s.rows("SELECT * FROM jobs"))
        self.assertFalse(self.s.rows("SELECT * FROM events"))
        with self.assertRaisesRegex(ValueError,"request_id"):
            submit()
        self.s.execute("UPDATE request_tombstones SET expires=0")
        self.assertTrue(submit()[1])
        self.assertGreater(self.s.rows("SELECT id FROM conversations")[0]["id"],1)

    def test_uid_and_numeric_topic(self):
        for name in ("alpha","1"):
            self.s.submit("agy_to_codex",dict(prompt="demo"),str(self.root),name,"read-only")
        b=self.bridge
        with patch.object(b,"refresh"),patch.object(b.client,"models",return_value={}),patch.object(wake,"recent",return_value=[]):
            self.assertEqual(b.panel(dict(topic="1"))["conversation"],2)
            self.assertEqual(b.panel(dict(conversation_id=1))["conversation"],1)
            self.assertEqual(b.dispatch("open_bridge_panel",dict(topic="1"))["conversation_id"],2)
        for action in ("rename_conversation","set_topic_config","delete_conversation"):
            for uid in (None,self.uid(1)):
                with self.assertRaises(ValueError):
                    b.action(dict(action=action,payload=dict(conversation_id=2,session_uid=uid)))

    def test_cli_integrity_and_diagnostics(self):
        args=dict(prompt="sample",model="A",effort="low")
        def fake(*events):
            proc=Mock()
            proc.__enter__=Mock(return_value=proc)
            proc.__exit__=Mock(return_value=False)
            proc.poll.return_value=proc.wait.return_value=0
            proc.stdout=io.BytesIO(b"warning\n"+b"\n".join(json.dumps(e).encode() for e in events))
            proc.stderr=io.BytesIO(b"timeout sensitive-private-message")
            return patch("subprocess.Popen",return_value=proc)
        init=dict(event="init",conversation_id="demo",init=dict(agent="bridge-reader"))
        delta=dict(step_update=dict(step_type="agent_response",text_delta="partial"))
        end=dict(event="result",result=dict(status="SUCCESS",conversation_id="demo"))
        self.bridge.mode="antigravity"
        with patch.object(agy_client,"find_agy_exe",return_value="mock"),patch.object(Path,"is_file",return_value=True):
            for events,status in [([init,delta],"needs_check"),([delta,end],"needs_check"),
                                  ([dict(init,init={}),end],"needs_check"),([init,delta,end],"completed")]:
                jid=self.s.submit("codex_to_agy",args,str(self.root),"agy","read-only")[0]
                with fake(*events):
                    self.bridge.run(jid,args)
                job=self.s.job(jid)
                self.assertEqual(job["status"],status,job["result"])
                if len(events)==2 and events[0]==init:
                    self.assertEqual(job["partial_reply"],"partial")
                    self.assertIn("timeout",job["result"])
                    self.assertNotIn("sensitive-private",job["result"])
        jid=self.submit()
        with fake(dict(type="thread.started",thread_id="demo"),dict(type="item.agent_message.delta",delta="part")), \
             patch("codex_client.find_codex_exe",return_value="mock"),self.assertRaises(mcp.UnknownDelivery):
            self.bridge.client._fallback(jid,args,None,self.s.job(jid),"read-only")
        self.assertEqual(self.s.partial(jid),"part")
        jid=self.submit()
        with fake(dict(type="thread.started",thread_id="demo"),dict(type="item.agent_message.delta",delta="ok"),
                  dict(type="turn.completed")),patch("codex_client.find_codex_exe",return_value="mock"):
            self.assertEqual(self.bridge.client._fallback(jid,args,None,self.s.job(jid),"read-only")["reply"],"ok")

    def test_environment_overrides(self):
        import bridge_env
        with patch.dict(os.environ,{"http_proxy":"a","HTTPS_PROXY":"b","ALL_PROXY":"c","no_proxy":"d",
                                    "UNRELATED_TOKEN":"private","USERPROFILE":str(self.root)},clear=True):
            env=build_env()
            self.assertEqual([env[k] for k in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY")],list("abcd"))
            self.assertNotIn("UNRELATED_TOKEN",env)
            flags=bridge_env.codex_config()
            self.assertEqual(flags,["-c",'windows.sandbox="unelevated"',"-c","mcp_servers.antigravity_bridge.enabled=false"])
            os.environ.update(AGY_CODEX_BRIDGE_PROXY="override",AGY_CODEX_BRIDGE_MODEL_PROVIDER="example",
                              AGY_CODEX_BRIDGE_FORCED_LOGIN_METHOD="api")
            self.assertIn('model_provider="example"',bridge_env.codex_config())
            self.assertIn('forced_login_method="api"',bridge_env.codex_config())
            self.assertEqual(build_env(for_agy=True)["HTTP_PROXY"],"override")

    def test_refresh_retains_cache_and_warmup_clock(self):
        client=self.bridge.client
        cache=dict(models=[dict(id="demo")],observed=100)
        for k in ("model_catalog/","model_catalog/other"):
            self.s.set(k,cache)
        with patch.object(client,"start",side_effect=TimeoutError()),self.assertRaisesRegex(RuntimeError,"上次读数"):
            self.bridge.action(dict(action="refresh_models"))
        self.assertEqual(self.s.get("model_catalog/")["models"],cache["models"])
        self.assertEqual(self.s.get("model_catalog/other"),cache)
        from datetime import datetime
        clock=datetime.now().astimezone()
        self.s.set("warmup_enabled",True)
        self.s.set("warmup_time",clock.strftime("%H:%M"))
        with patch("wakeup_daemon.time.time",return_value=clock.timestamp()) as now, \
             patch.object(wake,"resolve_cwd",return_value=str(self.root)),patch.object(wake,"cli_command"), \
             patch("subprocess.run",return_value=Mock(returncode=0)):
            def sample(force):
                now.return_value+=.12
                return {"observed":now(),"5h":{"used":0},"7d":{"used":1}}
            with patch.object(client,"quota",side_effect=sample):
                self.assertEqual(wake.warmup(self.s,client,clock=clock),"completed")

    def test_quota_retry_and_cooldown(self):
        client=self.bridge.client
        sample={"rateLimits":{"primary":{"windowDurationMins":300,"usedPercent":99.8},
                              "secondary":{"windowDurationMins":10080,"usedPercent":20}}}
        with patch.object(client,"start"),patch.object(client,"rpc",return_value=sample) as rpc, \
             patch("codex_client.time.time",return_value=500) as clock,patch("codex_client.random.uniform",return_value=0):
            good=client.quota()
            self.assertEqual(good["5h"]["used"],99.8)
            rpc.side_effect=TimeoutError()
            now=560
            for failure,delay in enumerate((15,30,60,120,120),1):
                clock.return_value=now
                self.assertEqual(client.quota(),{})
                self.assertEqual(self.s.get("quota_cache_json"),good)
                state=self.s.get("quota_refresh")
                self.assertEqual((state["retry_at"],state["failures"]),(now+delay,failure))
                self.assertEqual(client.quota(),{})
                self.assertEqual(rpc.call_count,1+failure)
                now+=delay
            rpc.side_effect=None
            self.assertTrue(client.quota(True))
            self.assertEqual(self.s.get("quota_refresh")["failures"],0)
            client.quota(True)
            self.assertEqual(rpc.call_count,7)
            clock.return_value+=5
            rpc.return_value={}
            self.assertFalse(client.quota(True))
            self.assertEqual(rpc.call_count,8)

    def test_quota_reset_lease_and_late_reply(self):
        client=self.bridge.client
        q={"observed":990,"5h":{"used":90,"reset":1000},"7d":{"used":1}}
        self.s.set("quota_cache_json",q)
        with patch("codex_client.time.time",return_value=1000):
            token,_=client._quota_state(claim=True)
            self.assertIsNotNone(token)
            self.assertIsNone(client._quota_state(claim=True,force=True)[0])
            fresh={"observed":1000,"5h":{"used":0,"reset":5000},"7d":{"used":5}}
            client._quota_state(value=fresh)
            client._quota_state(token=token)
            self.assertEqual(client.quota(),fresh)
            self.assertEqual(self.s.get("quota_refresh")["failures"],0)

    def test_read_only_wake_preview_and_freshness(self):
        q={"observed":300,"5h":{"used":99.9,"reset":500},"7d":{"used":0}}
        self.assertTrue(wake.can_run(q,390))
        self.assertFalse(wake.can_run(q,391))
        self.assertFalse(wake.can_run(dict(q,observed=490),500))
        self.s.reserve("t","u",str(self.root),"read-only",100)
        w=self.s.rows("SELECT * FROM wakeups")[0]
        with patch.object(wake,"has_turn_after",return_value="yes"):
            result=wake.preview(self.s,w,q,{},350,True)
            self.assertTrue(result["read_only"])
            self.assertIn("后续",result["blocked_reason"])
            self.assertGreater(result["next_check_at"],350)
        self.assertEqual(self.s.rows("SELECT * FROM wakeups")[0],w)
        self.assertTrue(wake.preview(self.s,w,q,{"failures":1},350)["blocked_reason"])

    def test_recovery_and_qualified_model(self):
        jid=self.submit(dict(prompt="review",request_id="one"))
        cid=self.s.rows("SELECT conversation FROM jobs WHERE id=?",(jid,))[0]["conversation"]
        client=self.bridge.client
        model="vendor/review-model"
        row=dict(self.catalog()["models"][0],id=model)
        with patch.object(client,"rpc",return_value={"data":[row]}):
            items=client._fetch_model_entries()
        with patch.object(client,"models",return_value=dict(models=items)):
            out=self.bridge.action(dict(action="set_topic_config",payload=dict(session_uid=self.uid(cid),conversation_id=cid,model=model,effort="high")))
            self.assertEqual(out["model"],model)
        self.assertIn(model,cli_command(str(self.root),"read-only","-",model=model))
        self.s.execute("UPDATE jobs SET status='failed',thread_id='t',turn_id='u',partial_reply='kept',abort_reason='idle_timeout'")
        args=dict(action="preview_recovery",payload=dict(job_id=jid,conversation_id=cid))
        with patch.object(wake,"has_turn_after",return_value="no"):
            result=self.bridge.action(args)
            self.assertEqual((result["model"],result["partial"],result["request_id"]),(model,"kept","one"))
            self.assertTrue(result["prompt"])
            self.s.execute("UPDATE jobs SET status='needs_check'")
            self.assertFalse(self.bridge.action(args)["prompt"])
            self.assertEqual(self.submit(dict(prompt="review",request_id="one")),jid)
            self.assertEqual(self.s.job(jid)["status"],"needs_check")

    def test_migrate(self):
        path=self.root/"copy"
        path.mkdir()
        rows={str(i):dict(direction=d,cwd=str(self.root),topic="shared",session_id=str(i),project_id="p",last_usage={"total":42}) for i,d in enumerate(("antigravity","codex"))}
        source=path/"state.json"
        source.write_text(json.dumps({"bindings":rows}))
        store=Store(path)
        self.assertEqual(source.read_bytes(),(path/"runtime/state.v1.backup.json").read_bytes())
        for rec in rows.values():
            self.assertEqual(store.binding(rec["direction"],rec["cwd"],rec["topic"]),rec)
        self.assertEqual(len(Store(path).rows("SELECT * FROM conversations")),1)
    def test_wal_threads_processes(self):
        jid=self.submit()
        with concurrent.futures.ThreadPoolExecutor(6) as threads:
            child="from test_bridge_v2 import add_events; import sys; add_events(sys.argv[1],sys.argv[2],25)"
            env=dict(os.environ,PYTHONPATH=os.pathsep.join(map(str,(ROOT,ROOT/"tests"))))
            futures=[threads.submit(subprocess.run,[sys.executable,"-c",child,str(self.root),jid],env=env,check=True) for _ in range(2)]
            futures.extend(threads.submit(add_events,self.root,jid,25) for _ in range(4))
            for f in futures:
                f.result(30)
        seq=[r["seq"] for r in self.s.rows("SELECT seq FROM events ORDER BY seq")]
        self.assertEqual(len(set(seq)),151)
        self.assertEqual(self.s.rows("PRAGMA journal_mode")[0]["journal_mode"],"wal")
    def test_topic(self):
        self.assertEqual(len({resolve_topic(None)[0] for _ in range(100)}),100)
    def test_idempotency(self):
        args={"prompt":"hello","request_id":"abc"}
        jid=self.submit(args)
        self.assertEqual(self.submit(args),jid)
        with self.assertRaises(ValueError):
            self.submit(dict(args,prompt="other"))
    def test_cancel_queued_running(self):
        jid=self.submit()
        self.assertEqual(self.bridge.cancel(jid)["status"],"cancelled")
        self.s.execute("UPDATE jobs SET status='running' WHERE id=?",(jid,))
        self.assertEqual(self.bridge.cancel(jid)["status"],"stopping")
    def test_stream(self):
        events=[]
        s=TextStream(lambda *args:events.append(args))
        s.delta("m","ab")
        s.delta("m","c")
        s.complete("m","abcd",True)
        self.assertEqual(s.answer(),"abcd")
        self.assertEqual(events[-1],("message","abcd","m"))
    def test_limits(self):
        rl={"secondary":{"windowDurationMins":300,"usedPercent":22,"resetsAt":80},"primary":{"windowDurationMins":10080,"usedPercent":11,"resetsAt":120}}
        for raw in ({"rateLimits":rl},{"rateLimitsByLimitId":{"codex":rl,"other":{}}}):
            self.assertEqual(quota_windows(raw)["5h"],{"used":22,"reset":80})
            self.assertEqual(quota_windows(raw)["7d"]["used"],11)
        self.assertNotIn("5h",quota_windows({"rateLimits":{"primary":{"windowDurationMins":15,"usedPercent":99}}}))
    def test_env(self):
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test","CODEX_API_KEY":"test","ANTIGRAVITY_X":"x","AGY_BROWSER_FOO":"x","AGY_REQUIRE_BAR":"x"}):
            env=build_env(for_agy=True)
        for k in ("OPENAI_API_KEY","CODEX_API_KEY","ANTIGRAVITY_X","AGY_BROWSER_FOO","AGY_REQUIRE_BAR"):
            self.assertNotIn(k,env)
        self.assertEqual(env["TMP"],env["TEMP"])
    def test_mcp(self):
        b=self.bridge
        with patch.object(b,"refresh"),patch.object(b.client,"models",return_value=self.catalog()):
            r=b.rpc({"method":"resources/read","params":{"uri":mcp.URI}})
            self.assertIn("app",r["contents"][0]["mimeType"])
            self.assertIn("实时对话",r["contents"][0]["text"])
            result=b.rpc({"method":"tools/call","params":{"name":"panel_poll","arguments":{}}})
            self.assertFalse(result["isError"])
            self.assertFalse(result["structuredContent"]["settings"]["warmup_enabled"])
            wake_open=b.rpc({"method":"tools/call","params":{"name":"open_bridge_panel","arguments":{"view":"wake"}}})
            self.assertEqual(wake_open["structuredContent"]["view"],"wake")
            agy_b=mcp.Bridge(mode="antigravity",store=self.s)
            self.addCleanup(agy_b.control.shutdown)
            self.addCleanup(agy_b.work.shutdown)
            agy_names={t["name"] for t in agy_b.rpc({"method":"tools/list"})["tools"]}
            self.assertTrue({"ask_antigravity","get_antigravity_task_status","cancel_antigravity_task"}.issubset(agy_names))
            b.action({"action":"settings","payload":{"warmup_time":"09:30"}})
            self.assertEqual(self.s.get("warmup_time"),"09:30")
            with self.assertRaises(ValueError):
                b.action({"action":"settings","payload":{"warmup_time":"32:00"}})
            jid=self.submit({"prompt":"del-test"})
            cid=self.s.rows("SELECT conversation FROM jobs WHERE id=?",(jid,))[0]["conversation"]
            renamed=b.action({"action":"rename_conversation","payload":{"conversation_id":cid,"session_uid":self.uid(cid),"display_name":"数据审阅"}})
            self.assertEqual(renamed["display_name"],"数据审阅")
            polled=b.rpc({"method":"tools/call","params":{"name":"panel_poll","arguments":{}}})["structuredContent"]
            self.assertEqual(polled["topics"][0]["display_name"],"数据审阅")
            self.assertEqual(polled["active_conversation"],cid)
            cleared=b.action({"action":"rename_conversation","payload":{"conversation_id":cid,"session_uid":self.uid(cid),"display_name":"   "}})
            self.assertEqual(cleared["display_name"],"")
            win_uuid=str(uuid.uuid4())
            self.s.execute("UPDATE conversations SET agy_conversation_id=? WHERE id=?",(win_uuid,cid))
            targeted=b.rpc({"method":"tools/call","params":{"name":"open_bridge_panel","arguments":{"agy_conversation_id":win_uuid}}})["structuredContent"]
            self.assertEqual(targeted["conversation_id"],cid)
            polled_win=b.rpc({"method":"tools/call","params":{"name":"panel_poll","arguments":{"agy_conversation_id":win_uuid}}})["structuredContent"]
            self.assertEqual(polled_win["conversation"],cid)
            with self.assertRaises(ValueError):
                b.action({"action":"delete_conversation","payload":{"conversation_id":cid,"session_uid":self.uid(cid)}})
            self.s.execute("UPDATE jobs SET status='completed' WHERE id=?",(jid,))
            b.action({"action":"delete_conversation","payload":{"conversation_id":cid,"session_uid":self.uid(cid)}})
            self.assertEqual(self.s.rows("SELECT * FROM conversations WHERE id=?",(cid,)),[])
            self.assertEqual(self.s.rows("SELECT * FROM events WHERE conversation=?",(cid,)),[])
    def test_history_tristate(self):
        with patch.object(wake,"BASE",self.root):
            self.assertEqual(wake.has_turn_after("t","u"),"unknown")
            with contextlib.closing(sqlite3.connect(self.root/"thread_history_1.sqlite")) as db:
                db.execute("CREATE TABLE thread_turns(thread_id,turn_id,rollout_ordinal)")
                db.execute("INSERT INTO thread_turns VALUES ('t','u',2)")
                db.commit()
                self.assertEqual(wake.has_turn_after("t","u"),"no")
                db.execute("INSERT INTO thread_turns VALUES ('t','v',3)")
                db.commit()
                self.assertEqual(wake.has_turn_after("t","u"),"yes")
    def test_wake_both_authorizations(self):
        for access in PROMPTS:
            with self.subTest(access=access):
                self.s.reserve(access,"anchor",str(self.root),access,100)
                w=self.s.rows("SELECT * FROM wakeups WHERE thread_id=?",(access,))[0]
                q={"observed":200,"5h":{"used":2},"7d":{"used":3}}
                cb=Mock(return_value="queued")
                with patch.object(wake,"has_turn_after",return_value="no"),patch.object(wake,"native",return_value={"cwd":str(self.root)}),patch.object(wake,"exact_authority",return_value=access),patch.object(wake,"read_rows",return_value=[]):
                    wake.deliver(self.s,w,q,180,owner_call=cb)
                    wake.deliver(self.s,w,dict(q,**{"7d":{"used":100}}),200,owner_call=cb)
                    cb.assert_not_called()
                    wake.deliver(self.s,w,q,200,owner_call=cb)
                    wake.deliver(self.s,w,q,201,owner_call=cb)
                    cb.assert_called_once()
                    self.assertEqual(cb.call_args.args[0]["prompt"],PROMPTS[access])
                    cmd=cli_command(w["cwd"],w["access"],"-",w["thread_id"])
                    self.assertIn('sandbox_mode="'+access+'"',cmd)
                    self.assertIn(w["thread_id"],cmd)
    def test_unknown_and_warning(self):
        self.s.reserve("t","u",str(self.root),"read-only",100)
        w=self.s.rows("SELECT * FROM wakeups")[0]
        q={"observed":200,"5h":{"used":2},"7d":{"used":3}}
        for result in ("unknown","yes"):
            with patch.object(wake,"has_turn_after",return_value=result):
                self.assertFalse(wake.check_wake(self.s,w,q,200))
        self.assertEqual(wake.queue_state(0,b"warning: failed to resume"),"queued")
        self.assertEqual(wake.queue_state(1,b"timeout"),"needs_check")
    def test_daily_and_ac(self):
        from datetime import datetime
        clock=datetime(2026,12,1,9,0).astimezone()
        now=clock.timestamp()
        c=Mock()
        self.assertEqual(wake.warmup(self.s,c,clock=clock),"disabled_or_not_due")
        c.quota.assert_not_called()
        self.s.set("warmup_enabled",True)
        c.quota.return_value={"observed":now,"5h":{"used":40,"reset":now+10000},"7d":{"used":5}}
        self.assertEqual(wake.warmup(self.s,c,clock=clock),"skipped")
        self.assertEqual(wake.warmup(self.s,c,clock=clock),"already_checked")
        # Manual warmup re-checks live quota even after auto check skipped earlier today.
        self.assertEqual(wake.warmup(self.s,c,manual=True,clock=clock),"skipped")
        # Idle account returns used=0 with rolling resetsAt ~= now + 18000s -> allowed!
        self.assertTrue(wake.warmup_allowed({"observed":now,"5h":{"used":0,"reset":now+18000},"7d":{"used":0}},now))
        # Pinned active window with used=0 but reset < now+17880 -> skipped!
        self.assertFalse(wake.warmup_allowed({"observed":now,"5h":{"used":0,"reset":now+14000},"7d":{"used":0}},now))
        self.assertFalse(wake.warmup_allowed({},now))
        self.assertEqual(wake.sleep_flags(True,True,True),0x80000001)
        for config in [(False,True,True),(True,False,True),(True,True,False)]:
            self.assertEqual(wake.sleep_flags(*config),0x80000000)
    def catalog(self):
        return dict(models=[dict(id="A",isDefault=True,defaultReasoningEffort="low",supportedReasoningEfforts=["low","high","ultra"]),
                            dict(id="B",defaultReasoningEffort="low",supportedReasoningEfforts=["low","max"])])
    def test_window_and_new_session(self):
        args=dict(prompt="x",agy_conversation_id=str(uuid.uuid4()))
        def submit(topic,new=False):
            jid,_=self.s.submit("agy_to_codex",dict(args,new_session=new),str(self.root),topic,"read-only")
            return self.s.job(jid)["topic"]
        self.assertEqual(submit("first"),submit("drift"))
        fresh=submit("first",True)
        self.assertNotEqual(fresh,"first")
        self.assertEqual(submit("drift again"),fresh)
        rows=self.s.rows("SELECT * FROM conversations ORDER BY id")
        self.assertIsNone(rows[0]["agy_conversation_id"])
        self.assertEqual(rows[1]["agy_conversation_id"],args["agy_conversation_id"])

    def test_catalog_pagination_and_backoff(self):
        client=self.bridge.client
        first=dict(self.catalog()["models"][0])
        first["supportedReasoningEfforts"]=[{"reasoningEffort":"low"}]
        responses=[{"data":[first,{"hidden":True}],"nextCursor":"2"},{"data":[self.catalog()["models"][1]]},{"config":{"model":"A","model_reasoning_effort":"low"}}]
        with patch.object(client,"start"),patch.object(client,"rpc",side_effect=responses) as rpc:
            value=client.models(cwd="one",wait=True)
            self.assertEqual([x["id"] for x in value["models"]],["A","B"])
            self.assertEqual(rpc.call_args_list[1].args[1],{"cursor":"2"})
            self.assertEqual(value,client.models(cwd="one"))
        # Changing models_cache.json / codex.exe signature invalidates cache immediately
        updated_resp=[{"data":[dict(id="C",displayName="GPT-Next",isDefault=True,defaultReasoningEffort="low",supportedReasoningEfforts=["low"])]},{"config":{"model":"C","model_reasoning_effort":"low"}}]
        with patch.object(client,"start"),patch.object(client,"_models_source_sig",return_value="new-exe|999"),patch.object(client,"rpc",side_effect=updated_resp):
            refreshed=client.models(cwd="one",wait=True)
            self.assertEqual([x["id"] for x in refreshed["models"]],["C"])
            value=refreshed
        with patch.object(client,"start",side_effect=ConnectionError("offline")) as start:
            expired=client.models(force=True,cwd="one",wait=True)
            self.assertEqual(expired["models"],value["models"])
            self.assertGreater(expired["retry_at"],time.time())
            with patch.object(client,"_models_source_sig",return_value=expired.get("source_sig","")):
                client.models(cwd="one")
            start.assert_called_once()

    def test_turn_policy_binding_override_and_wakeup(self):
        client=self.bridge.client
        calls=[]
        state={"fail":None}
        def rpc(method,params):
            if state["fail"]==method:
                raise state.get("exc",TimeoutError())
            calls.append((method,params))
            if method.startswith("thread/") and method!="thread/unsubscribe":
                return {"thread":{"id":"tid"},"model":params["model"]}
            if method=="turn/start":
                client.channels["tid"].put(("turn/completed",{"turn":{"id":"turn","status":"completed"}}))
                if state.get("pin"):
                    self.bridge.action(dict(action="set_topic_config",payload=dict(session_uid=self.uid(1),conversation_id=1,model="A",effort="high")))
                return {"turn":{"id":"turn"}}
            return {}
        def run(access,**args):
            args=dict(args,prompt="x")
            jid,_=self.s.submit("agy_to_codex",args,str(self.root),"topic",access)
            self.bridge.run(jid,args)
            return self.s.job(jid)
        with patch.object(client,"start"),patch.object(client,"models",return_value=self.catalog()),patch.object(client,"rpc",side_effect=rpc):
            state["fail"]="thread/start"
            self.assertEqual(run("read-only")["status"],"needs_check")
            self.assertFalse(self.s.binding("codex",str(self.root),"topic"))
            state["fail"]="turn/start"
            self.assertEqual(run("read-only")["status"],"needs_check")
            self.assertEqual(self.s.binding("codex",str(self.root),"topic")["session_id"],"tid")
            self.assertEqual(calls[-1][0],"thread/unsubscribe")
            state.update(fail="thread/resume",exc=RuntimeError("thread tid already has an active writer"))
            locked=run("read-only")
            self.assertEqual(locked["status"],"failed")
            self.assertIn("Codex Desktop",locked["result"])
            self.assertIn("new_session=true",locked["result"])
            state.pop("exc",None)
            state.update(fail=None,pin=True)
            self.assertEqual(run("workspace-write")["status"],"completed")
            state["pin"]=False
            self.assertEqual(run("full",override_scope="turn",model="B",effort="max")["status"],"completed")
            self.assertEqual(run("read-only",effort="low")["status"],"completed")
            turns=[p for m,p in calls if m=="turn/start"]
            self.assertEqual([(p["model"],p["effort"],p["sandboxPolicy"]["type"]) for p in turns],
                             [("A","low","workspaceWrite"),("B","max","dangerFullAccess"),("A","high","readOnly")])
            for p in turns:
                self.assertEqual((p["approvalPolicy"],p["cwd"],p["threadId"]),("never",str(self.root),"tid"))
            self.assertEqual(sum(m=="thread/unsubscribe" for m,p in calls),4)
            self.assertEqual(self.s.wake_config("tid","turn"),dict(model="A",effort="high"))
            self.assertEqual(run("read-only",override_scope="turn",model="B",effort="ultra")["status"],"failed")
            self.bridge.action(dict(action="set_topic_config",payload=dict(session_uid=self.uid(1),conversation_id=1)))
            self.assertIsNone(self.s.rows("SELECT codex_prefs FROM conversations")[0]["codex_prefs"])

            qualified="vendor/review-model"
            catalog=self.catalog()
            catalog["models"].append(dict(catalog["models"][0],id=qualified))
            with patch.object(client,"models",return_value=catalog):
                self.bridge.action(dict(action="set_topic_config",payload=dict(session_uid=self.uid(1),conversation_id=1,model=qualified,effort="high")))
                self.assertEqual(run("read-only")["status"],"completed")
                for method in ("thread/resume","turn/start"):
                    self.assertEqual([p["model"] for m,p in calls if m==method][-1],qualified)

    def test_preserve_higher_sandbox_on_resume(self):
        client=self.bridge.client
        calls=[]
        persisted={"sandbox":{"type":"dangerFullAccess"},"approvalPolicy":"never"}
        def rpc(method,params):
            calls.append((method,params))
            if method=="thread/resume":
                if "sandbox" in params:
                    persisted["sandbox"]={"danger-full-access":{"type":"dangerFullAccess"},
                                          "workspace-write":{"type":"workspaceWrite"},
                                          "read-only":{"type":"readOnly"}}[params["sandbox"]]
                if "approvalPolicy" in params:
                    persisted["approvalPolicy"]=params["approvalPolicy"]
                return {"thread":{"id":params["threadId"]},"model":params.get("model","A"),
                        "sandbox":persisted["sandbox"],"approvalPolicy":persisted["approvalPolicy"]}
            if method=="turn/start":
                persisted["sandbox"]=params["sandboxPolicy"]
                persisted["approvalPolicy"]=params["approvalPolicy"]
                client.channels[params["threadId"]].put(("turn/completed",{"turn":{"id":"t1","status":"completed"}}))
                return {"turn":{"id":"t1"}}
            return {}
        with patch.object(client,"start"),patch.object(client,"models",return_value=self.catalog()),patch.object(client,"rpc",side_effect=rpc):
            args={"prompt":"audit","thread_id":"tid-hb"}
            jid,_=self.s.submit("agy_to_codex",args,str(self.root),"kb","read-only")
            self.bridge.run(jid,args)
            self.assertEqual(self.s.job(jid)["status"],"completed")
        self.assertEqual(persisted["sandbox"]["type"],"dangerFullAccess")
        self.assertEqual(persisted["approvalPolicy"],"never")
        self.assertEqual([m for m,_ in calls],
                         ["thread/resume","turn/start","thread/unsubscribe","thread/resume","thread/unsubscribe"])
        self.assertNotIn("sandbox",calls[0][1])
        self.assertEqual(calls[1][1]["sandboxPolicy"]["type"],"readOnly")
        self.assertEqual(calls[3][1]["sandbox"],"danger-full-access")
        self.assertTrue(calls[3][1]["excludeTurns"])

    def test_policy_and_bundle(self):
        from codex_client import sandbox_policy
        policy=sandbox_policy("workspace-write",str(self.root))
        self.assertEqual(wake.policy_access(json.dumps(policy),str(self.root)),"workspace-write")
        policy["writableRoots"].append(str(self.root.parent))
        self.assertIsNone(wake.policy_access(json.dumps(policy),str(self.root)))
        html=(ROOT/"ui/dist/panel.html").read_text(encoding="utf8")
        for marker in ('id="applyConfig"','id="autoConfig"','id="renameTopic"','id="renameInput"','id="refreshModels"','rename_conversation','refresh_models','set_topic_config','effective_effort'):
            self.assertIn(marker,html)
        self.assertNotIn("/*__BUNDLE__*/",html)

    def test_upgrade_existing_sqlite(self):
        from store import SCHEMA
        root=self.root/"legacy"
        (root/"runtime").mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(root/"runtime/bridge.sqlite3")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO conversations(cwd,topic,codex) VALUES ('old','name','{}')")
            db.commit()
        for _ in range(2):
            row=Store(root).rows("SELECT * FROM conversations")[0]
            self.assertTrue(row["session_uid"])
            self.assertEqual((row["topic"],row["codex"],row["codex_prefs"]),("name","{}",None))

    def test_watchdog_limits_and_activity(self):
        self.assertEqual(time_limits({}),(300,3600))
        self.assertEqual(time_limits(dict(timeout_sec=480)),(300,600))
        self.assertEqual(time_limits(dict(timeout_sec=1200)),(300,1200))
        self.assertEqual(time_limits(dict(timeout_sec=900,max_wall_sec=10,idle_timeout_sec=3)),(60,120))
        self.assertEqual(time_limits(dict(max_wall_sec=9999,idle_timeout_sec=2000)),(1800,7200))
        for tools in (mcp.CODEX_TOOLS,mcp.AGY_TOOLS):
            props=tools[0]["inputSchema"]["properties"]
            self.assertIn("max_wall_sec",props)
            self.assertEqual(props["idle_timeout_sec"]["default"],300)
            self.assertNotIn("default",props["timeout_sec"])
        jid=self.submit()
        with patch("codex_client.time.monotonic",return_value=0) as clock:
            watch=Watchdog(self.s,jid,{})
            for t in range(290,3400,290):
                clock.return_value=t
                self.assertIsNone(watch.check(False))
                watch.activity()
            clock.return_value=t+300
            self.assertEqual(watch.check(False),"idle_timeout")
            watch=Watchdog(self.s,jid,dict(max_wall_sec=120))
            clock.return_value+=120
            watch.activity()
            self.assertEqual(watch.check(False),"max_wall_timeout")
            self.assertEqual(Watchdog(self.s,jid,{}).check(True),"user_cancel")

    def test_turn_usage(self):
        def tokens(n):
            return dict(totalTokens=n,inputTokens=n-2,cachedInputTokens=n-3,outputTokens=2)
        usage=TurnUsage()
        usage.update(dict(total=tokens(110),last=tokens(10)))
        usage.update(dict(total=tokens(130),last=tokens(20)))
        usage.update(dict(total=tokens(130),last=tokens(20)))
        self.assertEqual(usage.value["totalTokens"],30)
        self.assertEqual(usage.value["cachedInputTokens"],27)
        new=TurnUsage({})
        new.update(dict(total=tokens(80),last=tokens(30)))
        self.assertEqual(new.value,tokens(80))
        first=TurnUsage(tokens(40))
        first.update(dict(total=tokens(60)))
        self.assertEqual(first.value["totalTokens"],20)
        fallback=TurnUsage()
        for n in (21,13,12):
            fallback.update(dict(last=tokens(n)))
        self.assertEqual(fallback.value["totalTokens"],46)
        self.assertEqual(fallback.source,"last_steps")
        missing=TurnUsage()
        missing.update(dict(total=tokens(8000)))
        self.assertEqual(missing.source,"partial")
        self.assertFalse(missing.value)

    def test_partial_on_failure_and_cancel(self):
        client=self.bridge.client
        for reason in ("error","user_cancel","idle_timeout","max_wall_timeout"):
            jid=self.submit()
            calls=[]
            def rpc(method,params):
                calls.append(method)
                if method.startswith("thread/"):
                    return {"thread":{"id":"t"}}
                chan=client.channels["t"]
                if method=="turn/start":
                    chan.put(("item/agentMessage/delta",dict(turnId="u",itemId="a",delta="原稿")))
                    chan.put(("item/completed",dict(turnId="u",item=dict(type="agentMessage",id="a",text="定稿"))))
                    chan.put(("item/agentMessage/delta",dict(turnId="u",itemId="b",delta="未完成")))
                    chan.put(("thread/tokenUsage/updated",dict(turnId="u",tokenUsage=dict(last=dict(totalTokens=17)))))
                    if reason=="error":
                        chan.put(("turn/completed",dict(turn=dict(id="u",status="failed",error="failure"))))
                    return dict(turn=dict(id="u"))
                if method=="turn/interrupt":
                    chan.put(("turn/completed",dict(turn=dict(id="u",status="interrupted"))))
                    return {}
                raise AssertionError(method)
            original=Watchdog.check
            def simulate(watch,cancelled):
                if "turn/start" in calls and client.channels["t"].empty():
                    if reason=="max_wall_timeout":
                        watch.start-=4000
                    if reason=="idle_timeout":
                        watch.last_activity-=301
                    cancelled=reason=="user_cancel"
                return original(watch,cancelled)
            with patch.object(client,"models",return_value=self.catalog()),patch.object(client,"start"),patch.object(client,"rpc",side_effect=rpc),patch.object(Watchdog,"check",simulate):
                self.bridge.run(jid,dict(prompt="test"))
            job=self.s.job(jid)
            self.assertEqual(job["abort_reason"],reason)
            self.assertEqual(job["partial_reply"],"定稿\n\n未完成")
            self.assertIn(job["partial_reply"],job["result"])
            self.assertEqual(job["usage"]["totalTokens"],17)
            self.assertEqual((job["model"],job["effort"],job["access"]),("A","low","read-only"))
            self.assertGreaterEqual(job["duration_sec"],0)
            self.assertGreater(job["last_event_ts"],0)
            self.assertEqual(calls.count("turn/interrupt"),int(reason!="error"))
            self.assertIn("thread/unsubscribe",calls)

    def test_cli_watchdogs(self):
        # Use local test subprocesses with real pipes, never launch external model clients.
        popen=subprocess.Popen
        def child(_cmd,**opts):
            return popen([sys.executable,"-B","-u","-c",script],**opts)
        args=dict(prompt="test",model="A",effort="low",cwd=str(self.root))
        with patch("subprocess.Popen",side_effect=child),patch("codex_client.time_limits",return_value=(1,15)):
            script='import sys,time;sys.stdin.read();print(\'{"type":"item.agent_message.delta","delta":"part"}\');time.sleep(8)'
            jid=self.s.submit("agy_to_codex",args,str(self.root),"fallback","read-only")[0]
            with patch("codex_client.find_codex_exe",return_value="mock"),self.assertRaisesRegex(InterruptedError,"idle_timeout"):
                self.bridge.client._fallback(jid,args,None,self.s.job(jid),"read-only")
            self.assertEqual(self.s.partial(jid),"part")
            self.assertEqual(self.s.job(jid)["abort_reason"],"idle_timeout")
            script='import time;print(\'{"step_update":{"step_type":"agent_response","text_delta":"start"}}\');time.sleep(8)'
            jid=self.s.submit("codex_to_agy",args,str(self.root),"reverse","write")[0]
            with patch("agy_client.find_agy_exe",return_value="mock"),self.assertRaisesRegex(InterruptedError,"idle_timeout"):
                agy_client.run(self.s,jid,args,{})
            self.assertEqual(self.s.partial(jid),"start")
            self.assertEqual(self.s.job(jid)["abort_reason"],"idle_timeout")
            script='import sys,time;print("review");print("step",file=sys.stderr);time.sleep(8)'
            with patch("bridge_mcp.find_codex_exe",return_value="mock"),patch.dict(os.environ,AGY_CODEX_BRIDGE_DEPTH="0"):
                msg,err=mcp.run_codex_review(args)
            self.assertTrue(err)
            self.assertIn("idle_timeout",msg)
            self.assertIn("review",msg)

    def test_panel_compacts_history_and_advances_cursor(self):
        jid=self.submit()
        for _ in range(150):
            self.s.event(jid,"delta","x","a")
        self.s.event(jid,"status","思考中")
        self.s.event(jid,"message","done","a")
        with patch.object(self.bridge.client,"models",return_value=self.catalog()),patch.object(self.bridge,"refresh"),patch.object(wake,"recent",return_value=[]):
            data=self.bridge.panel({})
            self.assertEqual([e["body"] for e in data["events"]],["test","done","思考中"])
            self.assertEqual(self.bridge.panel(dict(cursor=data["cursor"]))["events"],[])
            self.assertIn("last_event_ts",data["jobs"][0])

    def test_v21_bundle(self):
        html=(ROOT/"ui/dist/panel.html").read_text(encoding="utf8")
        for marker in ("expandMessages","collapseAll","card-toggle","aria-expanded","code-head","last_event_ts","duration_sec","table-wrap"):
            self.assertIn(marker,html)
        self.assertNotIn("<script src",html)
        self.assertNotIn("innerHTML",(ROOT/"ui/src/panel.js").read_text(encoding="utf8"))

    def profile(self):
        home=self.root/"user profile"
        home.mkdir()
        env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),LOCALAPPDATA=str(home/"local"),
                 CODEX_HOME=str(home/".codex"),AGY_CODEX_BRIDGE_DATA_DIR=str(home/"data"),
                 CODEX_CLI_PATH=sys.executable,AGY_CLI_PATH=sys.executable)
        return home,env

    def test_public_defaults(self):
        for tools in (mcp.CODEX_TOOLS,mcp.AGY_TOOLS):
            self.assertEqual(tools[0]["inputSchema"]["properties"]["access"]["default"],"read-only")
        for key in ("auto_detect_5h","ac_prevent_sleep","warmup_enabled"):
            self.assertFalse(self.s.get(key))
        with patch.dict(os.environ,{"OTHER_SECRET":"private","GITHUB_TOKEN":"private","HTTP_PROXY":"http://proxy.example"}):
            for mode in (True,False):
                env=build_env(for_agy=mode)
                self.assertFalse(any(v=="private" for v in env.values()))

    def test_doctor_install_and_uninstall(self):
        home,env=self.profile()
        def run(*args):
            return subprocess.run([sys.executable,"-B",*args],cwd=ROOT,env=env,capture_output=True,text=True,timeout=20)
        check=run("doctor.py")
        self.assertIn("[FAIL]",check.stdout)
        self.assertFalse(list(home.iterdir()))
        cfg=home/".codex/config.toml"
        cfg.parent.mkdir()
        cfg.write_bytes(b'# preserve\r\n[other]\r\nactive = true\r\n')
        original=cfg.read_bytes()
        mcp_file=home/".gemini/config/plugins/codex-bridge/mcp_config.json"
        mcp_file.parent.mkdir(parents=True)
        other={"mcpServers":{"example":{"command":"other"}}}
        mcp_file.write_text(json.dumps(other))
        for _ in range(2):
            result=run("setup_bridge.py")
            self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(cfg.read_text().count("[mcp_servers.antigravity_bridge]"),1)
        self.assertEqual(next((home/"data/backups").glob("*/config.toml")).read_bytes(),original)
        check=run("doctor.py")
        self.assertEqual(check.returncode,0,check.stdout+check.stderr)
        self.assertIn("[WARN]",check.stdout)
        self.assertFalse((home/"data/runtime").exists())
        Store(home/"data")
        self.assertIn("[PASS] SQLite",run("doctor.py").stdout)
        result=run("setup_bridge.py","--remove")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(cfg.read_bytes(),original)
        self.assertEqual(json.loads(mcp_file.read_text()),other)
        self.assertTrue((home/"data/runtime/bridge.sqlite3").exists())
        cfg.write_text('[mcp_servers.antigravity_bridge]\ncommand="other"\n')
        self.assertNotEqual(run("setup_bridge.py").returncode,0)
        self.assertFalse((mcp_file.parent/"plugin.json").exists())

    def test_missing_cli_warning(self):
        home,env=self.profile()
        env.update(AGY_CLI_PATH="",PATH=str(home))
        run=subprocess.run([sys.executable,"-X","utf8","setup_bridge.py"],cwd=ROOT,env=env,
                           capture_output=True,encoding="utf8",timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn("agy missing",run.stdout)
        self.assertIn("补齐 CLI 后重启",run.stdout)

    def test_install_dry_run(self):
        home,env=self.profile()
        result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
            "-File",str(ROOT/"install.ps1"),"-DryRun","-InstallWakeupTask"],cwd=ROOT,env=env,
            capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn(b"DRY RUN",result.stdout)
        # Windows PowerShell itself creates AppData startup profiling files.
        self.assertFalse([p for p in home.iterdir() if p.name!="AppData"])
        self.assertFalse(list(home.rglob("*.toml"))+list(home.rglob("*.json")))

    def test_actual_120s_handoff(self):
        # Exercise the normal stdio entrypoint with a deterministic slow backend, without billing.
        backend="""import time,sys,os
os.environ["AGY_CODEX_BRIDGE_DEPTH"]="0"
from pathlib import Path
import bridge_mcp as b
from store import Store
original=b.Bridge.__init__
def init(self,mode): original(self,mode,Store(Path(sys.argv[1])))
b.Bridge.__init__=init
def slow(self,jid,args,tid):
    time.sleep(124)
    return dict(reply='done',session_id='synthetic')
b.Client.models=lambda *a,**kw: dict(models=[dict(id='mock',isDefault=True,defaultReasoningEffort='low',supportedReasoningEfforts=['low'])])
b.Client.run=slow
b.serve('codex')
"""
        with subprocess.Popen([sys.executable,"-u","-c",backend,str(self.root)],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=HIDDEN) as p:
            try:
                def send(i,name,args):
                    p.stdin.write((json.dumps(dict(id=i,method="tools/call",params=dict(name=name,arguments=args)))+"\n").encode())
                    p.stdin.flush()
                started=time.monotonic()
                args=dict(prompt="test",topic="slow",request_id="stable",cwd=str(self.root))
                send(1,"ask_codex",args)
                send(2,"ask_codex",args)
                messages=[json.loads(p.stdout.readline())["result"]["structuredContent"] for _ in range(2)]
                self.assertTrue(118<=time.monotonic()-started<130)
                self.assertEqual(messages[0]["job_id"],messages[1]["job_id"])
                time.sleep(5)
                send(3,"get_codex_task_status",{"job_id":messages[0]["job_id"]})
                status=json.loads(p.stdout.readline())["result"]["structuredContent"]
                self.assertEqual(status["status"],"completed")
                self.assertIn("done",status["result"])
            finally:
                p.stdin.close()
                p.wait(15)

if __name__=="__main__":
    unittest.main()
