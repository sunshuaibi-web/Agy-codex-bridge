import {
  ic,
  logo,
  agent,
  bars,
  ring,
  wave,
  levels,
  span,
  div,
  btn,
  copyBtn,
} from "./core.js";
import {
  autoUpdate,
  computePosition,
  shift,
  flip,
  offset,
  size,
} from "@floating-ui/dom";
export function mount(
  app,
  applyDocumentTheme = () => {},
  applyHostStyleVariables = () => {},
  english = false,
) {
  const root = document.querySelector(".panel");
  const $ = (id) => root.querySelector("#" + id);
  const t = (zh, en) => (english ? en : zh);
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };

  let active, popup, dispose;
  function notify(message) {
    const stack = $("feedback");
    if (!message) {
      stack.replaceChildren();
      return;
    }
    if ([...stack.children].some((x) => x.dataset.message === message)) return;
    const box = div(
      "toast",
      ic(
        /失败|错误|异常|error/i.test(message) ? "Activity" : "CircleCheck",
        19,
      ),
      div("", String(message)),
      btn("plain", "Close", () => box.remove(), ic("X", 14)),
    );
    box.dataset.message = message;
    stack.prepend(box);
    if (stack.childElementCount > 2) stack.lastChild.remove();
    let clock,
      start,
      left = 4800;
    function resume() {
      start = performance.now();
      clock = setTimeout(() => box.remove(), left);
    }
    box.onpointerenter = () => {
      clearTimeout(clock);
      left -= performance.now() - start;
    };
    box.onpointerleave = resume;
    resume();
  }
  root.querySelector(".top").prepend(logo(24));
  $("health").prepend(el("i"));
  for (const [id, key, label] of [
    ["refresh", "RefreshCw", "刷新额度"],
    ["renameTopic", "Pencil", "改名"],
    ["manage", "SlidersHorizontal", "主题与模型设置"],
    ["applyConfig", "Check", "应用到下轮"],
  ]) {
    const b = $(id);
    b.append(ic(key, 16));
    b.title = label;
    b.setAttribute("aria-label", label);
  }
  $("chatTab").prepend(ic("MessagesSquare"));
  $("wakeTab").prepend(ic("Activity"));
  $("collapseAll").before(span("hair"));
  root.querySelector(".tabs").onkeydown = (e) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const wake =
      e.key === "End" || (e.key !== "Home" && e.target.id === "chatTab");
    tab(wake, true);
    $(wake ? "wakeTab" : "chatTab").focus();
  };
  function options(anchor, items, selected) {
    const id = anchor.id;
    anchor.items = items;
    const next = items.some(([v]) => v === selected)
      ? selected
      : id === "recent"
        ? ""
        : selected;
    anchor.disabled = !items.length || !items[0][0] || items[0][0] === "-1";
    if (
      anchor.value === next &&
      anchor.lastItems === JSON.stringify(items) &&
      anchor.childElementCount
    )
      return;
    anchor.value = next || "";
    anchor.lastItems = JSON.stringify(items);
    const text =
      id === "topic"
        ? snapshot.topics.find((x) => String(x.id) === next)
        : null;
    const caption = text
      ? text.display_name || text.topic
      : id === "recent"
        ? items.find((x) => x[0] === next)?.[1] ?? t("请重新选择会话", "Select a thread")
        : next || items[0]?.[1] || "默认";
    anchor.replaceChildren(
      id === "effort"
        ? bars(next)
        : ic(
            id === "model" ? "Box" : id === "recent" ? "Clock3" : "Folder",
            16,
          ),
      span("clip", caption || "默认"),
      ic(id === "model" ? "ChevronsUpDown" : "ChevronDown", 14),
    );
  }
  function close(restore = false) {
    if (!popup) return;
    dispose?.();
    popup.remove();
    popup = null;
    const a = active;
    active = null;
    a.setAttribute("aria-expanded", "false");
    if (restore) a.focus({ preventScroll: true });
  }
  document.addEventListener("pointerdown", (e) => {
    if (popup && !popup.contains(e.target) && !active.contains(e.target))
      close();
  });
  for (const id of ["topic", "recent", "model", "effort", "manage"]) {
    const b = $(id);
    b.onclick = () => pop(id, b);
    b.setAttribute("aria-haspopup", "dialog");
    b.onkeydown = (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        pop(id, b);
      }
    };
  }
  function pop(type, anchor) {
    if (active === anchor && type !== "confirm") {
      close(true);
      return;
    }
    close();
    active = anchor;
    anchor.setAttribute("aria-expanded", "true");
    const menu = (popup = div("menu " + type + "-menu"));
    menu.setAttribute("role", "dialog");
    menu.setAttribute("aria-label", type);
    function choose(id, finish = true) {
      if (!anchor.items.some(([key]) => key === id)) {
        close(true);
        notify(t("列表已更新，请重新选择。", "List updated. Please choose again."));
        return;
      }
      if (finish) close(true);
      options(anchor, anchor.items, id);
      anchor.onchange?.({ target: anchor });
    }
    if (type === "effort") {
      let v = anchor.value;
      const label = el("b", v);
      menu.append(
        div("efforttitle", ic("Cpu"), t("思考强度", "Reasoning effort"), label),
      );
      const track = div("track"),
        slots = div("slots");
      slots.setAttribute("role", "radiogroup");
      function draw() {
        label.textContent = v;
        track.style.setProperty("--pos", levels.indexOf(v));
        Array.from(slots.children).forEach((e, i) => {
          e.setAttribute("aria-checked", levels[i] === v);
          e.classList.toggle("filled", i <= levels.indexOf(v));
          e.tabIndex = levels[i] === v ? 0 : -1;
        });
      }
      levels.forEach((l, i) => {
        const b = btn(
          "step",
          l,
          () => {
            v = l;
            draw();
            choose(l, false);
          },
          bars(l),
          span("", l),
        );
        b.setAttribute("role", "radio");
        b.disabled = !anchor.items.some((x) => x[0] === l);
        slots.append(b);
      });
      track.append(span("stepthumb"), slots);
      draw();
      const done = btn(
        "done",
        t("完成", "Done"),
        () => close(true),
        t("完成", "Done"),
      );
      menu.append(
        track,
        div(
          "effortfoot",
          span("", t("仅影响下一轮 · 需应用", "Next turn · Apply to save")),
          done,
        ),
      );
    } else if (type === "manage") {
      for (const [id, key] of [
        ["autoConfig", "RotateCcw"],
        ["refreshModels", "RefreshCw"],
        ["delTopic", "Trash2"],
      ]) {
        const target = $(id);
        const b = btn(
          "opt",
          target.textContent,
          () => {
            if (id === "delTopic") pop("confirm", anchor);
            else {
              close(true);
              target.click();
            }
          },
          ic(key),
          target.textContent,
        );
        b.disabled = target.disabled;
        menu.append(b);
      }
    } else if (type === "confirm") {
      menu.append(
        div("question", "删除该面板记录与线程绑定？原生对话历史将保留。"),
        btn("opt", "取消", () => close(true), "取消"),
        btn(
          "opt danger",
          "确认删除",
          () => {
            close(true);
            $("delTopic").click();
          },
          ic("Trash2"),
          "确认删除",
        ),
      );
    } else {
      const mod = type === "model",
        recent = type === "recent";
      const filter = el("input");
      filter.placeholder = mod
        ? t("搜索模型", "Search models")
        : t("搜索主题", "Search topics");
      const group = div("choices");
      group.setAttribute("role", "listbox");
      filter.setAttribute("aria-label", filter.placeholder);
      menu.append(div("finder", ic("Search"), filter, el("kbd", "Esc")), group);
      const rows = mod ? snapshot.models.models : recent ? snapshot.recent : snapshot.topics;
      const byId = new Map(rows.map((row) => [String(row.id), row]));
      anchor.items.forEach(([id, title]) => {
        const x = byId.get(String(id));
        if (!x) return;
        const name = mod
          ? title
          : x.display_name || x.topic || x.title || "未命名会话";
        const detail = mod
          ? id
          : recent
            ? x.cwd
            : shortCwd(x.cwd) + " / " + (x.effective_model || "默认");
        const hint = mod
          ? x.supportedReasoningEfforts.length + t(" 档", " levels")
          : x.effective_effort || "";
        const selected = anchor.value === id;
        const b = btn(
          "opt",
          title,
          () => choose(id),
          span("sloticon", ic(mod ? "Box" : "Folder")),
          div("opttext", el("b", name), el("small", detail)),
          span("hint", hint),
          selected ? ic("Check", 15) : span("spacer"),
        );
        b.setAttribute("role", "option");
        b.setAttribute("aria-selected", selected);
        group.append(b);
      });
      filter.oninput = () => {
        for (const b of group.children)
          b.hidden = !b.textContent
            .toLowerCase()
            .includes(filter.value.toLowerCase());
      };
    }
    root.append(menu);
    // The host can resize its sidebar without closing the menu.
    menu.style.maxWidth = "calc(100% - 24px)";
    menu.style.width = (type === "manage" ? 175 : type === "effort" ? 370 : 336) + "px";
    const position = async () => {
      const bound = { padding: 10, boundary: root };
      const p = await computePosition(anchor, menu, {
        placement: ["effort", "manage", "confirm"].includes(type)
          ? "bottom-end"
          : "bottom-start",
        middleware: [
          offset(7),
          flip(bound),
          shift(bound),
          size({
            ...bound,
            apply: ({ availableHeight }) =>
              (menu.style.maxHeight = Math.max(0, availableHeight) + "px"),
          }),
        ],
      });
      if (popup !== menu) return;
      menu.style.left = p.x + "px";
      menu.style.top = p.y + "px";
      menu.style.transformOrigin = p.placement.startsWith("top")
        ? "bottom"
        : "top";
      if (!menu.classList.contains("shown")) {
        menu.classList.add("shown");
        menu
          .querySelector(
            "input,[aria-checked=true],button.opt:enabled,button.done",
          )
          ?.focus({ preventScroll: true });
      }
    };
    dispose = autoUpdate(anchor, menu, position);
    menu.onkeydown = (e) => {
      if (e.isComposing) return;
      if (e.key === "Escape" || e.key === "Tab") {
        if (e.key === "Escape") e.preventDefault();
        close(true);
        return;
      }
      const opts = [...menu.querySelectorAll(".opt,.step")].filter(
        (x) => !x.disabled && !x.hidden,
      );
      const j = opts.indexOf(e.target);
      if (j < 0 && e.key === "Enter" && e.target.tagName === "INPUT")
        opts[0]?.click();
      if (j < 0 && !["ArrowUp", "ArrowDown"].includes(e.key)) return;
      const next = {
        ArrowLeft: j - 1,
        ArrowUp: j < 0 ? -1 : j - 1,
        ArrowDown: j + 1,
        ArrowRight: j + 1,
        Home: 0,
        End: opts.length - 1,
      }[e.key];
      if (next !== undefined && opts.length) {
        e.preventDefault();
        const opt = opts[(next + opts.length) % opts.length];
        opt.focus();
        if (type === "effort") opt.click();
      }
    };
  }

  let topic = "",
    cursor = 0,
    generation = 0,
    force = false,
    busy = false,
    snapshot = null,
    userChoseTab = false;
  let windowId = "",
    lastActiveJobId = "",
    manualPicked = false;

  const bubbles = new Map();
  const jobPhases = new Map();
  const limitFailedJobs = new Set();

  const labels = {
    waiting: "待重置",
    dispatching: "投递中",
    queued: "已排队",
    running: "运行中",
    completed: "已完成",
    failed: "失败",
    needs_check: "待核对",
    cancelled: "已取消",
    stopping: "正在停止",
    superseded: "已有后续轮次",
  };

  function theme(context) {
    const root = document.documentElement;
    root.classList.add("theme-change");
    requestAnimationFrame(() =>
      requestAnimationFrame(() => root.classList.remove("theme-change")),
    );
    if (context?.theme) {
      applyDocumentTheme(context.theme);
      root.style.colorScheme = context.theme;
      root.dataset.theme = context.theme;
    }
    if (context?.styles?.variables)
      applyHostStyleVariables(context.styles.variables);
  }

  function tab(wake, manual = false) {
    if (manual) userChoseTab = true;
    close();
    root.querySelector(".tabs").classList.toggle("second", wake);
    $("chatTab").tabIndex = wake ? -1 : 0;
    $("wakeTab").tabIndex = wake ? 0 : -1;
    $("chat").hidden = wake;
    $("wake").hidden = !wake;
    $("chatTab").setAttribute("aria-selected", String(!wake));
    $("wakeTab").setAttribute("aria-selected", String(wake));
  }

  async function call(name, args) {
    const result = await app.callServerTool({ name, arguments: args });
    if (result.isError) throw Error(result.content?.[0]?.text || "请求失败");
    return result.structuredContent || JSON.parse(result.content[0].text);
  }

  function button(text, callback, cls = "") {
    const b = el("button", text, cls);
    b.onclick = callback;
    return b;
  }

  async function action(name, payload = {}) {
    if (busy) return;
    busy = true;
    try {
      const r = await call("panel_action", { action: name, payload });
      notify(
        {
          skipped: "当前已有活跃 5h 窗口或额度未知，已自动跳过",
          already_checked: "今日已检查过预热",
          completed: "预热已完成",
          failed: "预热执行失败",
        }[r.status] || "已更新",
      );
      if (name !== "settings") force = true;
    } catch (e) {
      notify(e.message);
    } finally {
      busy = false;
    }
  }

  let draft = false,
    saving = false;
  function renderConfig(data) {
    const list = data.models?.models || [];
    const current = data.topics.find((t) => String(t.id) === topic);
    const editing = draft || ["model", "effort"].includes(active?.id);
    options(
      $("model"),
      list.length
        ? list.map((m) => [m.id, m.displayName || m.id])
        : [["", "加载模型目录…"]],
      editing ? $("model").value : list.length ? current?.effective_model : "",
    );
    if (!editing) renderEffort(current?.effective_effort);
    const target = list.find((x) => x.id === $("model").value);
    const dirty =
      draft &&
      (current?.effective_model !== $("model").value ||
        current?.effective_effort !== $("effort").value);
    if (editing) {
      $("effort").items = (target?.supportedReasoningEfforts || []).map((x) => [x, x]);
    }
    if (!dirty && current) draft = false;
    $("applyConfig").disabled =
      saving ||
      !topic ||
      !dirty ||
      !target?.supportedReasoningEfforts.includes($("effort").value);
    $("applyConfig").classList.toggle("dirty", !$("applyConfig").disabled);
    $("model").disabled = saving || !topic || !list.length;
    $("effort").disabled = $("model").disabled || !target;
    $("autoConfig").disabled = saving || !current?.pinned;
  }
  function renderEffort(preferred) {
    const model = snapshot?.models?.models?.find(
      (m) => m.id === $("model").value,
    );
    const efforts = model?.supportedReasoningEfforts || [];
    options(
      $("effort"),
      efforts.map((x) => [x, x]),
      efforts.includes(preferred) ? preferred : model?.defaultReasoningEffort,
    );
  }
  $("model").onchange = () => {
    draft = true;
    renderEffort($("effort").value);
    renderConfig(snapshot);
  };
  $("effort").onchange = () => {
    draft = true;
    renderConfig(snapshot);
  };
  async function saveConfig(auto) {
    if (saving || !topic) return;
    const gen = generation;
    const previous = snapshot.topics.find(
      (t) => String(t.id) === topic,
    )?.effective_model;
    const payload = { conversation_id: Number(topic) };
    if (!auto)
      Object.assign(payload, {
        model: $("model").value,
        effort: $("effort").value,
      });
    saving = true;
    renderConfig(snapshot);
    try {
      const result = await call("panel_action", {
        action: "set_topic_config",
        payload,
      });
      if (gen !== generation) return;
      generation++;
      draft = false;
      const current = snapshot.topics.find((x) => String(x.id) === topic);
      if (current)
        Object.assign(current, {
          effective_model: result.model,
          effective_effort: result.effort,
          pinned: !auto,
        });
      notify(
        english
          ? "Saved for next turn. No request sent."
          : `已保存，下轮使用 ${result.model || "默认"} · ${result.effort || "默认"}。本次设置未发起模型调用。` +
              (previous && result.model && previous !== result.model
                ? "下轮可能增加未缓存输入。"
                : ""),
      );
    } catch (e) {
      if (gen === generation) notify(e.message);
    } finally {
      saving = false;
      if (String(snapshot.conversation) === topic) renderConfig(snapshot);
    }
  }
  $("applyConfig").onclick = () => saveConfig(false);
  $("autoConfig").onclick = () => saveConfig(true);
  $("refreshModels").onclick = async () => {
    if (saving || !snapshot) return;
    saving = true;
    const gen = generation;
    $("refreshModels").disabled = true;
    notify("正在同步最新 Codex 模型目录…");
    try {
      const payload = topic ? { conversation_id: Number(topic) } : {};
      const r = await call("panel_action", {
        action: "refresh_models",
        payload,
      });
      if (gen !== generation) return;
      const names = r.models || [];
      notify(
        names.length
          ? `已同步最新模型目录（共 ${names.length} 个，最新：${names[0]}）`
          : "未获取到可用模型",
      );
    } catch (e) {
      if (gen === generation) notify(e.message);
    } finally {
      saving = false;
      if (String(snapshot.conversation) === topic) renderConfig(snapshot);
      $("refreshModels").disabled = false;
    }
  };

  function quota() {
    if (!snapshot) return;
    for (const [index, key] of ["5h", "7d"].entries()) {
      const w = snapshot.quota?.[key],
        remain = Number.isFinite(w?.used)
          ? Math.max(0, Math.min(100, Math.round(100 - w.used)))
          : null;
      let block = $("quota").children[index];
      if (!block) {
        block = div(
          "gauge " + (index ? "blue" : "mint"),
          ring(0),
          div(
            "numbers",
            div("line", span("", key + t(" 额度", " quota")), el("b")),
            el("small"),
          ),
        );
        $("quota").append(block);
      }
      block
        .querySelector("circle:nth-child(2)")
        .setAttribute("stroke-dasharray", (remain || 0) + " 100");
      block.querySelector("b").textContent =
        remain === null ? "—" : remain + "%";
      const seconds = Math.max(
        0,
        Math.ceil((w?.reset || 0) - Date.now() / 1000),
      );
      const pad = (n) => String(Math.floor(n)).padStart(2, "0");
      const clock =
        pad((seconds % 86400) / 3600) + ":" + pad((seconds % 3600) / 60);
      block.querySelector("small").textContent =
        !index && w?.used === 0 && (!w.reset || seconds >= 17880)
          ? t("当前空闲", "Idle")
          : w?.reset
            ? t("重置 · ", "Reset · ") +
              (seconds >= 86400
                ? Math.floor(seconds / 86400) + "d " + clock
                : clock + ":" + pad(seconds % 60))
            : t("重置时间未知", "Reset unknown");
      block.title = w?.reset ? new Date(w.reset * 1000).toLocaleString() : "";
    }
    $("qerr").hidden = !snapshot.quota_error;
    $("qerr").textContent = snapshot.quota_error || "";
  }

  function shortCwd(cwd) {
    if (!cwd) return "";
    const parts = String(cwd)
      .replace(/[\\/]+$/, "")
      .split(/[\\/]/)
      .filter(Boolean);
    return parts[parts.length - 1] || cwd;
  }

  function closeRename() {
    $("renameRow").hidden = true;
    $("renameInput").value = "";
  }

  function switchTopic(nextId, isManual = false) {
    const next = nextId != null && Number(nextId) >= 0 ? String(nextId) : "";
    if (next === topic) {
      if (isManual) manualPicked = true;
      return;
    }
    $("model").disabled =
      $("effort").disabled =
      $("renameTopic").disabled =
      $("manage").disabled =
        true;
    topic = next;
    $("feedback").replaceChildren();
    $("topic").disabled = true;
    if (isManual) manualPicked = true;
    draft = false;
    closeRename();
    $("applyConfig").disabled = $("autoConfig").disabled = true;
    generation++;
    cursor = 0;
    resetTopicView();
  }

  function resetTopicView() {
    close();
    bubbles.clear();
    jobPhases.clear();
    limitFailedJobs.clear();
    $("messageCount").textContent = "0 条消息";
    $("messages").replaceChildren();
    $("active").replaceChildren();
  }

  function previewText(text) {
    return text
      .slice(0, 1000)
      .replace(
        /^```[^\n]*|^[ \t]*#{1,6}\s+|^[ \t]*[>*+-]\s+|^[ \t:|-]{3,}$/gm,
        " ",
      )
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/<\/?[A-Za-z][^>\n]*>/g, "")
      .replace(/\*\*|__|`+|\|/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function inline(node, text) {
    // Only these two inline formats produce elements. Raw HTML stays text.
    let offset = 0;
    for (const m of text.matchAll(/`([^`\n]+)`|\*\*([^*\n]+)\*\*/g)) {
      node.append(
        text.slice(offset, m.index),
        el(m[1] ? "code" : "strong", m[1] ?? m[2]),
      );
      offset = m.index + m[0].length;
    }
    node.append(text.slice(offset));
    return node;
  }

  function codeBlock(language, source) {
    const box = el("div", null, "code");
    const head = div("code-head lang", ic("CodeXml", 14));
    let timer;
    const swap = el("span", null, "swap"),
      label = el("span", t("复制", "Copy"));
    swap.append(ic("Copy", 14), ic("Check", 14));
    label.setAttribute("aria-live", "polite");
    const copy = button("", async () => {
      let ok = false;
      try {
        copy.classList.add("copying");
        await navigator.clipboard.writeText(source);
        ok = true;
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        try {
          ok = document.execCommand("copy");
        } catch {}
        if (ok) selection.removeAllRanges();
      }
      copy.classList.remove("copying");
      copy.classList.toggle("copied", ok);
      label.textContent = ok ? t("已复制", "Copied") : "已选中，请复制";
      clearTimeout(timer);
      timer = setTimeout(() => {
        copy.classList.remove("copied");
        label.textContent = t("复制", "Copy");
      }, 1800);
    });
    copy.className = "copy";
    copy.append(swap, label);
    head.append(el("span", language || "代码"), copy);
    const code = el("code");
    for (const token of source.split(
      /("(?:[^"\\\n]|\\.)*"|'[^'\n]*'|\b(?:if|return|for|class|let|const|def|import|assert|function|from|async|await|true|false)\b|\b\w+(?=\())/g,
    )) {
      if (token)
        code.append(
          span(
            /^["']/.test(token)
              ? "string"
              : /^(if|return|for|class|let|const|def|import|assert|function|from|async|await|true|false)$/.test(
                    token,
                  )
                ? "kw"
                : /^\w+$/.test(token)
                  ? "fn"
                  : "",
            token,
          ),
        );
    }
    const pre = el("pre");
    pre.append(code);
    box.append(head, pre);
    return box;
  }

  function cells(line) {
    return line
      .trim()
      .replace(/^\||\|$/g, "")
      .split(/(?<!\\)\|/)
      .map((x) => x.trim().replace(/\\\|/g, "|"));
  }

  function renderMarkdown(node, text) {
    const fragment = document.createDocumentFragment();
    const lines = text.replace(/\r\n?/g, "\n").split("\n");
    let list = null;
    let paragraph = [];
    function flush() {
      if (paragraph.length)
        fragment.append(inline(el("p"), paragraph.join("\n")));
      paragraph = [];
    }
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const bullet = line.match(/^\s*([-*+]|\d+\.)\s+(.+)/);
      if (bullet) {
        flush();
        const tag = bullet[1].endsWith(".") ? "ol" : "ul";
        if (list?.localName !== tag) {
          list = el(tag);
          if (tag === "ol") list.start = parseInt(bullet[1], 10);
          fragment.append(list);
        }
        list.append(inline(el("li"), bullet[2]));
        continue;
      }
      list = null;
      const heading = line.match(/^(#{1,6})\s+(.+)/);
      if (!line.trim() || /^\s*---+\s*$/.test(line)) {
        flush();
      } else if (line.trimStart().startsWith("```")) {
        flush();
        const code = [];
        while (++i < lines.length && !lines[i].trimStart().startsWith("```"))
          code.push(lines[i]);
        fragment.append(
          codeBlock(line.trim().slice(3).trim(), code.join("\n")),
        );
      } else if (heading) {
        flush();
        fragment.append(
          inline(el("h" + Math.min(4, heading[1].length + 1)), heading[2]),
        );
      } else if (/^>\s?/.test(line)) {
        flush();
        fragment.append(inline(el("blockquote"), line.replace(/^>\s?/, "")));
      } else if (
        line.includes("|") &&
        lines[i + 1]?.includes("|") &&
        cells(lines[i + 1]).every((x) => /^:?-{3,}:?$/.test(x))
      ) {
        flush();
        const wrap = el("div", null, "table-wrap");
        const table = el("table");
        function row(parent, tag, raw) {
          const tr = el("tr");
          for (const value of cells(raw)) tr.append(inline(el(tag), value));
          parent.append(tr);
        }
        const head = el("thead"),
          body = el("tbody");
        row(head, "th", line);
        i++;
        while (lines[i + 1]?.includes("|")) row(body, "td", lines[++i]);
        table.append(head, body);
        wrap.append(table);
        fragment.append(wrap);
      } else {
        paragraph.push(line);
      }
    }
    flush();
    // Keep completed blocks and the clipboard control of an unfinished fence.
    let index = 0;
    for (const fresh of [...fragment.children]) {
      const old = node.children[index++];
      if (!old) {
        node.append(fresh);
        continue;
      }
      if (old.isEqualNode(fresh)) {
        old.refreshAfterCopy = false;
        continue;
      }
      if (
        old.matches(".code") &&
        fresh.matches(".code") &&
        old.querySelector("pre").textContent ===
          fresh.querySelector("pre").textContent &&
        old.querySelector(".lang>span").textContent ===
          fresh.querySelector(".lang>span").textContent
      )
        continue;
      if (old.querySelector(".copying,.copied")) {
        old.refreshAfterCopy = true;
        continue;
      }
      old.replaceWith(fresh);
    }
    while (node.children.length > index) node.lastChild.remove();
  }

  function updateCard(card, job) {
    const live = job?.status === "running" && card.kind === "delta";
    const signature = JSON.stringify([
      live,
      job?.model,
      job?.effort,
      card.manual,
    ]);
    if (!card.dirty && card.signature === signature && !card.deferred) return;
    card.signature = signature;
    const selection = getSelection();
    const reading =
      !selection.isCollapsed && selection.containsNode(card.node, true);
    const copying = !!card.node.querySelector(".copying,.copied");
    card.deferred = reading || copying;
    const open =
      card.manual ??
      (live || ((reading || copying) && card.node.classList.contains("open")));
    const model = job?.model || card.model || "未知";
    const effort = job?.effort || card.effort;
    const label =
      model +
      (effort
        ? " · " + effort
        : card.direction === "agy_to_codex"
          ? " · 未知"
          : "");
    if (card.tag.title !== label) {
      card.tag.textContent = label.replace(/^gpt-\d+(?:\.\d+)?-/, "");
      card.tag.dataset.level = effort || "";
      card.tag.title = label;
      card.full.textContent = label;
    }
    card.node.classList.toggle("live", live);
    if (!live) card.node.classList.remove("hot");
    card.node.classList.toggle("open", open);
    card.toggle.setAttribute("aria-expanded", String(open));
    card.fold.inert = !open;
    card.toggle.lastChild.setAttribute("aria-hidden", String(open));
    if (card.dirty && !reading) {
      card.count.textContent =
        Array.from(card.text).length.toLocaleString() + " 字";
      card.preview.textContent = previewText(card.text) || "…";
      card.dirty = false;
    }
    if (open && !reading && card.rendered !== card.text) {
      const scroller = card.content.querySelector("pre:last-child");
      const pos = scroller?.scrollLeft;
      renderMarkdown(card.content, card.text);
      if (pos) card.content.querySelector("pre:last-child")?.scrollTo(pos, 0);
      card.rendered = [...card.content.children].some((n) => n.refreshAfterCopy)
        ? null
        : card.text;
    }
  }

  function createCard(e) {
    const node = el("article", null, e.author === "Antigravity" ? "ag" : "cx");
    node.dataset.author = e.author;
    node.dataset.job = e.job_id;
    node.dataset.kind = e.type;
    const card = {
      node,
      jobId: e.job_id,
      direction: e.direction,
      model: e.model,
      effort: e.effort,
      text: "",
      tag: span("tag"),
      count: el("span"),
      preview: el("p", null, "preview"),
      fold: div("detail"),
      content: div("md"),
    };
    const head = div(
      "cardhead",
      span("avatar", agent(e.author === "Antigravity", 16)),
      el("b", e.type === "error" ? "异常" : e.author),
      card.tag,
      span(
        "when",
        new Date(e.created * 1000).toLocaleTimeString("en-GB", {
          hour: "2-digit",
          minute: "2-digit",
        }),
      ),
      ic("ChevronDown", 14),
    );
    head.title = new Date(e.created * 1000).toLocaleString();
    card.toggle = button(
      "",
      () => {
        card.manual = !node.classList.contains("open");
        updateCard(
          card,
          snapshot.jobs.find((j) => j.id === card.jobId),
        );
      },
      "card-toggle toggle",
    );
    head.lastChild.classList.add("arrow");
    const summary = div("summary"),
      clip = div("");
    clip.append(card.preview);
    summary.append(clip);
    card.toggle.append(head, summary);
    const inner = div("clipper");
    card.full = span("clip");
    card.count.className = "chars";
    inner.append(
      card.content,
      div("meta", ic("Box", 13), card.full, card.count),
    );
    card.fold.id = "body-" + bubbles.size;
    card.toggle.setAttribute("aria-controls", card.fold.id);
    card.fold.append(inner);
    node.append(card.toggle, card.fold);
    $("messages").append(node);
    return card;
  }

  function setAll(open) {
    const jobs = new Map(snapshot.jobs.map((j) => [j.id, j]));
    for (const card of bubbles.values()) {
      card.manual = open;
      updateCard(card, jobs.get(card.jobId));
    }
  }
  $("expandMessages").onclick = () => setAll(true);
  $("collapseAll").onclick = () => setAll(false);

  function renderMessages(data) {
    const jobs = new Map(data.jobs.map((j) => [j.id, j]));
    const nearBottom =
      document.documentElement.scrollHeight -
        window.scrollY -
        window.innerHeight <
      100;
    const firstLoad = !bubbles.size;
    if (
      data.events.length ||
      (firstLoad && $("messages").textContent.includes("加载协作记录中"))
    )
      $("messages").querySelector(".empty")?.remove();
    let streaming = false;
    for (const e of data.events) {
      if (e.type === "status") {
        jobPhases.set(e.job_id, e.body);
        continue;
      }
      if (e.type === "error" && /usage.?limit/i.test(e.body || ""))
        limitFailedJobs.add(e.job_id);
      const key = JSON.stringify([
        e.job_id,
        ["prompt", "error"].includes(e.type) ? e.type : "reply",
        e.item_id,
      ]);
      if (!bubbles.has(key)) bubbles.set(key, createCard(e));
      const card = bubbles.get(key);
      card.text = e.type === "delta" ? card.text + e.body : e.body;
      card.kind = e.type;
      card.dirty = true;
      if (
        e.type === "delta" &&
        card.manual !== false &&
        jobs.get(e.job_id)?.status === "running"
      )
        streaming = true;
    }
    for (const card of bubbles.values()) updateCard(card, jobs.get(card.jobId));
    const count = bubbles.size + t(" 条消息", " messages");
    if ($("messageCount").textContent !== count)
      $("messageCount").textContent = count;
    $("expandMessages").disabled = $("collapseAll").disabled = !bubbles.size;
    if (!bubbles.size && !$("messages").querySelector(".empty"))
      $("messages").replaceChildren(
        el("div", "当前主题暂无对话记录。", "empty"),
      );
    if (
      !english &&
      !popup &&
      !draft &&
      $("renameRow").hidden &&
      getSelection().isCollapsed &&
      nearBottom &&
      (firstLoad || streaming)
    )
      window.scrollTo({ top: document.documentElement.scrollHeight });
  }

  function progressLabel(j) {
    const elapsed = Math.max(0, Math.floor(j.duration_sec || 0));
    const age = j.last_event_ts
      ? Math.max(0, Math.floor(Date.now() / 1000 - j.last_event_ts))
      : null;
    const phase =
      j.status === "running"
        ? jobPhases.get(j.id) || t("运行中", "Running")
        : labels[j.status];
    const heartbeat =
      age === null || j.status !== "running"
        ? ""
        : age < 10
          ? t(" · 活跃", "")
          : " · " + age + " 秒前有进展";
    return (
      phase +
      heartbeat +
      " · " +
      Math.floor(elapsed / 60) +
      ":" +
      String(elapsed % 60).padStart(2, "0")
    );
  }

  function render(data) {
    snapshot = data;
    quota();
    const h = $("health");
    h.lastChild.textContent = data.daemon.online
      ? t("守护在线", "Online")
      : t("守护离线", "Offline");
    h.classList.toggle("offline", !data.daemon.online);
    h.title = data.settings.warmup_enabled ? data.settings.warmup_time : "";
    const topicItems = data.topics.length
      ? data.topics.map((t) => [
          String(t.id),
          `${t.display_name || t.topic} [${t.effective_model || "默认"} · ${t.effective_effort || "默认"}] · ${shortCwd(t.cwd)}`,
        ])
      : [["-1", "暂无协作会话"]];
    options($("topic"), topicItems, String(data.conversation));
    if (topic && String(data.conversation) !== topic) {
      switchTopic("");
      return;
    }
    topic = data.conversation < 0 ? "" : String(data.conversation);
    const currentTopicObj = data.topics.find((t) => String(t.id) === topic);
    $("topic").title = currentTopicObj
      ? `${currentTopicObj.display_name ? currentTopicObj.display_name + " (" + currentTopicObj.topic + ")" : currentTopicObj.topic}\n${currentTopicObj.cwd}`
      : "";
    renderConfig(data);
    const hasActiveJob = data.jobs.some((j) =>
      ["running", "queued", "stopping"].includes(j.status),
    );
    $("manage").disabled = false;
    $("renameTopic").disabled = !topic;
    $("delTopic").disabled = !topic || hasActiveJob;

    const selection = getSelection();
    const interacting =
      popup || draft || saving || busy || !$("renameRow").hidden ||
      !$("wake").hidden ||
      (!selection.isCollapsed && selection.containsNode($("messages"), true)) ||
      $("messages").querySelector(".copying,.copied");
    // If panel was bound to an Antigravity window ID, lock onto its matching conversation as soon as it exists.
    if (
      windowId &&
      !manualPicked &&
      !interacting
    ) {
      const matched = data.topics.find(
        (t) => String(t.agy_conversation_id || "").toLowerCase() === windowId,
      );
      if (matched && String(matched.id) !== topic) {
        switchTopic(String(matched.id), false);
        return;
      }
    }

    // Auto-follow when a brand-new active job starts on another conversation (unless panel is pinned to a window or user is editing).
    if (
      !interacting &&
      data.active_job_id &&
      data.active_job_id !== lastActiveJobId
    ) {
      lastActiveJobId = data.active_job_id;
      const targetConv =
        data.active_conversation > 0 ? String(data.active_conversation) : "";
      if (
        !windowId &&
        targetConv &&
        targetConv !== topic
      ) {
        switchTopic(targetConv, false);
        notify("检测到新活跃协作任务，已自动切换至对应会话");
        return;
      }
    }

    renderMessages(data);

    const pending = new Map(
      [...$("active").children].map((x) => [x.dataset.key, x]),
    );
    for (const j of data.jobs) {
      const live = ["running", "queued", "stopping"].includes(j.status);
      const reserve =
        j.status === "failed" && j.thread_id && limitFailedJobs.has(j.id);
      if (!live && !reserve) continue;
      const key = String(j.id) + (live ? ":live" : ":reserve");
      let bar = pending.get(key);
      pending.delete(key);
      if (!bar) {
        bar = live
          ? div(
              "status",
              wave(),
              span("phase"),
              span("clock"),
              btn(
                "stop",
                t("停止", "Stop"),
                () => action("cancel_job", { job_id: j.id }),
                ic("Square", 10),
                t("停止", "Stop"),
              ),
            )
          : div(
              "line recovery",
              "5h 限额中断",
              button(
                "预约重置后续跑",
                () => action("reserve", { thread_id: j.thread_id }),
                "done",
              ),
            );
        bar.dataset.key = key;
        $("active").append(bar);
      }
      if (live) {
        const hot =
          j.status === "running" &&
          j.last_event_ts &&
          Date.now() / 1000 - j.last_event_ts < 10;
        bar.firstChild.classList.toggle("hot", !!hot);
        clearTimeout(bar.cool);
        if (hot)
          bar.cool = setTimeout(
            () => bar.firstChild.classList.remove("hot"),
            Math.max(0, 10000 + j.last_event_ts * 1000 - Date.now()),
          );
        const parts = progressLabel(j).split(" · ");
        bar.querySelector(".clock").textContent = parts.pop();
        bar.querySelector(".phase").textContent = parts.join(" · ");
        bar.lastChild.disabled = j.status === "stopping";
        for (const c of bubbles.values())
          if (c.jobId === j.id)
            c.node.classList.toggle("hot", !!hot && c.kind === "delta");
      }
    }
    pending.forEach((x) => x.remove());

    for (const k of ["auto_detect_5h", "ac_prevent_sleep", "warmup_enabled"]) {
      $(k).checked = Boolean(data.settings[k]);
    }
    if (document.activeElement !== $("warmup_time")) {
      $("warmup_time").value = data.settings.warmup_time || "09:00";
    }

    const recentItems = data.recent.length
      ? data.recent.map((t) => [t.id, `${t.title || "未命名会话"} · ${t.cwd}`])
      : [["", "暂无最近 Codex 会话"]];
    // Never silently redirect a reservation to a different thread.
    const recent = $("recent");
    if (recent.value && !data.recent.some((r) => r.id === recent.value))
      recent.dataset.reselect = "true";
    const selected = recent.dataset.reselect ? "" : recent.value || recentItems[0][0];
    options(recent, recentItems, selected);
    $("reserve").disabled = !data.recent.length || !recent.value;

    const signature = JSON.stringify(data.wakeups);
    if ($("queue").dataset.signature === signature) return;
    $("queue").dataset.signature = signature;
    $("queue").replaceChildren();
    if (!data.wakeups.length) {
      $("queue").append(el("div", "暂无待续跑任务", "empty"));
    }
    for (const w of data.wakeups) {
      const box = el("div", null, "queue");
      const top = el("div", null, "meta");
      top.append(
        el("strong", labels[w.status] || w.status),
        el("small", `权限：${w.access}`),
      );
      box.append(
        top,
        el("div", w.cwd),
        el(
          "small",
          `预计重置：${new Date(w.resets_at * 1000).toLocaleString()} · 校验：${w.check_result || "unknown"}`,
        ),
      );
      if (w.status === "waiting") {
        const btns = el("div", null, "btns");
        btns.append(
          button("立即检查", () => action("wake_now", { id: w.id })),
          button("取消预约", () => action("cancel_wakeup", { id: w.id })),
        );
        box.append(btns);
      }
      $("queue").append(box);
    }
  }

  async function poll() {
    const gen = generation;
    try {
      const request = { topic, cursor, force_quota: force };
      if (!topic && windowId && !manualPicked)
        request.agy_conversation_id = windowId;
      force = false;
      const data = await call("panel_poll", request);
      if (gen === generation) {
        render(data);
        if (gen === generation) cursor = data.cursor;
      }
    } catch (e) {
      if (gen === generation) notify(e.message);
    } finally {
      setTimeout(poll, 1200);
    }
  }

  $("topic").onchange = (e) => {
    notify("");
    switchTopic(e.target.value, true);
  };

  $("renameTopic").onclick = () => {
    if (!topic || !snapshot) return;
    const cur = snapshot.topics.find((t) => String(t.id) === topic);
    $("renameInput").value = cur?.display_name || cur?.topic || "";
    $("renameRow").hidden = false;
    $("renameInput").focus();
    $("renameInput").select();
  };
  $("cancelRename").onclick = closeRename;
  async function submitRename() {
    if (!topic || busy) return;
    const gen = generation,
      targetId = Number(topic);
    const name = $("renameInput").value.trim();
    busy = true;
    $("saveRename").disabled = true;
    try {
      const r = await call("panel_action", {
        action: "rename_conversation",
        payload: { conversation_id: targetId, display_name: name },
      });
      if (gen !== generation) return;
      closeRename();
      notify(
        r.display_name
          ? `已重命名为「${r.display_name}」`
          : "已恢复默认 topic 名称",
      );
    } catch (e) {
      if (gen === generation) notify(e.message);
    } finally {
      busy = false;
      $("saveRename").disabled = false;
    }
  }
  $("saveRename").onclick = submitRename;
  $("renameInput").onkeydown = (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      submitRename();
    } else if (e.key === "Escape") {
      e.preventDefault();
      closeRename();
    }
  };

  $("delTopic").onclick = async () => {
    if (!topic || busy) return;
    const gen = generation,
      targetId = Number(topic);
    close();
    busy = true;
    try {
      await call("panel_action", {
        action: "delete_conversation",
        payload: { conversation_id: targetId },
      });
      if (gen !== generation) return;
      draft = false;
      topic = "";
      generation++;
      cursor = 0;
      resetTopicView();
      notify("已删除该对话条目");
    } catch (e) {
      if (gen === generation) notify(e.message);
    } finally {
      busy = false;
    }
  };

  for (const key of [
    "auto_detect_5h",
    "warmup_enabled",
    "ac_prevent_sleep",
    "warmup_time",
  ]) {
    $(key).onchange = (e) =>
      action("settings", {
        [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value,
      });
  }

  $("refresh").onclick = () => {
    force = true;
    notify("正在刷新官方额度…");
  };
  $("recent").onchange = () => {
    delete $("recent").dataset.reselect;
    $("reserve").disabled = !$("recent").value;
  };
  $("reserve").onclick = () => {
    $("recent").value && action("reserve", { thread_id: $("recent").value });
  };
  $("warm").onclick = () => action("warmup_now");
  $("chatTab").onclick = () => tab(false, true);
  $("wakeTab").onclick = () => tab(true, true);

  function applyToolTarget(obj) {
    if (!obj) return;
    if (!userChoseTab && obj.view === "wake") tab(true);
    if (obj.agy_conversation_id) {
      windowId = String(obj.agy_conversation_id).trim().toLowerCase();
      manualPicked = false;
    }
    if (obj.conversation_id != null && Number(obj.conversation_id) >= 0) {
      manualPicked = false;
      switchTopic(String(obj.conversation_id), false);
    } else if (obj.agy_conversation_id) {
      switchTopic("", false);
    }
  }

  app.ontoolinput = ({ arguments: args } = {}) => {
    applyToolTarget(args);
  };
  app.ontoolresult = (result) => {
    applyToolTarget(result?.structuredContent);
  };
  app.onhostcontextchanged = theme;

  tab(false);
  app
    .connect()
    .then(() => {
      theme(app.getHostContext());
      poll();
      setInterval(quota, 1000);
    })
    .catch((e) => {
      notify(e.message);
    });

  return { poll, applyToolTarget, notify, render };
}
