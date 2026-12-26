"""Durable bridge data. Each transaction owns its SQLite connection."""
import contextlib
import hashlib
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import uuid

from bridge_env import DATA_DIR

ROOT = Path(__file__).resolve().parent
DEFAULTS = dict(auto_detect_5h=False, buffer_seconds=90, warmup_enabled=False,
                warmup_time="09:00", warmup_prompt="你好", ac_prevent_sleep=False, quota_cache_json={})
DIRECTIONS = {"codex": "agy_to_codex", "antigravity": "codex_to_agy"}
PROMPTS = {"read-only": "继续上一轮已授权的只读分析与回复，请承接中断前进度完成剩余部分。",
           "workspace-write": "继续上一轮已规划并授权的任务，请承接中断前进度完成剩余修改并做必要验证，不要扩大任务范围。"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY,cwd TEXT COLLATE NOCASE,topic TEXT,
 codex TEXT,antigravity TEXT,UNIQUE(cwd,topic));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,request_id TEXT UNIQUE,signature TEXT,conversation INTEGER,
 direction TEXT,access TEXT,status TEXT,thread_id TEXT,turn_id TEXT,owner INTEGER,result TEXT,created REAL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,job_id TEXT,conversation INTEGER,
 direction TEXT,author TEXT,type TEXT,item_id TEXT,body TEXT,created REAL);
CREATE INDEX IF NOT EXISTS events_cursor ON events(conversation,seq);
CREATE TABLE IF NOT EXISTS wakeups(id INTEGER PRIMARY KEY,thread_id TEXT,interrupted_turn_id TEXT,cwd TEXT,
 access TEXT,prompt TEXT,resets_at INTEGER,status TEXT,check_result TEXT,owner INTEGER,updated REAL,
 UNIQUE(thread_id,interrupted_turn_id));
