// Deterministic, in-memory MCP fixtures. No model or filesystem access.
export function fixture(english = false) {
  const names = english
    ? ["Retry policy review", "Queue design", "Trace format"]
    : ["重试策略审阅", "任务队列重构", "日志格式与追踪"];
  const topics = names.map((topic, i) => ({
    topic,
    session_uid: "demo-" + i,
    id: i + 1,
    cwd: "workspace/queue",
    effective_model: "gpt-6.3-astra",
    effective_effort: "high",
    pinned: true,
  }));
  const models = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1", "gpt-6-mini"].map(
    (id, i) => ({
      id,
      displayName: ["GPT-6.3 Astra", "GPT-6.2 Sol", "GPT-6.1", "GPT-6 Mini"][i],
      supportedReasoningEfforts: [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
        "persistent",
      ].slice(0, i === 0 ? 7 : 6 - i),
      defaultReasoningEffort: "medium",
    }),
  );
  const stamp = new Date();
  stamp.setHours(10, 22, 0, 0);
  const events = [],
    now = Date.now() / 1000;
  function add(job_id, type, body) {
    events.push({
      seq: events.length + 1,
      item_id: type === "prompt" ? "prompt" : "answer",
      direction: "agy_to_codex",
      type,
      author: type === "prompt" ? "Antigravity" : "Codex",
      sender_model: type==="prompt" ? "gemini-3.8-flash" : null,
      sender_effort: type==="prompt" ? "medium" : null,
      job_id,
      body,
      created: stamp.getTime() / 1000 + 60 * Math.min(2, events.length),
    });
  }
  add(
    "a",
    "prompt",
    english
      ? "Can retrying after a timeout enqueue the same job twice?"
      : "请检查队列的重试逻辑，网络超时后重新提交，会不会产生重复任务？",
  );
  if (!english) {
    add(
      "a",
      "message",
      "服务端可能已完成写入。若重试时生成新的请求标识，队列会多出一条任务。",
    );
    add("b", "prompt", "给一个最小回归测试，先不改项目代码。");
  }
  add("b", "status", english ? "Writing response" : "正在撰写");
  add(
    "b",
    "delta",
    (english
      ? "## Reuse the request ID"
      : "## 让重试复用同一个请求标识\n写入成功但回执丢失时，重试应返回原任务。") +
      '\n```Python\nkey = "review-01"\nfirst = submit(key)\nretry = submit(key)\nassert retry.id == first.id\n```\n' +
      (english ? "" : "> 再换一个标识，确认新任务仍可正常入队。"),
  );
  const jobs = ["a", "b"].map((id, i) => ({
    id,
    status: i ? "running" : "completed",
    duration_sec: 42,
    can_steer: i === 1,
    model: models[0].id,
    effort: i ? "high" : "medium",
    last_event_ts: now,
  }));
  const data = {
    topics,
    models: { models },
    jobs,
    events,
    daemon: { online: true },
    recent: [{ id: "retry", title: "Retry review", cwd: "workspace" }],
    wakeups: [],
    settings: {},
    quota: {
      observed:now,
      "5h": { used: 24, reset: now + 6128 },
      "7d": { used: 46, reset: now + 195480 },
    },
  };
  let polls = 0;
  function respond(name, { conversation_id, action, payload: p, cursor = 0 }) {
    const x = topics.find((x) => x.id === p?.conversation_id);
    if (name === "panel_poll") {
      polls++;
      const id = Number(conversation_id) || topics[0]?.id || -1;
      jobs[1].last_event_ts = Date.now() / 1000;
      return structuredClone({
        ...data,
        conversation: id,
        jobs: id === 1 ? jobs : [],
        events: id === 1 ? events.filter((e) => e.seq > cursor) : [],
        cursor: id === 1 ? events.length : 0,
      });
    }
    switch (action) {
      case "set_topic_config":
        x.effective_model = p.model || models[0].id;
        x.effective_effort = p.effort || "medium";
        x.previous_effort = p.previous_effort;
        x.pinned = !!p.model;
        return { model: x.effective_model, effort: x.effective_effort };
      case "rename_conversation":
        x.display_name = p.display_name;
        return x;
      case "delete_conversation":
        topics.splice(topics.indexOf(x), 1);
        break;
      case "refresh_models":
        return { models: models.map((m) => m.id) };
      case "preview_recovery":
        return {reason:"user_cancel",access:"read-only",model:models[0].id,effort:"high",
          matched:true,request_id:"sample",later:"unknown",partial:"示例正文",status:"cancelled"};
      case "preview_wakeup":
        return {blocked_reason:"等待重置及缓冲"};
      case "steer_job":
        add(p.job_id, "steer", p.message);
        Object.assign(events.at(-1), { author: "Antigravity", item_id: "steer-" + events.length });
        break;
      case "cancel_job":
        jobs.find((j) => j.id === p.job_id).status = "cancelled";
        break;
      case "settings":
        Object.assign(data.settings, p);
        break;
      case "reserve":
        data.wakeups.push({
          id: 1,
          resets_at: now + 6128,
          cwd: "workspace",
          status: "waiting",
          access: "read-only",
        });
        break;
      case "wake_now":
      case "cancel_wakeup":
        data.wakeups.length = 0;
        break;
    }
    return { ok: true };
  }
  return {
    data,
    add,
    respond,
    get polls() {
      return polls;
    },
    connect: async () => {},
    getHostContext: () => ({}),
    callServerTool: async ({ name, arguments: args }) => ({
      structuredContent: respond(name, args),
    }),
  };
}
