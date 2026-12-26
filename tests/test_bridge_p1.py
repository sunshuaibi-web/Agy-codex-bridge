import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import wakeup_daemon as wake
from bridge_mcp import Bridge
from codex_client import Client
from codex_client import resolve_config, UnknownDelivery
from store import Store


class TestBridgeP1(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name))
        self.b=Bridge(store=self.s)
        self.c=self.b.client
        self.addCleanup(self.b.work.shutdown)
        self.addCleanup(self.b.control.shutdown)
        self.args=dict(topic="p1-test",cwd=tmp.name,prompt="plan",effort="persistent",collaboration_mode="plan")
        self.catalog=dict(models=[
            dict(id="A",isDefault=True,defaultReasoningEffort="high",supportedReasoningEfforts=["high","persistent"]),
            dict(id="B",defaultReasoningEffort="high",supportedReasoningEfforts=["high"])])
        self.calls=[]
        self.events=[]
        for mock in (patch.dict(os.environ,AGY_CODEX_BRIDGE_DEPTH="0"),patch.object(self.c,"start"),
                     patch.object(self.c,"models",return_value=self.catalog),patch.object(self.c,"rpc",side_effect=self.rpc)):
            mock.start()
            self.addCleanup(mock.stop)

    def rpc(self,method,params):
        self.calls.append((method,params))
        if method in ("thread/start","thread/resume"):
            return dict(thread=dict(id="tid"),model=params["model"],reasoningEffort="persistent")
        if method=="turn/start":
            if self.events is not None:
                for e in self.events:
                    self.c.channels["tid"].put(e)
                self.finish()
            return dict(turn=dict(id="turn"))
        if method=="turn/steer":
            self.assertTrue(threading.current_thread().name.startswith("control"))
            return dict(turnId="turn")
        return {}

    def finish(self):
        self.c.channels["tid"].put(("turn/completed",dict(turn=dict(id="turn",status="completed"))))

    def wait_for(self,jid,key,value):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            job=self.s.job(jid)
            if job[key]==value:
                return job
            time.sleep(.02)
        self.fail(str(job))

    def test_experimental_initialize(self):
        client=Client(self.s)
        with patch("codex_client.find_codex_exe",return_value="codex"),patch("codex_client.build_env",return_value={}), \
             patch("codex_client.subprocess.Popen"),patch("codex_client.threading.Thread"), \
             patch.object(client,"rpc",side_effect=[{},dict(account=dict(type="chatgpt"))]) as rpc:
            client.start()
            method,params=rpc.call_args_list[0].args
            self.assertEqual(method,"initialize")
            self.assertTrue(params["capabilities"]["experimentalApi"])
            client.close()

    def test_native_modes_do_not_fall_back(self):
        self.c.start.side_effect=OSError("unavailable")
        for args in (dict(self.args,collaboration_mode="default"),dict(self.args,effort="high")):
            job=self.wait_for(self.b.submit(args),"status","failed")
            self.assertIn("app-server",job["result"])

    def test_plan_wakeup_without_owner_needs_check(self):
        cwd=self.args["cwd"]
        self.wait_for(self.b.submit(self.args),"status","completed")
        self.s.reserve("tid","turn",cwd,"read-only",100)
        w=self.s.rows("SELECT * FROM wakeups")[0]
        q={"observed":200,"5h":{"used":2},"7d":{"used":3}}
        with patch.object(wake,"native",return_value=dict(cwd=cwd)),patch.object(wake,"read_rows",return_value=[]), \
             patch.object(wake,"has_turn_after",return_value="no"),patch.object(wake,"desktop_running",return_value=True), \
             patch.object(wake,"exact_authority",return_value="read-only"),patch.object(wake.subprocess,"run") as run:
            wake.deliver(self.s,w,q,200)
            run.assert_not_called()
        self.assertEqual(self.s.rows("SELECT status FROM wakeups")[0]["status"],"needs_check")

    def test_supported_efforts_and_mcp_schema(self):
        props={t["name"]:t["inputSchema"] for t in self.b.rpc(dict(method="tools/list"))["tools"]}
        ask=props["ask_codex"]["properties"]
        self.assertIn("persistent",ask["effort"]["enum"])
        self.assertNotIn("persistent",ask)
        self.assertEqual(ask["collaboration_mode"]["enum"],["default","plan"])
        self.assertEqual(props["steer_codex"]["required"],["job_id","message"])
        rows=[dict(id="A",supportedReasoningEfforts=["high",dict(reasoningEffort="persistent")])]
        with patch.object(self.c,"rpc",return_value=dict(data=rows)):
            self.assertEqual(self.c._fetch_model_entries()[0]["supportedReasoningEfforts"],["high","persistent"])
        self.assertEqual(resolve_config(self.catalog,{},self.args,{})["effort"],"persistent")
        with self.assertRaisesRegex(ValueError,"B .*persistent"):
            resolve_config(self.catalog,{},dict(self.args,model="B"),{})
        with self.assertRaisesRegex(ValueError,"override_scope"):
            resolve_config(self.catalog,dict(effort="high"),self.args,{})
        with self.assertRaisesRegex(ValueError,"collaboration_mode"):
            self.b.submit(dict(self.args,collaboration_mode="unknown"))

    def test_plan_stream_and_final(self):
        self.events=[
            ("item/started",dict(item=dict(type="sleep"))),
            ("item/started",dict(item=dict(type="plan"))),
            ("item/plan/delta",dict(itemId="p",delta="步骤一")),
            ("item/plan/delta",dict(itemId="p",delta="…")),
            ("item/completed",dict(item=dict(id="p",type="plan",text="步骤一\n步骤二"))),
            ("item/plan/delta",dict(itemId="q",delta="附录")),
            ("item/completed",dict(item=dict(type="agentMessage",phase="final_answer",text="请确认",id="a")))]
        jid=self.b.submit(self.args)
        job=self.wait_for(jid,"status","completed")
        start=dict(self.calls)["turn/start"]
        self.assertEqual(job["access"],"read-only")
        self.assertEqual(start["effort"],"persistent")
        self.assertEqual(start["collaborationMode"],dict(mode="plan",settings=dict(
            model="A",reasoning_effort="persistent",developer_instructions=None)))
        self.assertEqual(self.s.wake_config("tid","turn")["collaboration_mode"],"plan")
        self.assertEqual(job["collaboration_mode"],"plan")
        self.assertTrue(job["result"].startswith("步骤一\n步骤二\n\n附录\n\n请确认"),job)
        self.assertEqual(job["result"].count("步骤一"),1)
        events=self.s.rows("SELECT type,body FROM events WHERE job_id=? ORDER BY seq",(jid,))
        for text in ("等待中","规划中","步骤一","步骤一\n步骤二"):
            self.assertIn(text,[e["body"] for e in events])
        self.assertEqual([e["body"] for e in self.s.panel_events(1,0) if e["item_id"]=="p"],["步骤一\n步骤二"])
        self.assertFalse(self.c.active_turns)
        self.events=[]
        jid=self.b.submit(dict(topic=self.args["topic"],cwd=self.args["cwd"],prompt="next",access="read-only"))
        self.wait_for(jid,"status","completed")
        self.assertEqual(dict(self.calls)["turn/start"]["collaborationMode"]["mode"],"default")

    def test_persistent_topic_preference(self):
        self.s.submit("agy_to_codex",self.args,self.args["cwd"],"p1-test","read-only")
        row=self.s.rows("SELECT id,session_uid FROM conversations")[0]
        payload=dict(conversation_id=row["id"],session_uid=row["session_uid"],model="A",
                     effort="persistent",previous_effort="high")
        self.b.action(dict(action="set_topic_config",payload=payload))
        self.assertEqual(self.s.rows("SELECT json_extract(codex_prefs,'$.previous_effort') prev FROM conversations")[0]["prev"],"high")
        with self.assertRaisesRegex(ValueError,"B .*persistent"):
            self.b.action(dict(action="set_topic_config",payload=dict(payload,model="B")))

    def test_live_control_channel(self):
        self.events=None
        jid=self.b.submit(self.args)
        self.wait_for(jid,"turn_id","turn")
        msg=dict(method="tools/call",params=dict(name="steer_codex",arguments=dict(job_id=jid,message="补充测试")))
        pool=self.b.request_pool(msg)
        self.assertIs(pool,self.b.control)
        try:
            watch=self.c.active_turns["tid"][1]
            watch.last_activity-=30
            before=watch.last_activity
            with self.assertRaisesRegex(ValueError,"活动回合"):
                self.c.steer("tid","stale","ignore")
            with patch.object(self.c,"rpc",return_value=dict(turnId="other")):
                with self.assertRaises(UnknownDelivery):
                    self.c.steer("tid","turn","ignore")
            self.assertEqual(before,watch.last_activity)
            with patch.object(self.b.work,"submit",side_effect=AssertionError("work queue")):
                result=pool.submit(self.b.rpc,msg).result(3)
            self.assertFalse(result["isError"],result)
            self.assertEqual(dict(self.calls)["turn/steer"],dict(threadId="tid",expectedTurnId="turn",
                input=[dict(type="text",text="补充测试")]))
            self.assertGreater(watch.last_activity,before)
            self.assertEqual(self.s.job(jid)["last_event_ts"],watch.event_ts)
            self.assertEqual(self.s.rows("SELECT author,body FROM events WHERE type='steer'"),
                             [dict(author="Antigravity",body="补充测试")])
            self.assertEqual(self.s.partial(jid),"")
            uid=self.s.rows("SELECT session_uid FROM conversations")[0]["session_uid"]
            payload=dict(job_id=jid,message="面板插话",conversation_id=1,session_uid="stale")
            with self.assertRaisesRegex(ValueError,"不匹配"):
                self.b.action(dict(action="steer_job",payload=payload))
            payload["session_uid"]=uid
            response=pool.submit(self.b.action,dict(action="steer_job",payload=payload)).result(3)
            self.assertEqual(response["turn_id"],"turn")
            self.assertEqual([e["body"] for e in self.s.panel_events(1,0) if e["type"]=="steer"],
                             ["补充测试","面板插话"])
        finally:
            self.finish()
        self.wait_for(jid,"status","completed")
        self.assertIn("未运行",self.b.rpc(msg)["content"][0]["text"])

    def test_not_ready_and_recursion(self):
        jid,_=self.s.submit("agy_to_codex",self.args,self.args["cwd"],"p1-test","read-only")
        self.s.execute("UPDATE jobs SET status='running' WHERE id=?",(jid,))
        with self.assertRaisesRegex(ValueError,"turn_id"):
            self.b.dispatch("steer_codex",dict(job_id=jid,message="wait"))
        with patch.dict(os.environ,AGY_CODEX_BRIDGE_DEPTH="1"),self.assertRaises(PermissionError):
            self.b.dispatch("steer_codex",dict(job_id=jid,message="wait"))
