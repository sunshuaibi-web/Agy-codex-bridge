import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bridge_mcp
import codex_client
import wakeup_daemon
from store import Store


class FakeAppServer:
    """In-memory mock of codex app-server stdio JSON-RPC stream."""

    def __init__(self, handler):
        self.handler = handler
        self.sent = []
        self.incoming = queue.Queue()
        self.closed = False
        self.stdout = self._iter_stdout()
        self.stdin = self

    def write(self, data):
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            msg = json.loads(line)
            self.sent.append(msg)
            self.handler(self, msg)

    def flush(self):
        pass

    def close(self):
        self.closed = True
        self.incoming.put(None)

    def push(self, obj):
        self.incoming.put((json.dumps(obj) + "\n").encode("utf-8"))

    def _iter_stdout(self):
        while True:
            item = self.incoming.get()
            if item is None:
                break
            yield item

    def poll(self):
        return 0 if self.closed else None

    def terminate(self):
        self.close()

    def wait(self, timeout=None):
        return 0


def attach_fake_client(bridge, fake_server):
    c = bridge.client
    c.proc = fake_server
    c.exe = "fake-codex.exe"
    c.identity = "chatgpt"
    c.epoch = 1
    c.start = lambda force_restart=False: None
    c.models = lambda force=False, cwd=None, wait=False: {
        "models": [
            {
                "id": "gpt-6.3-astra",
                "displayName": "GPT-6.3 Astra",
                "isDefault": True,
                "defaultReasoningEffort": "high",
                "supportedReasoningEfforts": [
                    "low",
                    "medium",
                    "high",
                    "xhigh",
                    "max",
                    "ultra",
                    "persistent",
                ],
            }
        ],
        "defaults": {"model": "gpt-6.3-astra", "effort": "high"},
        "observed": time.time(),
    }
    t = threading.Thread(target=c._read, args=(fake_server, 1), daemon=True)
    c.reader = t
    t.start()
    return c


