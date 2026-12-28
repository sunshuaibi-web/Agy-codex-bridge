import { mountMotion } from "./motion.js";
import {
  ic, modelMark, effortMark,
  logo,
  agent,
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
  function notify(message, intent) {
    const stack = $("feedback");
    if (!message) {
      stack.replaceChildren();
      return;
    }
    if ([...stack.children].some((x) => x.dataset.message === message)) return;
    const kind = intent || (/失败|异常|错误|error/i.test(message) ? "error"
      : /^正在/.test(message) ? "busy" : /^(已|Saved|Applied)/.test(message) ? "ok" : "info");
    const box = div(
      "toast " + kind,
      ic({error:"CircleAlert", busy:"LoaderCircle", ok:"CircleCheck", info:"Info"}[kind], 18),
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
    ["renameTopic", "SquarePen", "改名"],
    ["manage", "SlidersHorizontal", "主题与模型设置"],
    ["applyConfig", "Check", "应用到下轮"],
  ]) {
    const b = $(id);
    b.append(ic(key, id === "applyConfig" ? 18 : 16));
    b.title = label;
    b.setAttribute("aria-label", label);
  }
  // Both controls edit the same next-turn draft. Only applyConfig persists it.
  const motion = mountMotion(root);
  const slider = $("effortSlider");
  const scale = slider.closest(".ruler");
  const tickLabels = scale.querySelector(".tick-labels");
  const ticks = levels.map((level, i) => {
    const tick = el("button", level, "tick");
    tick.tabIndex = -1;
    tick.onclick = () => chooseLevel(i);
    tickLabels.append(tick);
    return tick;
  });
  let drag = null, pendingMove, moveFrame, initialLevel, reflection;
  const spectrum = [
    ["#355baf","#5547bc","#6536cf","#8f2ca9","#b12869","#b3391b"],
    ["#95c1ff","#afaaff","#c8afff","#ebafff","#ffa8cb","#ffb486"],
  ];
  const enabledLevels = () => levels.map((_, i) => i).filter(i => !ticks[i].disabled);

  function syncSlider() {
    const trigger = $("effort");
    const toggle = $("persistent");
    const persistent = trigger.value === "persistent";
    toggle.hidden = !trigger.items?.some(([id]) => id === "persistent");
    toggle.disabled = trigger.disabled;
    toggle.setAttribute("aria-pressed", String(persistent));
    toggle.title = persistent ? t("关闭持续推理，恢复上一档", "Restore previous effort")
      : t("持续推理 · Persistent", "Persistent reasoning");
    const index = levels.indexOf(trigger.value);
    const allowed = new Set(trigger.items?.map(([id]) => id));
    ticks.forEach((tick, i) => {
      tick.disabled = persistent || trigger.disabled || !allowed.has(levels[i]);
      tick.setAttribute("aria-pressed", String(i === index && !tick.disabled));
    });
    const valid = enabledLevels();
    slider.disabled = !valid.length;
    slider.min = valid[0] ?? 0;
    slider.max = valid.at(-1) ?? 5;
    slider.value = valid.includes(index) ? index : slider.min;
    slider.setAttribute("aria-valuetext", valid.includes(index) ? levels[index] : "未选择");
    scale.classList.toggle("inactive", !valid.includes(index));
    scale.style.setProperty("--n", slider.value);
    scale.style.setProperty("--day", spectrum[0][slider.value]);
    scale.style.setProperty("--night", spectrum[1][slider.value]);
    if (slider.disabled && drag !== null) endDrag();
  }

  // Captured input updates the draft. Only pointerup commits a drag;
  // a later click or input with the same value cannot confirm it again.
  function flashRuler() {
    if ($("effort").value === "ultra") motion.sparks(ticks.at(-1));
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    reflection?.cancel();
    reflection = scale.querySelector(".cursor").animate(
      [{filter:"brightness(1)"},{filter:"brightness(1.22)",offset:.36},{filter:"brightness(1)"}],
      {duration:350,easing:"ease-out"});
  }

  function chooseLevel(index) {
    const trigger = $("effort");
    if (slider.disabled || trigger.disabled || ticks[index]?.disabled || !levels[index]) return;
    if (trigger.value !== levels[index]) {
      options(trigger, trigger.items, levels[index]);
      trigger.onchange();
      if (drag === null) {
        motion.settle();
        flashRuler();
      }
    }
  }

  function moveSlider(event) {
    const box = tickLabels.getBoundingClientRect();
    const valid = enabledLevels();
    if (!box.width || !valid.length) return;
    const x = (event.clientX - box.left) * levels.length / box.width - 0.5;
    const pos = Math.min(valid.at(-1), Math.max(valid[0], x));
    const nearest = valid.reduce((a, b) => Math.abs(pos - b) <= Math.abs(pos - a) ? b : a);
    chooseLevel(nearest);
    // Never interpolate across a gap in the selected model's capabilities.
    const continuous = valid.includes(Math.floor(pos)) && valid.includes(Math.ceil(pos));
    scale.style.setProperty("--float", continuous ? pos : nearest);
  }
  function endDrag() {
    cancelAnimationFrame(moveFrame);
    moveFrame = null;
    const pointer = drag;
    drag = null;
    motion.settle();
    if (pointer !== null && scale.hasPointerCapture(pointer)) scale.releasePointerCapture(pointer);
    scale.classList.remove("moving");
    scale.style.removeProperty("--float");
  }
  scale.onpointerdown = (event) => {
    if (!event.isPrimary || event.button !== 0 || slider.disabled ||
        event.target.closest("button:disabled")) return;
    event.preventDefault();
    slider.focus({ preventScroll: true });
    initialLevel = slider.value;
    motion.press();
    drag = event.pointerId;
    scale.setPointerCapture(drag);
    scale.classList.add("moving");
    moveSlider(event);
  };
  scale.onpointermove = (event) => {
    if (event.pointerId !== drag) return;
    motion.drag(event);
    pendingMove = event;
    moveFrame ??= requestAnimationFrame(() => {
      moveFrame = null;
      if (drag !== null) moveSlider(pendingMove);
    });
  };
  scale.onpointerup = (event) => {
    if (event.pointerId !== drag) return;
    moveSlider(event);
    endDrag();
    if (slider.value !== initialLevel) flashRuler();
  };
  scale.onpointercancel = scale.onlostpointercapture = (event) => {
    if (event.pointerId === drag) endDrag();
  };
  slider.oninput = () => {
    const n = Number(slider.value);
    const valid = enabledLevels();
    if (valid.length) chooseLevel(valid.reduce((a,b) => Math.abs(n-b) < Math.abs(n-a) ? b : a));
    syncSlider();
  };
  slider.onkeydown = (event) => {
    const valid = enabledLevels();
    const i = valid.indexOf(Number(slider.value));
    const to = { ArrowLeft: i-1, ArrowDown: i-1, ArrowRight: i+1, ArrowUp: i+1,
      Home: 0, End: valid.length-1 }[event.key];
    if (to == null || !valid.length) return;
    event.preventDefault();
    chooseLevel(valid[Math.min(valid.length-1, Math.max(0, to))]);
  };
  syncSlider();
  $("expandMessages").prepend(ic("ChevronsUpDown", 13));
  $("collapseAll").prepend(ic("ChevronsDownUp", 13));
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
    anchor.title = caption || t("默认", "Default");
    anchor.replaceChildren(
      id === "effort"
        ? effortMark(next)
        : id === "model" ? modelMark() : ic(id === "recent" ? "Clock3" : "FolderOpen",16),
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
        div("efforttitle", effortMark(v,18), t("思考强度", "Reasoning effort"), label),
      );
      const track = div("track"),
        slots = div("slots");
      slots.setAttribute("role", "radiogroup");
      slots.setAttribute("aria-label",t("思考强度","Reasoning effort"));
      function draw() {
        label.textContent = v;
        menu.dataset.effort = v;
        menu.querySelector(".iris").dataset.effort = v;
        track.style.setProperty("--pos", levels.indexOf(v));
        Array.from(slots.children).forEach((e, i) => {
          e.setAttribute("aria-checked", levels[i] === v);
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
          span("", l),
        );
        b.setAttribute("role", "radio");
        b.disabled = !anchor.items.some((x) => x[0] === l);
        slots.append(b);
      });
      track.append(span("stepthumb"), slots);
      // Capture only after actual travel. Normal clicks and keyboard radio events stay native.
      let gesture = null;
      track.onpointerdown = (ev) => {
        if (!ev.isPrimary || ev.button !== 0 || gesture) return;
        gesture = {id:ev.pointerId, start:ev.clientX, original:v, moving:false};
      };
      function move(ev) {
        if (!gesture || gesture.id !== ev.pointerId) return;
        if (!gesture.moving) {
          if (Math.abs(ev.clientX - gesture.start) < 3) return;
          gesture.moving = true;
          track.setPointerCapture(ev.pointerId);
          track.classList.add("scrubbing");
        }
        const rect = slots.getBoundingClientRect();
        const enabled = levels.map((_, i) => i).filter(i => !slots.children[i].disabled);
        if (!enabled.length) return;
        const at = Math.min(enabled.at(-1), Math.max(enabled[0],
          (ev.clientX - rect.left) * levels.length / rect.width - 0.5));
        const nearest = enabled.reduce((a,b) => Math.abs(at-b) <= Math.abs(at-a) ? b : a);
        if (v !== levels[nearest]) {
          v = levels[nearest];
          draw();
        }
        // Avoid sliding through unsupported holes in a model's capabilities.
        track.style.setProperty("--pos", enabled.includes(Math.floor(at)) &&
          enabled.includes(Math.ceil(at)) ? at : nearest);
      }
      function finish(ev, cancel=false) {
        if (!gesture || ev.pointerId !== gesture.id) return;
        if (!cancel && gesture.moving) move(ev);
        const g = gesture;
        gesture = null;
        track.classList.remove("scrubbing");
        if (!g.moving) return;
        if (cancel) v = g.original;
        draw();
        if (!cancel) {
          choose(v, false);
          slots.querySelector('[aria-checked="true"]')?.focus({preventScroll:true});
        }
      }
      track.onpointermove = move;
      track.onpointerup = e => finish(e);
      track.onpointercancel = e => finish(e,true);
      track.onlostpointercapture = e => {
        if (e.target === track) finish(e,true);
      };
      track.onpointerleave = e => {
        if (gesture && !gesture.moving && e.pointerType === "mouse") finish(e,true);
      };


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
        if (id === "delTopic") b.classList.add("danger");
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
          span("sloticon", mod ? modelMark() : ic("FolderOpen")),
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
      if (j < 0 && e.key === "Enter" && e.target.tagName === "INPUT") {
        e.preventDefault();
        opts[0]?.click();
        return;
      }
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
  const dismissedLimitJobs = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem("agy_bridge_dismissed_limits") || "[]");
    if (Array.isArray(saved)) saved.forEach((id) => dismissedLimitJobs.add(String(id)));
  } catch {}
  function dismissLimitJob(jobId, bar) {
    if (!jobId) return;
    dismissedLimitJobs.add(String(jobId));
    bar?.remove();
    try {
      localStorage.setItem("agy_bridge_dismissed_limits", JSON.stringify([...dismissedLimitJobs].slice(-100)));
    } catch {}
    call("panel_action", { action: "dismiss_limit", payload: { job_id: String(jobId) } }).catch(() => {});
  }

  const labels = {
    waiting: "待重置",
    dispatching: "投递中",
    queued: "已排队",
    running: "运行中",
    waiting_for_input: "等待回复",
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
    $("deck").hidden = wake;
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
    } catch (e) {
      notify(e.message, "error");
    } finally {
      busy = false;
      schedule(250);
    }
  }

  let draft = false,
    saving = false;
  let previousEffort;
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
    if (!editing) {
      previousEffort = current?.previous_effort;
      renderEffort(current?.effective_effort);
    }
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
    $("applyConfig").title = t(saving ? "正在保存" : !$("applyConfig").disabled ? "应用到下轮" : "暂无待应用的更改", "Apply to next turn");
    $("model").disabled = saving || !topic || !list.length;
    $("effort").disabled = $("model").disabled || !target;
    $("autoConfig").disabled = saving || !current?.pinned;
    syncSlider();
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
  $("persistent").onclick = () => {
    const value = $("effort").value;
    if (value === "persistent") {
      const model = snapshot.models.models.find(m => m.id === $("model").value);
      const normal = [previousEffort, model.defaultReasoningEffort, ...levels].find(
        x => levels.includes(x) && model.supportedReasoningEfforts.includes(x));
      if (!normal) return;
      renderEffort(normal);
    } else {
      previousEffort = value;
      renderEffort("persistent");
    }
    $("effort").onchange();
  };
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
    const payload = topicRef();
    if (!auto)
      Object.assign(payload, {
        model: $("model").value,
        effort: $("effort").value,
      });
    if (payload.effort === "persistent") payload.previous_effort = previousEffort;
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
          previous_effort: payload.previous_effort,
          pinned: !auto,
        });
      if (!auto) motion.sparks($("applyConfig"));
      notify(
        english
          ? "Saved for next turn. No request sent."
          : `已保存，下轮使用 ${result.model || "默认"} · ${result.effort || "默认"}。本次设置未发起模型调用。` +
              (previous && result.model && previous !== result.model
                ? "下轮可能增加未缓存输入。"
                : ""),
      );
    } catch (e) {
      if (gen === generation) notify(e.message, "error");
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
      if (gen === generation) notify(e.message, "error");
    } finally {
      saving = false;
      if (String(snapshot.conversation) === topic) renderConfig(snapshot);
      $("refreshModels").disabled = false;
    }
  };

  const expired = new Map();
  function ring(key,index) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 60 60");
    svg.setAttribute("aria-hidden","true");
    for (const cls of ["bed","on"]) {
      const path = document.createElementNS(svg.namespaceURI,"path");
      path.setAttribute("d","M30 4a26 26 0 1 1 0 52a26 26 0 1 1 0-52");
      path.setAttribute("pathLength","100");
      path.setAttribute("class",cls);
      svg.append(path);
    }
    const face = el("i"), head = el("header");
    face.append(svg,el("b"));
    head.append(span("", key+t(" 剩余"," left")),el("em"));
    const block = div("q"+(index?" week":""),face,div("",head,el("small")));
    $("quota").append(block);
    return block;
  }

  function quota() {
    if (!snapshot || document.hidden) return;
    const now = Date.now()/1000, data = snapshot.quota;
    const age = now-(data?.observed || now);
    let past = false;
    for (const [index,key] of ["5h","7d"].entries()) {
      const w = data?.[key], known = Number.isFinite(w?.used) && w.used>=0 && w.used<=100;
      const remain = known ? 100-w.used : null;
      const block = $("quota").children[index] || ring(key,index);
      block.classList.toggle("unknown",!known);
      block.classList.toggle("alarm",known && remain<=10);
      block.querySelector("em").textContent = !known || remain>10 ? "" :
        remain===0 ? t("用尽","Empty") : t("偏低","Low");
      const label = !known ? "—" : remain>0 && remain<.1 ? "<0.1%" :
        remain>10 && remain<10.05 ? ">10%" : Number(remain.toFixed(1))+"%";
      const face = block.querySelector("b");
      face.textContent = label;
      face.classList.toggle("long",label.length>=5);
      const arc = block.querySelector(".on");
      arc.style.visibility = remain ? "visible":"hidden";
      arc.setAttribute("stroke-dasharray",(remain||0)+" 100");
      const seconds = Math.max(0,Math.ceil((w?.reset||0)-now));
      const pad = n => String(Math.floor(n)).padStart(2,"0");
      const clock = pad(seconds%86400/3600)+":"+pad(seconds%3600/60);
      block.querySelector("small").textContent = !known ? t("暂未获取","Unavailable") :
        !w.reset ? t("重置时间未知","Reset unknown") : !seconds ? t("等待更新","Updating") :
        t("重置 ","Reset ")+(seconds>=86400 ? Math.floor(seconds/86400)+"d "+clock : clock+":"+pad(seconds%60));
      block.title = w?.reset ? new Date(w.reset*1000).toLocaleString() : "";
      if (w?.reset && !seconds) {
        past = true;
        if (expired.get(key)!==w.reset) {
          expired.set(key,w.reset);
          if (!pollPending) schedule(0);
        }
      }
    }
    const retry = Math.ceil((snapshot.quota_refresh?.retry_at||0)-now);
    const stale = age<0 || age>90 || past || snapshot.quota_error || retry>0;
    $("qerr").hidden = !stale;
    $("qerr").textContent = !stale ? "" :
      (snapshot.quota_error && data?.observed ? t("暂未获取 · ","Unavailable · "):"")+
      (data?.observed ?
      t("上次读数 · 距今 "+Math.max(0,Math.floor(age/60))+" 分钟","Last reading · "+Math.floor(age/60)+"m ago") :
      t("暂未获取","Unavailable"))+(retry>0 ? t(" · "+retry+" 秒后重试"," · Retry in "+retry+"s"):"");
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
    syncSlider();
    if (isManual) manualPicked = true;
    draft = false;
    closeRename();
    $("applyConfig").disabled = $("autoConfig").disabled = true;
    generation++;
    cursor = 0;
    resetTopicView();
    schedule();
  }

  function resetTopicView() {
    close();
    root.querySelectorAll(".status, article.live").forEach(motion.forget);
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
      job?.sender_model, job?.sender_effort,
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
    // j.meta.model and j.meta.effort always describe the receiving agent.
    const receiver = card.direction === "agy_to_codex" ? "Codex" :
      card.direction === "codex_to_agy" ? "Antigravity" : null;
    const replying = receiver ? card.author === receiver : card.kind !== "prompt";
    const model = replying ? job?.model || card.model :
      card.senderModel || job?.sender_model;
    let effort = replying ? job?.effort || card.effort :
      card.senderEffort || job?.sender_effort;
    // Some Gemini model IDs encode the level. Retain the exact ID in the footer.
    const gemini = card.author === "Antigravity" &&
      model?.match(/^(gemini-.+)-(low|medium|high|xhigh|max|ultra)$/i);
    if (gemini && !effort) effort = gemini[2];
    const missing = t("未知", "Unknown");
    const special = {
      steer: t("中途插话", "Steer"),
      input_request: t("中途提问", "Question"),
      input_reply: t("回复", "Reply"),
    }[card.kind];
    const label = special ||
      (model || t("模型未知","Model unknown")) + " · " +
      (effort || t("强度未知","Effort unknown"));
    if (card.tag.title !== label) {
      const compact = (gemini ? gemini[1] : model || "")
        .replace(/^gpt-(\d+(?:\.\d+)?)-/i, "$1 ")
        .replace(/^gemini-(\d+(?:\.\d+)?)-/i, "Gemini $1 ");
      card.tag.textContent = special ? label : !model && !effort ? t("模型未知", "Model unknown") :
        (compact || missing) + " · " + (effort || missing);
      card.tag.dataset.level = effort || "";
      card.tag.title = label;
      card.full.textContent = label;
      card.full.title = label;
    }
    if (live !== card.node.classList.contains("live")) {
      if (live) motion.watch(card.node);
      else motion.forget(card.node);
      card.node.classList.toggle("live", live);
    }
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

  function eventTime(seconds) {
    const time = el("time", null, "when");
    const date = new Date(seconds * 1000);
    if (seconds == null || !Number.isFinite(date.getTime())) {
      time.textContent = "—";
      return time;
    }
    const pad = n => String(n).padStart(2, "0");
    const year = date.getFullYear();
    const day = (year === new Date().getFullYear() ? "" : year + "/") +
      pad(date.getMonth()+1) + "/" + pad(date.getDate());
    time.dateTime = date.toISOString();
    time.title = date.toLocaleString();
    time.append(span("", day), " ", span("", pad(date.getHours())+":"+pad(date.getMinutes())));
    return time;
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
      author: e.author,
      senderModel: e.sender_model,
      senderEffort: e.sender_effort,
      created: Number(e.created) || 0,
      seq: Number(e.seq) || 0,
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
      span("avatar", agent(e.author === "Antigravity", e.author === "Antigravity" ? 18 : 24)),
      el("b", e.type === "error" ? "异常" : e.author),
      card.tag,
      eventTime(e.created),
      ic("ChevronDown", 14),
    );
    head.title = head.querySelector("time").title;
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
      div("meta", modelMark(13), card.full, card.count),
    );
    card.fold.id = "body-" + bubbles.size;
    card.toggle.setAttribute("aria-controls", card.fold.id);
    card.fold.append(inner);
    node.append(card.toggle, card.fold);
    // Insert once by creation time, breaking same-second ties with event sequence.
    const feed = $("messages");
    let ref = feed.firstElementChild;
    node.dataset.created = card.created;
    node.dataset.seq = card.seq;
    while (ref && (+ref.dataset.created > card.created ||
      (+ref.dataset.created === card.created && +ref.dataset.seq > card.seq))) {
      ref = ref.nextElementSibling;
    }
    feed.insertBefore(node, ref);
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

  function recovery(card) {
    const details = el("details",null,"recovery");
    const summary = el("summary","中断记录与续跑预览");
    const content = div("");
    details.append(summary,content);
    card.node.append(details);
    details.ontoggle = async () => {
      if (!details.open) return;
      content.textContent = "正在核对原线程…";
      try {
        const r = await call("panel_action",{action:"preview_recovery",payload:{
          job_id:card.jobId,conversation_id:topic}});
        if (!details.isConnected || !details.open) return;
        const later = {yes:"已有后续轮次，需确认人工续聊",no:"未发现后续轮次",unknown:"人工续聊情况未知"};
        const last = r.last_event_ts ? new Date(1000*r.last_event_ts).toLocaleString() : "未知";
        content.replaceChildren(
          el("p",r.reason+" · 最后活动 "+last),
          el("p","原请求 "+(r.request_id||"未知")+" · "+(r.matched?r.status:"无法匹配")),
          el("p",later[r.later]+(r.reserved?" · 已有续跑记录，先核对队列":"")),
          el("p","桥接续跑预估 · "+[r.model||"默认",r.effort||"默认",r.access].join(" · ")),
          el("strong","已收正文"),el("pre",r.partial||"暂无正文"));
        if (r.prompt) {
          content.append(el("p",r.prompt),button("复制增量续跑提示",async()=>{
            try { await navigator.clipboard.writeText(r.prompt); notify("已复制，未发送"); }
            catch { notify("请手动选中并复制提示","error"); }
          }));
        } else content.append(el("p","请先核实原 request_id 与线程记录，勿重复投递。"));
      } catch (e) { content.textContent = e.message; }
    };
  }

  function renderMessages(data) {
    const jobs = new Map(data.jobs.map((j) => [j.id, j]));
    const firstLoad = !bubbles.size;
    if (
      data.events.length ||
      (firstLoad && $("messages").textContent.includes("加载协作记录中"))
    )
      $("messages").querySelector(".empty")?.remove();
    for (const e of data.events) {
      if (e.type === "status") {
        jobPhases.set(e.job_id, e.body);
        continue;
      }
      if (e.type === "error" && /usage.?limit/i.test(e.body || ""))
        limitFailedJobs.add(e.job_id);
      const key = JSON.stringify([
        e.job_id,
        ["prompt", "error", "steer", "input_request", "input_reply"].includes(e.type) ? e.type : "reply",
        e.item_id,
      ]);
      if (!bubbles.has(key)) bubbles.set(key, createCard(e));
      const card = bubbles.get(key);
      card.text = e.type === "delta" ? card.text + e.body : e.body;
      card.kind = e.type;
      card.dirty = true;
      if (e.sender_model) card.senderModel = e.sender_model;
      if (e.sender_effort) card.senderEffort = e.sender_effort;
    }
    const errors = new Set([...bubbles.values()].filter(c=>c.kind==="error").map(c=>c.jobId));
    for (const card of bubbles.values()) {
      const job = jobs.get(card.jobId);
      updateCard(card, job);
      if (["failed","needs_check","cancelled"].includes(job?.status) &&
          (card.kind==="error" || (!errors.has(card.jobId) && card.kind==="prompt")) &&
          !card.node.querySelector(".recovery")) recovery(card);
    }
    const count = bubbles.size + t(" 条消息", " messages");
    if ($("messageCount").textContent !== count)
      $("messageCount").textContent = count;
    $("expandMessages").disabled = $("collapseAll").disabled = !bubbles.size;
    if (!bubbles.size && !$("messages").querySelector(".empty"))
      $("messages").replaceChildren(
        el("div", "当前主题暂无对话记录。", "empty"),
      );
    if (firstLoad && data.events.length && !english && !popup)
      window.scrollTo({top:0});
  }

  function openSteer(jobId) {
    const target = { ...topicRef(), job_id: jobId };
    const dialog = el("dialog", null, "steer-dialog");
    const title = t("中途插话", "Steer Codex");
    dialog.setAttribute("aria-label", title);
    const input = el("textarea");
    input.placeholder = t("补充本轮指令，保持当前模式", "Add instructions to this turn");
    input.setAttribute("aria-label", input.placeholder);
    const error = el("p");
    error.setAttribute("role", "alert");
    const closeButton = button(t("取消", "Cancel"), () => dialog.close());
    const send = button(t("发送", "Send"), async () => {
      if (!input.value.trim() || send.disabled) return;
      send.disabled = input.disabled = true;
      try {
        await call("panel_action", { action: "steer_job", payload: { ...target, message: input.value } });
        dialog.close();
        schedule();
      } catch (e) {
        error.textContent = e.message;
        input.disabled = false;
        input.focus();
      }
    }, "done");
    send.disabled = true;
    input.oninput = () => { send.disabled = !input.value.trim(); };
    dialog.append(el("strong", title), input, error, div("line", closeButton, send));
    dialog.onclose = () => dialog.remove();
    root.append(dialog);
    dialog.showModal();
    input.focus();
  }

  function renderPendingInputs(data) {
    const host = $("pendingInputs");
    if (!host) return;
    const list = data.pending_inputs || [];
    host.hidden = !list.length;
    const existing = new Map([...host.children].map((n) => [n.dataset.inputId, n]));
    for (const item of list) {
      let card = existing.get(item.id);
      existing.delete(item.id);
      if (card) {
        const sendBtn = card.querySelector(".input-send");
        if (sendBtn && !card.dataset.sending) {
          sendBtn.disabled = !item.can_reply || !card.querySelector("textarea").value.trim();
        }
        continue;
      }
      const p = item.payload || {};
      const qs = Array.isArray(p.questions) ? p.questions : [];
      const primaryQ = qs[0] || {};
      const titleText = p.question || primaryQ.question || primaryQ.title || primaryQ.header || t("Codex 等待你的回复", "Codex needs your input");
      const rawOpts = (Array.isArray(p.options) && p.options.length ? p.options : primaryQ.options) || [];
      const optLabels = rawOpts.map((o) => (typeof o === "string" ? o : o?.label || String(o))).filter(Boolean);
      const isDecision = Boolean(p.needs_user_decision || item.kind === "request_user_input");
      const kindLabel = item.kind === "dynamic_tool"
        ? (isDecision ? t("需用户拍板", "Decision") : t("Agent 咨询", "Consult"))
        : item.kind === "async_question" ? t("异步提问", "Async Q") : t("Plan 问答", "Plan Q");

      card = el("div", null, "input-card" + (isDecision ? " decision" : ""));
      card.dataset.inputId = item.id;
      const head = div("input-head",
        el("span", kindLabel, "input-pill"),
        el("span", t("不中断当前模式", "Keeps mode active"), "input-hint"),
      );
      const body = el("div", titleText, "input-q");
      card.append(head, body);
      if (p.context_summary) card.append(el("div", p.context_summary, "input-sub"));
      if (p.recommendation) card.append(el("div", t("建议：", "Suggestion: ") + p.recommendation, "input-rec"));

      const ta = el("textarea");
      ta.rows = 2;
      ta.placeholder = item.can_reply
        ? t("输入回复或点选上方选项，发送后原回合继续…", "Reply to resume this turn…")
        : t("需在原桥接进程中回复", "Reply via owning bridge process");
      ta.disabled = !item.can_reply;
      const err = el("div", "", "input-err");
      const send = button(t("发送回复", "Reply"), async () => {
        const val = ta.value.trim();
        if (!val || send.disabled) return;
        card.dataset.sending = "1";
        send.disabled = ta.disabled = true;
        err.textContent = "";
        try {
          await call("panel_action", { action: "reply_input", payload: { ...topicRef(), input_id: item.id, answer: val } });
          card.remove();
          if (!host.childElementCount) host.hidden = true;
          notify(t("已回复 Codex，原回合继续", "Replied to Codex"));
          schedule();
        } catch (e) {
          delete card.dataset.sending;
          err.textContent = e.message;
          ta.disabled = !item.can_reply;
          send.disabled = !item.can_reply || !ta.value.trim();
        }
      }, "done input-send");
      send.disabled = true;
      ta.oninput = () => { send.disabled = !item.can_reply || !ta.value.trim(); };

      if (optLabels.length) {
        const chips = div("input-chips");
        for (const label of optLabels.slice(0, 6)) {
          const chip = button(label, () => {
            if (!item.can_reply) return;
            ta.value = label;
            ta.dispatchEvent(new Event("input"));
            ta.focus();
          }, "input-chip");
          chip.disabled = !item.can_reply;
          chips.append(chip);
        }
        card.append(chips);
      }
      card.append(ta, err, div("input-foot", send));
      host.append(card);
    }
    existing.forEach((n) => n.remove());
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
      ["running", "waiting_for_input", "queued", "stopping"].includes(j.status),
    );
    $("manage").disabled = false;
    $("renameTopic").disabled = !topic;
    $("delTopic").disabled = !topic || hasActiveJob;

    const selection = getSelection();
    const interacting =
      popup || draft || saving || busy || root.querySelector(".steer-dialog") ||
      root.querySelector("#pendingInputs textarea:focus") || !$("renameRow").hidden ||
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
    renderPendingInputs(data);
    if (Array.isArray(data.dismissed_limit_jobs)) {
      for (const id of data.dismissed_limit_jobs) dismissedLimitJobs.add(String(id));
    }

    const pending = new Map(
      [...$("active").children].map((x) => [x.dataset.key, x]),
    );
    let hasNewerActiveOrDone = false;
    for (const j of data.jobs) {
      const live = ["running", "waiting_for_input", "queued", "stopping"].includes(j.status);
      const reserve =
        !hasNewerActiveOrDone &&
        j.status === "failed" &&
        j.thread_id &&
        limitFailedJobs.has(j.id) &&
        !dismissedLimitJobs.has(String(j.id));
      if (live || j.status === "completed") hasNewerActiveOrDone = true;
      if (!live && !reserve) continue;
      const key = String(j.id) + (live ? ":live" : ":reserve");
      let bar = pending.get(key);
      pending.delete(key);
      if (!bar) {
        bar = live
          ? div(
              "status",
              wave(),
              span("mode-badge"),
              span("phase"),
              span("clock"),
              btn("steer", t("中途插话", "Steer Codex"), () => openSteer(j.id), ic("MessageSquareText", 15)),
              btn("goal-pause", t("暂停 Goal", "Pause Goal"), () => action("goal_control", { ...topicRef(), job_id: j.id, goal_action: "pause" }), ic("Timer", 14)),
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
              span("recovery-label", t("5h 限额中断", "5h limit hit")),
              div(
                "recovery-actions",
                button(
                  t("预约重置后续跑", "Resume on reset"),
                  async () => {
                    await action("reserve", { thread_id: j.thread_id });
                    dismissLimitJob(j.id, bar);
                  },
                  "done",
                ),
                btn(
                  "plain dismiss-limit",
                  t("关闭提示", "Dismiss"),
                  () => dismissLimitJob(j.id, bar),
                  ic("X", 14),
                ),
              ),
            );
        bar.dataset.key = key;
        $("active").append(bar);
        if (live) motion.watch(bar);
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
        const badge = bar.querySelector(".mode-badge");
        const goalTag = j.goal_status === "active" ? ("Goal" + (j.goal_turns > 0 ? "·" + j.goal_turns : "")) : "";
        badge.textContent = [j.collaboration_mode === "plan" && "Plan", goalTag, j.effort === "persistent" && "∞"]
          .filter(Boolean).join(" ");
        badge.hidden = !badge.textContent;
        bar.querySelector(".steer").hidden = !j.can_steer || !["running", "waiting_for_input"].includes(j.status);
        bar.querySelector(".goal-pause").hidden = !j.can_manage_goal;
        const parts = progressLabel(j).split(" · ");
        bar.querySelector(".clock").textContent = parts.pop();
        bar.querySelector(".phase").textContent = parts.join(" · ");
        bar.lastChild.disabled = j.status === "stopping";
        for (const c of bubbles.values())
          if (c.jobId === j.id)
            c.node.classList.toggle("hot", !!hot && c.kind === "delta");
      }
    }
    pending.forEach((x) => {
      motion.forget(x);
      x.remove();
    });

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

    const signature = JSON.stringify(data.wakeups,(key,v)=>key==="next_check_at"?undefined:v);
    if ($("queue").dataset.signature === signature) {
      for (const w of data.wakeups) {
        const stamp=$("queue").querySelector('[data-wake="'+Number(w.id)+'"]');
        if (stamp && w.next_check_at) stamp.textContent=new Date(w.next_check_at*1000).toLocaleTimeString();
      }
      return;
    }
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
          button("只读预演", async()=>{
            try {
              const info = await call("panel_action",{action:"preview_wakeup",payload:{id:w.id}});
              notify(info.blocked_reason || info.pending_checks);
            } catch (e) { notify(e.message,"error"); }
          }),
          button("立即检查", () => action("wake_now", { id: w.id })),
          button("取消预约", () => action("cancel_wakeup", { id: w.id })),
        );
        if (w.next_check_at) {
          const info=el("small",(w.blocked_reason||w.pending_checks)+" · 预计复查 ");
          const stamp=el("time",new Date(w.next_check_at*1000).toLocaleTimeString());
          stamp.dataset.wake=w.id;
          info.append(stamp);
          box.append(info);
        }
        box.append(btns);
      }
      $("queue").append(box);
    }
  }

  let scheduled, connected=false, pollPending=false, again=false, idle=0;
  function schedule(delay=0) {
    clearTimeout(scheduled);
    if (connected && !document.hidden) scheduled=setTimeout(poll,delay);
  }
  root.addEventListener("pointerdown",()=>{
    if (idle>1) { idle=0; schedule(1200); }
  });
  document.addEventListener("visibilitychange",()=>{
    root.classList.toggle("suspended",document.hidden);
    if (document.hidden) { reflection?.cancel(); if (drag!==null) endDrag(); }
    idle=0;
    schedule();
  });
  async function poll() {
    if (document.hidden) return;
    if (pollPending) { again=true; return; }
    pollPending=true;
    const gen = generation;
    try {
      const request = { cursor, force_quota: force };
      if (topic) request.conversation_id = Number(topic);
      if (!topic && windowId && !manualPicked)
        request.agy_conversation_id = windowId;
      force = false;
      const data = await call("panel_poll", request);
      if (gen === generation && !document.hidden) {
        idle = data.active_job_id || data.events.length || request.force_quota ||
          data.jobs.some(j=>["running","queued","stopping"].includes(j.status)) ? 0 : Math.min(idle+1,5);
        render(data);
        if (gen === generation) cursor = data.cursor;
      }
    } catch (e) {
      if (gen === generation) notify(e.message, "error");
    } finally {
      pollPending=false;
      schedule(again || gen!==generation ? 0 : [1200,1200,2400,4800,8000,12000][idle]);
      again=false;
    }
  }

  function topicRef() {
    const row = snapshot.topics.find((t) => String(t.id) === topic);
    return { conversation_id: Number(topic), session_uid: row?.session_uid };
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
      target = topicRef();
    const name = $("renameInput").value.trim();
    busy = true;
    $("saveRename").disabled = true;
    try {
      const r = await call("panel_action", {
        action: "rename_conversation",
        payload: { ...target, display_name: name },
      });
      if (gen !== generation) return;
      closeRename();
      notify(
        r.display_name
          ? `已重命名为「${r.display_name}」`
          : "已恢复默认 topic 名称",
      );
    } catch (e) {
      if (gen === generation) notify(e.message, "error");
    } finally {
      busy = false;
      schedule(250);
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
      target = topicRef();
    close();
    busy = true;
    try {
      await call("panel_action", {
        action: "delete_conversation",
        payload: target,
      });
      if (gen !== generation) return;
      draft = false;
      topic = "";
      generation++;
      cursor = 0;
      resetTopicView();
      notify("已删除该对话条目");
    } catch (e) {
      if (gen === generation) notify(e.message, "error");
    } finally {
      busy = false;
      schedule(250);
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
    schedule();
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
      connected=true;
      poll();
      setInterval(()=>{ if (!document.hidden) quota(); },1000);
    })
    .catch((e) => {
      notify(e.message, "error");
    });

  return { poll, applyToolTarget, notify, render };
}