CREATE TABLE IF NOT EXISTS request_tombstones(digest TEXT PRIMARY KEY,expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS tombstone_expiry ON request_tombstones(expires);
CREATE TABLE IF NOT EXISTS pending_replies(token TEXT PRIMARY KEY,job_id TEXT NOT NULL,pid INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS pending_inputs(id TEXT PRIMARY KEY,job_id TEXT NOT NULL,conversation INTEGER NOT NULL,
 thread_id TEXT NOT NULL,turn_id TEXT,kind TEXT NOT NULL,is_blocking INTEGER NOT NULL,server_request_id TEXT,
 item_id TEXT,payload TEXT NOT NULL,status TEXT NOT NULL,answer TEXT,owner INTEGER NOT NULL,created REAL NOT NULL,
 updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS pending_inputs_job ON pending_inputs(job_id,status);
CREATE INDEX IF NOT EXISTS pending_inputs_conv ON pending_inputs(conversation,status);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
"""
def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

def auto_topic():
    return "task-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:10]

class Store:
    def __init__(self, root=DATA_DIR):
        self.root = Path(root)
        runtime = self.root / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        self.path = runtime / "bridge.sqlite3"
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            for table,columns in {"conversations":["codex_prefs","agy_conversation_id","display_name","session_uid"],"jobs":["meta","abort_reason","partial_reply","usage","usage_source"]}.items():
                existing={r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                for column in columns:
                    if column not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
            db.execute("UPDATE conversations SET session_uid=lower(hex(randomblob(16))) WHERE session_uid IS NULL")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS session_identity ON conversations(session_uid)")
            db.execute("DELETE FROM request_tombstones WHERE expires<=?",(time.time(),))
            job_columns={r["name"] for r in db.execute("PRAGMA table_info(jobs)")}
            for column in ("started_at","duration_sec","last_event_ts"):
                if column not in job_columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {column} REAL")
            db.execute("CREATE INDEX IF NOT EXISTS job_events ON events(job_id,seq)")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS conversation_window ON conversations(cwd,agy_conversation_id)")
            db.executemany("INSERT OR IGNORE INTO settings VALUES (?,?)",
                           [(k, packed(v)) for k,v in DEFAULTS.items()])
            if not db.execute("SELECT 1 FROM settings WHERE key='migration_v1'").fetchone():
                source = self.root / "state.json"
                if source.exists():
                    backup = runtime / "state.v1.backup.json"
                    if not backup.exists():
                        shutil.copy2(source, backup)
                    for row in json.loads(source.read_text(encoding="utf-8-sig"))["bindings"].values():
                        self.bind(db,row)
                db.execute("INSERT INTO settings VALUES ('migration_v1','true')")
    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=5000")
            with db:
                yield db
        finally:
            db.close()
    def rows(self, sql, args=()):
        with self.db() as db:
            return [dict(r) for r in db.execute(sql,args)]
    def execute(self, sql, args=()):
        with self.db() as db:
            return db.execute(sql,args).rowcount
    def get(self,key,default=None):
        rows=self.rows("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default
    def set(self,key,value):
        self.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(key,packed(value)))
    @staticmethod
    def ensure_topic(db,cwd,topic):
        # Keep a high-water mark across deletions without rebuilding a live SQLite table.
        db.execute("""INSERT OR IGNORE INTO conversations(id,cwd,topic,session_uid)
            SELECT max(coalesce((SELECT max(id) FROM conversations),0),
                       coalesce((SELECT CAST(value AS INTEGER) FROM settings WHERE key='deleted_highwater'),0))+1,
                   ?,?,lower(hex(randomblob(16)))""",(cwd,topic))
        return db.execute("SELECT id FROM conversations WHERE cwd=? AND topic=?",(cwd,topic)).fetchone()[0]

    @staticmethod
    def bind(db,row):
        col=row["direction"]
        if col not in DIRECTIONS:
            raise ValueError("invalid binding direction")
        cid=Store.ensure_topic(db,row["cwd"],row["topic"])
        db.execute(f"UPDATE conversations SET {col}=? WHERE id=?",(packed(row),cid))

    def delete_topic(self,cid,uid):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM conversations WHERE id=? AND session_uid=?",(cid,uid)).fetchone():
                raise ValueError("会话已变化，请重新打开面板")
            if db.execute("""SELECT 1 FROM jobs WHERE conversation=? AND
                    (status IS NULL OR status NOT IN ('completed','failed','cancelled'))""",(cid,)).fetchone():
                raise ValueError("有未结束或交付未知的任务，请先核对或取消")
            for row in db.execute("""SELECT p.* FROM pending_replies p JOIN jobs j ON j.id=p.job_id
                                     WHERE j.conversation=?""",(cid,)).fetchall():
                if not pid_dead(row["pid"]):
                    raise ValueError("仍有待回执任务，请待回执返回后再删除")
                db.execute("DELETE FROM pending_replies WHERE token=?",(row["token"],))
            # Match the interrupted Codex turn, never all reservations sharing a thread.
            related="""EXISTS (SELECT 1 FROM jobs j WHERE j.conversation=? AND j.direction='agy_to_codex'
                AND j.thread_id=wakeups.thread_id AND j.turn_id=wakeups.interrupted_turn_id)"""
            if db.execute("SELECT 1 FROM wakeups WHERE status IN ('dispatching','needs_check') AND "+related,(cid,)).fetchone():
                raise ValueError("预约投递中或交付未知，请先核对")
            # Retain the unique turn marker so discovery cannot recreate a cancelled reservation.
            now=time.time()
            db.execute("""UPDATE wakeups SET status='cancelled',prompt=NULL,owner=NULL,updated=?
                          WHERE status='waiting' AND """+related,(now,cid))
            db.execute("DELETE FROM request_tombstones WHERE expires<=?",(now,))
            db.executemany("INSERT OR REPLACE INTO request_tombstones VALUES (?,?)",
                ((self.digest(r[0]),now+7*86400) for r in db.execute(
                    "SELECT request_id FROM jobs WHERE conversation=? AND request_id IS NOT NULL",(cid,))))
            db.execute("""INSERT INTO settings VALUES ('deleted_highwater',?)
                ON CONFLICT(key) DO UPDATE SET value=max(CAST(value AS INTEGER),excluded.value+0)""",(str(cid),))
            db.execute("DELETE FROM pending_inputs WHERE conversation=?",(cid,))
            db.execute("DELETE FROM events WHERE conversation=?",(cid,))
            db.execute("DELETE FROM jobs WHERE conversation=?",(cid,))
            db.execute("DELETE FROM conversations WHERE id=?",(cid,))

    @staticmethod
    def digest(key):
        return hashlib.sha256(str(key).encode()).hexdigest()

    def binding(self,col,cwd,topic):
        if col not in DIRECTIONS:
            raise ValueError(col)
        rows=self.rows(f"SELECT {col} AS v FROM conversations WHERE cwd=? AND topic=?",(cwd,topic))
        return json.loads(rows[0]["v"]) if rows and rows[0]["v"] else {}
    def submit(self,direction,args,cwd,topic,access,receipt=None):
        sig=packed([direction,args,cwd,access])
        key=args.get("request_id") or str(uuid.uuid4())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            def register(jid,new):
                if receipt:
                    db.execute("INSERT INTO pending_replies VALUES (?,?,?)",(receipt,jid,os.getpid()))
                return jid,new
            if db.execute("SELECT 1 FROM request_tombstones WHERE digest=? AND expires>?",
                          (self.digest(key),time.time())).fetchone():
                raise ValueError("该 request_id 对应的会话已删除，已阻止重复投递，请核对原请求")
            old=db.execute("SELECT * FROM jobs WHERE request_id=?",(key,)).fetchone()
            if old:
                if old["signature"]!=sig:
                    raise ValueError("request_id 已用于不同参数")
                return register(old["id"],False)
            window=args.get("agy_conversation_id") if direction=="agy_to_codex" else None
            if window:
                window=str(uuid.UUID(window))
                prior=db.execute("SELECT id,topic FROM conversations WHERE cwd=? AND agy_conversation_id=?",(cwd,window)).fetchone()
                if prior and not args.get("new_session"):
                    topic=prior["topic"]
                else:
                    if prior:
                        db.execute("UPDATE conversations SET agy_conversation_id=NULL WHERE id=?",(prior["id"],))
                    conflict=db.execute("SELECT agy_conversation_id FROM conversations WHERE cwd=? AND topic=?",(cwd,topic)).fetchone()
                    if conflict and (args.get("new_session") or conflict[0]):
                        topic=topic+"-"+uuid.uuid4().hex[:10]
            cid=self.ensure_topic(db,cwd,topic)
            if window:
                db.execute("UPDATE conversations SET agy_conversation_id=? WHERE id=?",(window,cid))
            jid=str(uuid.uuid4())
            db.execute("INSERT INTO jobs(id,request_id,signature,conversation,direction,access,status,thread_id,turn_id,owner,result,created) VALUES (?,?,?,?,?,?,'queued',NULL,NULL,?,NULL,?)",
                       (jid,key,sig,cid,direction,access,os.getpid(),time.time()))
            db.execute("INSERT INTO events(job_id,conversation,direction,author,type,item_id,body,created) VALUES (?,?,?,?,?,?,?,?)",
                       (jid,cid,direction,"Antigravity" if direction=="agy_to_codex" else "Codex","prompt","prompt",args["prompt"],time.time()))
            return register(jid,True)
    def started(self,jid,tid,receipt):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT j.conversation,j.meta,c.codex,c.topic,c.cwd FROM jobs j JOIN conversations c ON c.id=j.conversation WHERE j.id=?",(jid,)).fetchone()
            meta=json.loads(row["meta"] or "{}")
            meta["receipt"]=receipt
            binding=json.loads(row["codex"] or "{}")
            if binding.get("session_id")!=tid:
                binding={"turns":0}
            binding.update(cwd=row["cwd"],topic=row["topic"],direction="codex",session_id=tid,model=meta.get("model"),effort=meta.get("effort"),baseline=meta.get("baseline",{}))
            db.execute("UPDATE conversations SET codex=? WHERE id=?",(packed(binding),row["conversation"]))
            db.execute("UPDATE jobs SET thread_id=?,meta=? WHERE id=?",(tid,packed(meta),jid))
    def wake_config(self,tid,turn):
        rows=self.rows("SELECT j.meta,c.codex_prefs FROM jobs j JOIN conversations c ON c.id=j.conversation WHERE j.thread_id=? AND j.turn_id=?",(tid,turn))
        if not rows:
            return {}
        meta=json.loads(rows[0]["meta"] or "{}")
        values=dict(meta.get("baseline",meta))
        values.update(json.loads(rows[0]["codex_prefs"] or "{}"))
        cfg={k:values[k] for k in ("model","effort") if values.get(k)}
        if meta.get("collaboration_mode")=="plan":
            cfg["collaboration_mode"]="plan"
        if meta.get("goal"):
            cfg["goal"]=meta["goal"]
        if meta.get("goal_budget"):
            cfg["goal_budget"]=meta["goal_budget"]
        if meta.get("enable_consult") is False:
            cfg["enable_consult"]=False
        return cfg
    def update_meta(self,jid,**patch):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT meta FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row:
                return {}
            meta=json.loads(row["meta"] or "{}")
            meta.update(patch)
            db.execute("UPDATE jobs SET meta=? WHERE id=?",(packed(meta),jid))
            return meta
    def add_pending_input(self,jid,thread_id,turn_id,kind,is_blocking,server_request_id,item_id,payload):
        now=time.time()
        iid="inp-"+uuid.uuid4().hex[:12]
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT conversation,owner FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row:
                raise ValueError("未知 job_id")
            db.execute("""INSERT INTO pending_inputs(id,job_id,conversation,thread_id,turn_id,kind,is_blocking,
                server_request_id,item_id,payload,status,answer,owner,created,updated)
                VALUES (?,?,?,?,?,?,?,?,?,?,'pending',NULL,?,?,?)""",
                (iid,jid,row["conversation"],thread_id,turn_id,kind,1 if is_blocking else 0,
                 packed(server_request_id) if server_request_id is not None else None,
                 item_id or "",packed(payload),row["owner"],now,now))
        return iid
    @staticmethod
    def _decode_input(row):
        item=dict(row)
        item["is_blocking"]=bool(item["is_blocking"])
        item["payload"]=json.loads(item["payload"] or "{}")
        if item.get("server_request_id") is not None:
            item["server_request_id"]=json.loads(item["server_request_id"])
        if item.get("answer") is not None:
            item["answer"]=json.loads(item["answer"])
        item["can_reply"]=bool(item["status"]=="pending" and item["owner"]==os.getpid())
        return item
    def get_pending_input(self,input_id):
        rows=self.rows("SELECT * FROM pending_inputs WHERE id=?",(input_id,))
        return self._decode_input(rows[0]) if rows else None
    def active_pending_inputs(self,jid=None,conversation=None):
        if jid is not None:
            rows=self.rows("""SELECT * FROM pending_inputs WHERE job_id=? AND status='pending'
                ORDER BY is_blocking DESC,created ASC""",(jid,))
        elif conversation is not None:
            rows=self.rows("""SELECT * FROM pending_inputs WHERE conversation=? AND status='pending'
                ORDER BY is_blocking DESC,created ASC""",(conversation,))
        else:
            rows=self.rows("SELECT * FROM pending_inputs WHERE status='pending' ORDER BY created ASC")
        return [self._decode_input(r) for r in rows]
    def finish_pending_input(self,input_id,status,answer=None):
        now=time.time()
        return bool(self.execute("""UPDATE pending_inputs SET status=?,answer=?,updated=?
            WHERE id=? AND status='pending'""",
            (status,packed(answer) if answer is not None else None,now,input_id)))
    def resolve_server_request(self,thread_id,request_id):
        raw=packed(request_id)
        now=time.time()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if thread_id:
                rows=db.execute("""SELECT id,job_id FROM pending_inputs
                    WHERE thread_id=? AND server_request_id=? AND status='pending'""",(thread_id,raw)).fetchall()
            else:
                rows=db.execute("""SELECT id,job_id FROM pending_inputs
                    WHERE server_request_id=? AND status='pending'""",(raw,)).fetchall()
            for r in rows:
                db.execute("UPDATE pending_inputs SET status='resolved',updated=? WHERE id=?",(now,r["id"]))
            return [(r["id"],r["job_id"]) for r in rows]
    def expire_job_inputs(self,jid,status="expired",kinds=None):
        now=time.time()
        if kinds:
            marks=",".join("?" for _ in kinds)
            return self.execute(f"UPDATE pending_inputs SET status=?,updated=? WHERE job_id=? AND status='pending' AND kind IN ({marks})",
                                (status,now,jid,*kinds))
        return self.execute("UPDATE pending_inputs SET status=?,updated=? WHERE job_id=? AND status='pending'",
                            (status,now,jid))
    def record_input_reply(self,jid,author,text,ts):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE jobs SET last_event_ts=max(coalesce(last_event_ts,0),?) WHERE id=?",(ts,jid))
            db.execute("""INSERT INTO events(job_id,conversation,direction,author,type,item_id,body,created)
                SELECT id,conversation,direction,?,'input_reply',?,?,? FROM jobs WHERE id=?""",
                (author,uuid.uuid4().hex,text,ts,jid))
    def job(self,jid):
        rows=self.rows("""SELECT j.id AS job_id,j.status,j.thread_id,j.turn_id,j.result,c.topic,c.cwd,j.access,
                        j.abort_reason,j.partial_reply,j.usage,j.usage_source,j.started_at,j.last_event_ts,
                        coalesce(j.duration_sec,? - j.started_at) duration_sec,
                        json_extract(j.meta,'$.model') model,json_extract(j.meta,'$.effort') effort,
                        json_extract(j.meta,'$.collaboration_mode') collaboration_mode,
                        json_extract(j.meta,'$.goal') goal,
                        json_extract(j.meta,'$.goal_status') goal_status,
                        json_extract(j.meta,'$.goal_budget') goal_budget,
                        json_extract(j.meta,'$.goal_turns') goal_turns,
                        coalesce((SELECT max(seq) FROM events WHERE job_id=j.id),0) cursor
                        FROM jobs j JOIN conversations c ON c.id=j.conversation WHERE j.id=?""",(time.time(),jid))
        if not rows:
            raise ValueError("未知 job_id")
        job=rows[0]
        job["usage"]=json.loads(job["usage"] or "{}")
        inputs=self.active_pending_inputs(jid=jid)
        job["pending_input"]=inputs[0] if inputs else None
        return job

    def panel_events(self,cid,cursor):
        # Coalesce stream fragments so long histories do not replay at polling speed.
        merged={}
        with self.db() as db:
            for row in db.execute("""SELECT e.*,json_extract(j.meta,'$.model') model,
                    json_extract(j.meta,'$.effort') effort FROM events e
                    LEFT JOIN jobs j ON j.id=e.job_id
                    WHERE e.conversation=? AND e.seq>? ORDER BY e.seq""",(cid,cursor)):
                key=(row["job_id"],"text" if row["type"] in ("delta","message") else row["type"],row["item_id"])
                if row["type"]=="delta" and key in merged:
                    merged[key]["body"]+=row["body"]
                    merged[key]["seq"]=row["seq"]
                else:
                    merged[key]=dict(row)
        # The last updated item may have been inserted first.
        return list(merged.values())

    def partial(self,jid):
        parts={}
        for e in self.rows("""SELECT type,item_id,body FROM events WHERE job_id=?
                              AND type IN ('delta','message') ORDER BY seq""",(jid,)):
            item=e["item_id"]
            if e["type"]=="message":
                parts[item]=[e["body"]]
            else:
                parts.setdefault(item,[]).append(e["body"])
        return "\n\n".join("".join(chunks) for chunks in parts.values())

    def record_steer(self,jid,text,ts):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE jobs SET last_event_ts=max(coalesce(last_event_ts,0),?) WHERE id=?",(ts,jid))
            db.execute("""INSERT INTO events(job_id,conversation,direction,author,type,item_id,body,created)
                SELECT id,conversation,direction,'Antigravity','steer',?,?,? FROM jobs WHERE id=?""",
                (uuid.uuid4().hex,text,ts,jid))

    def event(self,jid,kind,body,item=""):
        self.execute("""INSERT INTO events(job_id,conversation,direction,author,type,item_id,body,created)
            SELECT id,conversation,direction,CASE direction WHEN 'agy_to_codex' THEN 'Codex' ELSE 'Antigravity' END,
            ?,?,?,? FROM jobs WHERE id=?""",(kind,item,body,time.time(),jid))
    def reserve(self,tid,turn,cwd,access,reset,owner=None):
        self.execute("""INSERT OR IGNORE INTO wakeups(thread_id,interrupted_turn_id,cwd,access,prompt,resets_at,
            status,check_result,owner,updated) VALUES (?,?,?,?,?,?,'waiting','unknown',?,?)""",
            (tid,turn,cwd,access,PROMPTS[access],reset,owner,time.time()))
    @contextlib.contextmanager
    def lease(self,key,timeout=120):
        token=uuid.uuid4().hex
        deadline=time.monotonic()+timeout
        name="lease/"+key
        def record():
            return packed(dict(owner_id=token,pid=os.getpid(),heartbeat=time.time()))
        while not self.execute("INSERT OR IGNORE INTO settings VALUES (?,?)",(name,record())):
            old=self.get(name,{})
            if old and pid_dead(old["pid"]):
                self.execute("DELETE FROM settings WHERE key=? AND value=?",(name,packed(old)))
                continue
            if time.monotonic()>=deadline:
                raise TimeoutError("资源由其他任务持有")
            time.sleep(.2)
        stop=threading.Event()
        def beat():
            while not stop.wait(10):
                self.execute("UPDATE settings SET value=? WHERE key=? AND json_extract(value,'$.owner_id')=?",(record(),name,token))
        worker=threading.Thread(target=beat,daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
            self.execute("DELETE FROM settings WHERE key=? AND json_extract(value,'$.owner_id')=?",(name,token))

def pid_dead(pid):
    import ctypes
    if os.name=="nt":
        k=ctypes.WinDLL("kernel32",use_last_error=True)
        k.OpenProcess.restype=ctypes.c_void_p
        handle=k.OpenProcess(0x100000,False,pid)
        if not handle:
            return ctypes.get_last_error()==87
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(handle),0)==0
        finally:
            k.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid,0)
    except ProcessLookupError:
        return True
    return False