class TestBridgeP2P3(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.store = Store(self.root)
        self.bridge = bridge_mcp.Bridge("codex", store=self.store, wait=10)
        self.bridge.refresh = lambda force=False: None

    def tearDown(self):
        self.bridge.stop.set()
        if self.bridge.client.proc:
            self.bridge.client.proc.close()
        self.bridge.control.shutdown(wait=True)
        self.bridge.work.shutdown(wait=True)
        self.tmp.cleanup()

    def test_p2_request_user_input_blocking_and_poll_immediate(self):
        received_answer = {}

        def handler(srv, msg):
            if "method" not in msg:
                # Response to server request
                received_answer[msg["id"]] = msg.get("result")
                srv.push({"method": "serverRequest/resolved", "params": {"threadId": "thr-1", "requestId": msg["id"]}})
                srv.push({
                    "method": "item/completed",
                    "params": {
                        "threadId": "thr-1",
                        "turnId": "turn-1",
                        "item": {"id": "p1", "type": "plan", "text": "Final plan with Alpha"},
                    },
                })
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-1", "turn": {"id": "turn-1", "status": "completed"}}})
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-1"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-1"}}})
                # Server initiates blocking requestUserInput
                srv.push({
                    "id": "srv-req-1",
                    "method": "item/tool/requestUserInput",
                    "params": {
                        "threadId": "thr-1",
                        "turnId": "turn-1",
                        "itemId": "qitem-1",
                        "isBlocking": True,
                        "questions": [{"id": "choice", "question": "Pick Alpha or Beta?", "options": [{"label": "Alpha"}, {"label": "Beta"}]}],
                    },
                })
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)

        jid = self.bridge.submit({
            "prompt": "Make a plan",
            "topic": "p2-plan",
            "cwd": str(self.work),
            "collaboration_mode": "plan",
        })
        # Wait until waiting_for_input
        deadline = time.monotonic() + 5
        job = None
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "waiting_for_input" and job.get("pending_input"):
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "waiting_for_input")
        pi = job["pending_input"]
        self.assertEqual(pi["kind"], "request_user_input")
        self.assertTrue(pi["is_blocking"])

        # poll_pending must return immediately (before 10s deadline) when waiting_for_input
        delivered = []
        pending = {99: (jid, "ndjson", time.monotonic() + 100, "tok1")}
        bridge_mcp.poll_pending(self.store, pending, lambda rid, fr, res: delivered.append((rid, res)))
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0][1]["structuredContent"]["status"], "waiting_for_input")
        self.assertEqual(delivered[0][1]["structuredContent"]["pending_input"]["id"], pi["id"])

        # Reply via MCP dispatch
        rep = self.bridge.dispatch("reply_codex_input", {"input_id": pi["id"], "answer": "Alpha"})
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["resumed"])
        self.assertEqual(received_answer["srv-req-1"], {"answers": {"choice": {"answers": ["Alpha"]}}})

        # Double-reply must fail cleanly
        with self.assertRaises(ValueError):
            self.bridge.dispatch("reply_codex_input", {"input_id": pi["id"], "answer": "Beta"})

        # Wait for job completion
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertIn("Final plan with Alpha", job["result"])

    def test_p2_dynamic_tool_consult_and_unknown_tool_rejected(self):
        tool_replies = {}
        thread_start_params = {}

        def handler(srv, msg):
            if "method" not in msg:
                tool_replies[msg["id"]] = msg.get("result")
                if msg["id"] == "call-consult":
                    srv.push({
                        "method": "item/completed",
                        "params": {
                            "threadId": "thr-2",
                            "turnId": "turn-2",
                            "item": {"id": "m1", "type": "agentMessage", "text": "Used Lavender advice", "phase": "final_answer"},
                        },
                    })
                    srv.push({"method": "turn/completed", "params": {"threadId": "thr-2", "turn": {"id": "turn-2", "status": "completed"}}})
                return
            m = msg["method"]
            if m == "thread/start":
                thread_start_params.update(msg["params"])
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-2"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-2"}}})
                # Unsupported dynamic tool first
                srv.push({"id": "call-bad", "method": "item/tool/call", "params": {"threadId": "thr-2", "turnId": "turn-2", "callId": "c0", "tool": "evil_tool", "arguments": {}}})
                # Supported consult_antigravity
                srv.push({
                    "id": "call-consult",
                    "method": "item/tool/call",
                    "params": {
                        "threadId": "thr-2",
                        "turnId": "turn-2",
                        "callId": "c1",
                        "tool": "consult_antigravity",
                        "arguments": {"question": "Keep violet palette?", "options": ["Yes", "No"], "needs_user_decision": True},
                    },
                })
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)

        jid = self.bridge.submit({"prompt": "Design UI", "topic": "p2-consult", "cwd": str(self.work), "effort": "persistent"})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "waiting_for_input" and job.get("pending_input"):
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "waiting_for_input")
        self.assertEqual(thread_start_params["dynamicTools"][0]["name"], "consult_antigravity")
        self.assertFalse(tool_replies["call-bad"]["success"])

        pi = job["pending_input"]
        self.assertEqual(pi["kind"], "dynamic_tool")
        self.assertTrue(pi["payload"]["needs_user_decision"])

        # Also test panel_poll + panel_action reply_input
        panel_data = self.bridge.panel({"topic": "p2-consult"})
        self.assertEqual(len(panel_data["pending_inputs"]), 1)
        conv = next(t for t in panel_data["topics"] if t["topic"] == "p2-consult")
        self.bridge.action({
            "action": "reply_input",
            "payload": {"conversation_id": conv["id"], "session_uid": conv["session_uid"], "input_id": pi["id"], "answer": "Yes, keep Lavender"},
        })
        self.assertEqual(
            tool_replies["call-consult"],
            {"success": True, "contentItems": [{"type": "inputText", "text": "Yes, keep Lavender"}]},
        )

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertIn("Used Lavender advice", job["result"])

    def test_p2_async_question_replies_via_steer(self):
        steers = []

        def handler(srv, msg):
            if "method" not in msg:
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-3"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-3"}}})
                srv.push({
                    "method": "item/completed",
                    "params": {
                        "threadId": "thr-3",
                        "turnId": "turn-3",
                        "item": {
                            "id": "m-async",
                            "type": "agentMessage",
                            "text": "Choose mode\n- Fast\n- Deep",
                            "delivery": "async",
                            "questions": [{"title": "Choose mode", "options": ["Fast", "Deep"]}],
                        },
                    },
                })
            elif m == "turn/steer":
                steers.append(msg["params"])
                srv.push({"id": msg["id"], "result": {"turnId": "turn-3"}})
                srv.push({
                    "method": "item/completed",
                    "params": {
                        "threadId": "thr-3",
                        "turnId": "turn-3",
                        "item": {"id": "m-done", "type": "agentMessage", "text": "Proceeding with Deep", "phase": "final_answer"},
                    },
                })
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-3", "turn": {"id": "turn-3", "status": "completed"}}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)

        jid = self.bridge.submit({"prompt": "Plan async", "topic": "p2-async", "cwd": str(self.work), "collaboration_mode": "plan"})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "waiting_for_input" and job.get("pending_input"):
                break
            time.sleep(0.05)
        pi = job["pending_input"]
        self.assertEqual(pi["kind"], "async_question")

        self.bridge.dispatch("reply_codex_input", {"input_id": pi["id"], "answer": "Deep"})
        self.assertEqual(len(steers), 1)
        self.assertEqual(steers[0]["expectedTurnId"], "turn-3")
        self.assertEqual(steers[0]["input"][0]["text"], "Deep")

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertIn("Proceeding with Deep", job["result"])

    def test_p2_watchdog_pauses_idle_and_honors_cancel(self):
        self.assertEqual(codex_client.time_limits({}), (300, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "high"}), (600, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "xhigh"}), (600, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "max"}), (900, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "persistent"}), (900, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "low", "goal": "Finish"}), (900, 3600))
        self.assertEqual(codex_client.time_limits({"effort": "high", "idle_timeout_sec": 420}), (420, 3600))
        wd = codex_client.Watchdog(None, "j1", {"idle_timeout_sec": 60, "max_wall_sec": 600})
        wd.last_activity = time.monotonic() - 120
        wd.set_waiting(True)
        self.assertIsNone(wd.check(False))
        # Cancel still works while waiting
        self.assertEqual(wd.check(True), "user_cancel")

        # Unpausing resets last_activity
        wd2 = codex_client.Watchdog(None, "j2", {"idle_timeout_sec": 60, "max_wall_sec": 600})
        wd2.last_activity = time.monotonic() - 120
        wd2.set_waiting(True)
        wd2.set_waiting(False)
        self.assertIsNone(wd2.check(False))

    def test_p3_native_goal_multiturn_with_midgoal_feedback(self):
        goal_state = {"status": "active", "turn": 0}
        steers = []
        manual_turn_starts = []
        settings_updates = []

        def handler(srv, msg):
            if "method" not in msg:
                # Dynamic tool reply during Turn 1
                srv.push({
                    "method": "item/completed",
                    "params": {
                        "threadId": "thr-g",
                        "turnId": "g-turn-1",
                        "item": {"id": "gm1", "type": "agentMessage", "text": "Step 1 done with feedback"},
                    },
                })
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-g", "turn": {"id": "g-turn-1", "status": "completed"}}})
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-g"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "thread/settings/update":
                settings_updates.append(msg["params"])
                srv.push({"id": msg["id"], "result": {}})
            elif m == "turn/start":
                manual_turn_starts.append(msg["params"])
                srv.push({"id": msg["id"], "result": {"turn": {"id": "unexpected"}}})
            elif m == "thread/goal/set":
                goal_state["status"] = msg["params"]["status"]
                srv.push({"id": msg["id"], "result": {"goal": {"status": goal_state["status"], "objective": msg["params"].get("objective", "")}}})
                if goal_state["status"] == "active":
                    # Auto-start Turn 1
                    goal_state["turn"] = 1
                    srv.push({"method": "turn/started", "params": {"threadId": "thr-g", "turn": {"id": "g-turn-1"}}})
                    srv.push({"method": "thread/goal/updated", "params": {"threadId": "thr-g", "goal": {"status": "active"}}})
                    srv.push({
                        "id": "g-call-1",
                        "method": "item/tool/call",
                        "params": {
                            "threadId": "thr-g",
                            "turnId": "g-turn-1",
                            "callId": "gc1",
                            "tool": "consult_antigravity",
                            "arguments": {"question": "Proceed to phase 2?"},
                        },
                    })
            elif m == "turn/steer":
                steers.append(msg["params"])
                srv.push({"id": msg["id"], "result": {"turnId": msg["params"]["expectedTurnId"]}})
            elif m == "thread/goal/get":
                if goal_state["turn"] == 1:
                    # Still active after Turn 1 -> auto-spawn Turn 2!
                    srv.push({"id": msg["id"], "result": {"goal": {"status": "active"}}})
                    goal_state["turn"] = 2
                    srv.push({"method": "turn/started", "params": {"threadId": "thr-g", "turn": {"id": "g-turn-2"}}})
                    srv.push({
                        "method": "item/completed",
                        "params": {
                            "threadId": "thr-g",
                            "turnId": "g-turn-2",
                            "item": {"id": "gm2", "type": "agentMessage", "text": "Step 2 finished", "phase": "final_answer"},
                        },
                    })
                    goal_state["status"] = "complete"
                    srv.push({"method": "thread/goal/updated", "params": {"threadId": "thr-g", "goal": {"status": "complete"}}})
                    srv.push({"method": "turn/completed", "params": {"threadId": "thr-g", "turn": {"id": "g-turn-2", "status": "completed"}}})
                else:
                    srv.push({"id": msg["id"], "result": {"goal": {"status": goal_state["status"]}}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)

        jid = self.bridge.submit({
            "prompt": "Run multi-turn goal",
            "goal": "Finish step 1 and step 2 with Antigravity feedback",
            "goal_budget": 150000,
            "topic": "p3-goal",
            "cwd": str(self.work),
            "access": "read-only",
        })

        # Wait for mid-goal consult_antigravity
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "waiting_for_input" and job.get("pending_input"):
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "waiting_for_input")
        self.assertEqual(job["goal_status"], "active")
        self.assertEqual(manual_turn_starts, [])
        self.assertEqual(settings_updates[0]["sandboxPolicy"], {"type": "readOnly"})

        # Fire mid-goal steer_codex WITHOUT interrupting Goal!
        st = self.bridge.dispatch("steer_codex", {"job_id": jid, "message": "Also verify edge cases"})
        self.assertTrue(st["ok"])
        self.assertEqual(st["turn_id"], "g-turn-1")

        # Reply to consult_antigravity -> Turn 1 finishes -> Turn 2 auto-runs -> Goal completes!
        pi = job["pending_input"]
        self.bridge.dispatch("reply_codex_input", {"input_id": pi["id"], "answer": "Approved for phase 2"})

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["goal_status"], "complete")
        self.assertEqual(job["goal_turns"], 2)
        self.assertIn("Step 2 finished", job["result"])
        self.assertIn("Goal:complete(2轮)", job["result"])

    def test_p3_wakeup_daemon_blocks_goal_downgrade_without_owner(self):
        jid, _ = self.store.submit(
            "agy_to_codex",
            {"prompt": "Goal work", "goal": "Long goal", "goal_budget": 200000},
            str(self.work),
            "p3-wake",
            "read-only",
        )
        self.store.update_meta(jid, goal="Long goal", goal_budget=200000, model="gpt-6.3-astra", effort="high")
        self.store.execute("UPDATE jobs SET thread_id='thr-w',turn_id='turn-w',status='failed' WHERE id=?", (jid,))
        cfg = self.store.wake_config("thr-w", "turn-w")
        self.assertEqual(cfg["goal"], "Long goal")
        self.assertEqual(cfg["goal_budget"], 200000)

        self.store.reserve("thr-w", "turn-w", str(self.work), "read-only", int(time.time()) - 200)
        w = self.store.rows("SELECT * FROM wakeups WHERE thread_id='thr-w'")[0]
        q = {"observed": time.time(), "5h": {"used": 5, "reset": time.time() + 3600}, "7d": {"used": 10, "reset": time.time() + 86400}}
        with mock.patch.object(wakeup_daemon, "has_turn_after", return_value="no"), \
             mock.patch.object(wakeup_daemon, "read_rows", return_value=[]), \
             mock.patch.object(wakeup_daemon, "desktop_running", return_value=False), \
             mock.patch.object(wakeup_daemon, "no_cli_owner", return_value=True), \
             mock.patch.object(wakeup_daemon, "native", return_value={"cwd": str(self.work), "rollout_path": ""}), \
             mock.patch.object(wakeup_daemon, "exact_authority", return_value="read-only"):
            wakeup_daemon.deliver(self.store, w, q, time.time(), client=None, owner_call=None)
        updated = self.store.rows("SELECT status FROM wakeups WHERE id=?", (w["id"],))[0]
        self.assertEqual(updated["status"], "needs_check")

    def test_p2_nonblocking_resolved_and_recover_waiting_input(self):
        # Non-blocking requestUserInput does not pause job and clears on serverRequest/resolved
        def handler(srv, msg):
            if "method" not in msg:
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-nb"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-nb"}}})
                srv.push({
                    "id": "nb-req-1",
                    "method": "item/tool/requestUserInput",
                    "params": {
                        "threadId": "thr-nb",
                        "turnId": "turn-nb",
                        "itemId": "nb-item",
                        "isBlocking": False,
                        "questions": [{"id": "note", "question": "Optional note?"}],
                    },
                })
                srv.push({"method": "serverRequest/resolved", "params": {"threadId": "thr-nb", "requestId": "nb-req-1"}})
                srv.push({"method": "item/completed", "params": {"threadId": "thr-nb", "turnId": "turn-nb", "item": {"id": "m1", "type": "agentMessage", "text": "Continued seamlessly", "phase": "final_answer"}}})
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-nb", "turn": {"id": "turn-nb", "status": "completed"}}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)
        jid = self.bridge.submit({"prompt": "Non-blocking test", "topic": "p2-nb", "cwd": str(self.work)})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(self.store.active_pending_inputs(jid=jid), [])

        # Recover dead waiting_for_input job expires pending_inputs
        jid2, _ = self.store.submit("agy_to_codex", {"prompt": "orphan"}, str(self.work), "p2-orphan", "read-only")
        self.store.execute("UPDATE jobs SET status='waiting_for_input',owner=999999,started_at=?,last_event_ts=? WHERE id=?", (time.time() - 5, time.time(), jid2))
        iid = self.store.add_pending_input(jid2, "thr-o", "turn-o", "dynamic_tool", True, "rpc-o", "call-o", {"question": "Orphan?"})
        with mock.patch.object(bridge_mcp, "pid_dead", return_value=True):
            self.bridge.recover()
        self.assertEqual(self.store.job(jid2)["status"], "needs_check")
        self.assertEqual(self.store.get_pending_input(iid)["status"], "expired")

    def test_p3_manage_codex_goal_control_actions(self):
        calls = []

        def handler(srv, msg):
            if "method" not in msg:
                return
            calls.append((msg["method"], msg["params"]))
            if msg["method"] == "thread/goal/get":
                srv.push({"id": msg["id"], "result": {"goal": {"status": "active", "objective": "Obj"}}})
            elif msg["method"] == "thread/goal/set":
                srv.push({"id": msg["id"], "result": {"goal": {"status": msg["params"]["status"], "objective": "Obj"}}})
            elif msg["method"] == "thread/goal/clear":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)
        r1 = self.bridge.dispatch("manage_codex_goal", {"thread_id": "thr-ctrl", "action": "status"})
        self.assertEqual(r1["goal"]["status"], "active")
        r2 = self.bridge.dispatch("manage_codex_goal", {"thread_id": "thr-ctrl", "action": "pause"})
        self.assertEqual(r2["goal"]["status"], "paused")
        r3 = self.bridge.dispatch("manage_codex_goal", {"thread_id": "thr-ctrl", "action": "clear"})
        self.assertTrue(r3["cleared"])
        self.assertEqual([c[0] for c in calls], ["thread/goal/get", "thread/goal/set", "thread/goal/clear"])

    def test_liveness_probe_protects_active_thinking_and_catches_silent_idle(self):
        # Case 1: thread/read returns active -> must NOT interrupt ongoing deep thinking
        interrupts = []
        probes = []

        def handler_active(srv, msg):
            if "method" not in msg:
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-live"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-live"}}})
            elif m == "thread/read":
                probes.append(msg["params"])
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-live", "status": {"type": "active", "activeFlags": []}}}})
                # Now deliver final result after probe proved liveness
                srv.push({"method": "item/completed", "params": {"threadId": "thr-live", "turnId": "turn-live", "item": {"id": "m1", "type": "agentMessage", "text": "Deep thought finished", "phase": "final_answer"}}})
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-live", "turn": {"id": "turn-live", "status": "completed"}}})
            elif m == "turn/interrupt":
                interrupts.append(msg["params"])
                srv.push({"id": msg["id"], "result": {}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler_active)
        attach_fake_client(self.bridge, srv)
        orig_check = codex_client.Watchdog.check
        triggered = {"once": False}

        def force_idle_once(watch, cancelled):
            if not triggered["once"] and watch.jid:
                triggered["once"] = True
                watch.last_activity -= 999
            return orig_check(watch, cancelled)

        with mock.patch.object(codex_client.Watchdog, "check", force_idle_once):
            jid = self.bridge.submit({"prompt": "Think deeply", "topic": "probe-active", "cwd": str(self.work), "effort": "high"})
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                job = self.store.job(jid)
                if job["status"] == "completed":
                    break
                time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertIsNone(job["abort_reason"])
        self.assertEqual(interrupts, [])
        self.assertEqual(len(probes), 1)
        self.assertIn("Deep thought finished", job["result"])

        # Case 2: thread/read returns idle -> no turn/interrupt, transitions cleanly to needs_check
        interrupts2 = []

        def handler_idle(srv, msg):
            if "method" not in msg:
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-idle"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "turn/start":
                srv.push({"id": msg["id"], "result": {"turn": {"id": "turn-idle"}}})
            elif m == "thread/read":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-idle", "status": {"type": "idle"}}}})
            elif m == "turn/interrupt":
                interrupts2.append(msg["params"])
                srv.push({"id": msg["id"], "result": {}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv.close()
        srv2 = FakeAppServer(handler_idle)
        attach_fake_client(self.bridge, srv2)
        triggered2 = {"once": False}

        def force_idle_once2(watch, cancelled):
            if not triggered2["once"] and watch.jid:
                triggered2["once"] = True
                watch.last_activity -= 999
            return orig_check(watch, cancelled)

        with mock.patch.object(codex_client.Watchdog, "check", force_idle_once2):
            jid2 = self.bridge.submit({"prompt": "Dropped turn", "topic": "probe-idle", "cwd": str(self.work)})
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                job2 = self.store.job(jid2)
                if job2["status"] == "needs_check":
                    break
                time.sleep(0.05)
        self.assertEqual(job2["status"], "needs_check")
        self.assertEqual(interrupts2, [])

    def test_p3_goal_ignores_stale_cleared_and_includes_prompt_context(self):
        seen_objectives = []
        state = {"status": "active"}

        def handler(srv, msg):
            if "method" not in msg:
                return
            m = msg["method"]
            if m == "thread/start":
                srv.push({"id": msg["id"], "result": {"thread": {"id": "thr-gfix"}, "model": "gpt-6.3-astra", "modelProvider": "openai"}})
            elif m == "thread/settings/update":
                srv.push({"id": msg["id"], "result": {}})
                # Stale cleared notification emitted before goal/set
                srv.push({"method": "thread/goal/cleared", "params": {"threadId": "thr-gfix"}})
            elif m == "thread/goal/set":
                seen_objectives.append(msg["params"]["objective"])
                srv.push({"id": msg["id"], "result": {"goal": {"status": "active"}}})
                # Replacement cleared event arrives right before Turn 1 starts
                srv.push({"method": "thread/goal/cleared", "params": {"threadId": "thr-gfix"}})
                srv.push({"method": "turn/started", "params": {"threadId": "thr-gfix", "turn": {"id": "gt1"}}})
                srv.push({"method": "item/completed", "params": {"threadId": "thr-gfix", "turnId": "gt1", "item": {"id": "m1", "type": "agentMessage", "text": "Goal actually ran", "phase": "final_answer"}}})
                state["status"] = "complete"
                srv.push({"method": "turn/completed", "params": {"threadId": "thr-gfix", "turn": {"id": "gt1", "status": "completed"}}})
            elif m == "thread/goal/get":
                srv.push({"id": msg["id"], "result": {"goal": {"status": state["status"]}}})
            elif m == "thread/unsubscribe":
                srv.push({"id": msg["id"], "result": {}})

        srv = FakeAppServer(handler)
        attach_fake_client(self.bridge, srv)
        jid = self.bridge.submit({
            "prompt": "Detailed file pointers and 8 items",
            "goal": "Short goal summary",
            "topic": "p3-stale-clear",
            "cwd": str(self.work),
            "access": "read-only",
        })
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.store.job(jid)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["goal_turns"], 1)
        self.assertIn("Goal actually ran", job["result"])
        self.assertIn("Detailed file pointers and 8 items", seen_objectives[0])

    def test_dismiss_limit_banner_persistence(self):
        res = self.bridge.action({"action": "dismiss_limit", "payload": {"job_id": "job-5h-1"}})
        self.assertTrue(res["ok"])
        panel_data = self.bridge.panel({})
        self.assertIn("job-5h-1", panel_data["dismissed_limit_jobs"])


if __name__ == "__main__":
    unittest.main()
