import {
  el,
  div,
  span,
  ic,
  btn,
  logo,
  agent,
  svg,
  effortMark,
  copyBtn,
} from "../src/core.js";
import { mount } from "../src/controller.js";
import { fixture } from "./fixture.mjs";
const params = new URLSearchParams(location.search),
  scene = "pages-hero",
  doc = document.documentElement,
  main = document.querySelector("main");
doc.dataset.theme = matchMedia("(prefers-color-scheme: light)").matches
  ? "light"
  : "dark";
main.className = scene;
const panels = [];
function consolePanel() {
  const root = document
    .querySelector("#demo")
    .content.firstElementChild.cloneNode(true);
  const q = (id) => root.querySelector("#" + id);
  const titleEl = root.querySelector(".top strong");
  if (titleEl) titleEl.textContent = "Agy Bridge";
  q("chatTab").textContent = "Live chat";
  q("wakeTab").textContent = "Limits & wake";
  const labels = [
    "Detect 5h resets",
    "Keep awake on AC",
    "Daily warmup",
    "Local time",
  ];
  root
    .querySelectorAll(".setting span")
    .forEach((x, i) => (x.textContent = labels[i]));
  root
    .querySelectorAll(".wake h2")
    .forEach(
      (x, i) =>
        (x.textContent = ["Recovery settings", "Queue", "Recent threads"][i]),
    );
  for (const [k, v] of Object.entries({
    warm: "Check warmup",
    reserve: "Schedule resume",
    autoConfig: "Reset to auto",
    refreshModels: "Refresh catalog",
    delTopic: "Remove topic",
    saveRename: "Save",
    cancelRename: "Cancel",
  }))
    q(k).textContent = v;
  panels.push({ root, effort: q("effort") });
  return div("unit", root);
}
function circuit(paths, w, h, glints = []) {
  const defs = svg("defs", {});
  const layer = svg(
    "svg",
    { class: "circuit", viewBox: "0 0 " + w + " " + h, width: w, height: h },
    defs,
  );
  for (const [i, d] of paths.entries()) {
    const id = "beam" + i;
    defs.append(
      svg(
        "linearGradient",
        { id, x1: "0%", x2: "100%", y1: 0, y2: 0 },
        ...["var(--rail)", "var(--spark)", "var(--wire)", "var(--rail)"].map(
          (c, j) =>
            svg("stop", {
              offset: [0, i % 2 ? 0.66 : 0.34, 0.81, 1][j],
              "stop-color": c,
            }),
        ),
      ),
    );
    for (const y of [-10, -5, 0, 5, 10]) {
      const p = svg("path", {
        d,
        transform: "translate(0 " + y + ")",
        stroke: y ? "var(--rail)" : "url(#" + id + ")",
        "stroke-width": y ? 0.8 : 1.35,
        fill: "none",
        opacity: y ? 0.6 : 1,
      });
      layer.append(p);
    }
    layer.append(
      svg("path", {
        d,
        class: "pulse",
        pathLength: 100,
        "stroke-dasharray": "6 94",
        "stroke-linecap": "round",
        "stroke-width": 1.4,
        fill: "none",
        stroke: "var(--flash)",
      }),
    );
  }
  for (let [x, y] of glints) {
    layer.append(
      svg("circle", {
        cx: x,
        cy: y,
        r: 5.5,
        fill: "var(--base)",
        stroke: "var(--wire)",
      }),
      svg("circle", { cx: x, cy: y, r: 2.6, fill: "var(--flash)" }),
    );
  }
  return layer;
}
function sparkle(x, y, large = false) {
  const a = div("spark" + (large ? " big" : ""), span(""));
  a.style.left = x + "px";
  a.style.top = y + "px";
  return a;
}
function tile(icon, title) {
  return div(
    "tile",
    span("ticon", typeof icon === "string" ? ic(icon, 21) : icon),
    el("b", "", title),
  );
}
if (scene === "pages-hero") {
  const mark = div("wordmark", logo(27), el("b", "", "Agy Bridge"));
  const nav = el(
    "nav",
    "",
    mark,
    ...["Overview", "Architecture", "Install"].map((k, i) =>
      btn(
        "navitem " + (!i ? "current" : ""),
        k,
        () =>
          document
            .querySelector(
              i === 1 ? ".arch" : i === 2 ? "#installation" : "nav",
            )
            .scrollIntoView({
              behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
                ? "instant"
                : "smooth",
            }),
        k,
      ),
    ),
    btn(
      "theme",
      "Switch theme",
      (e) => {
        const day = doc.dataset.theme === "light";
        doc.dataset.theme = day ? "dark" : "light";
        e.currentTarget.replaceChildren(ic(day ? "Sun" : "Moon", 18));
      },
      ic(doc.dataset.theme === "dark" ? "Sun" : "Moon", 18),
    ),
  );
  const repo = el("a", "repo", "GitHub", ic("ArrowUpRight", 15));
  repo.href = "https://github.com/sunshuaibi-web/Agy-codex-bridge";
  repo.target = "_blank";
  repo.rel = "noopener";
  nav.append(repo);
  const h = el(
    "h1",
    "",
    "Two agents.",
    el("br", ""),
    span("silver", "One thread."),
  );
  const copy = copyBtn(
    "git clone https://github.com/sunshuaibi-web/Agy-codex-bridge.git\ncd Agy-codex-bridge\n.\\install.ps1 -DryRun",
    "Copy setup",
  );
  const intro = div(
    "intro",
    div("eyebrow", span("tick", ic("Terminal", 14)), "LOCAL MCP BRIDGE"),
    h,
    el(
      "p",
      "",
      "Connect Antigravity and Codex in one live sidebar. Switch models, review replies and resume work on the same thread.",
    ),
    div(
      "actions",
      copy,
      btn(
        "play",
        "Try the demo",
        () => {
          const { root } = panels[0];
          root.querySelector("#chatTab").click();
          root.scrollIntoView({ block: "nearest" });
          const ticks = [...root.querySelectorAll(".tick:not(:disabled)")];
          const active = ticks.findIndex(
            (t) => t.getAttribute("aria-pressed") === "true",
          );
          const next = ticks[active === 2 ? 3 : 2] || ticks[0];
          if (next) {
            next.scrollIntoView({ block: "nearest" });
            next.click();
          }
        },
        "Try the demo",
        ic("ArrowRight", 16),
      ),
    ),
    div(
      "os",
      ic("ShieldCheck", 15),
      "Windows",
      span("sep"),
      "Local storage",
      span("sep"),
      "MIT",
    ),
  );
  const stage = div(
    "stage",
    div("grid"),
    circuit(
      [
        "M-18 358 H50 Q111 358 111 301 V210 Q111 163 159 163 H250",
        "M400 425 H514 Q567 425 567 367 V297 Q567 244 618 244 H706",
      ],
      675,
      610,
      [
        [111, 265],
        [567, 328],
      ],
    ),
    consolePanel(),
    sparkle(144, 163, true),
    sparkle(531, 425, true),
  );
  const arch = div(
    "arch",
    div("archlabel", span(""), "Inside the bridge", span("")),
  );
  main.append(nav, div("landing", intro, stage), arch);
  const app = fixture(true);
  const demo = mount(app, undefined, undefined, true);
  const info = div("nodeinfo");
  info.setAttribute("aria-live", "polite");
  const nodes = [
    [
      agent(true, 22),
      "Antigravity",
      "Ask Codex from an Antigravity window. A topic and workspace identify the review.",
    ],
    [
      logo(22),
      "MCP Bridge",
      "Local stdio carries the request. SQLite stores the job and public reply. In reverse, Codex calls the agy CLI.",
    ],
    [
      agent(false, 22),
      "Codex",
      "The forward path reuses a local app-server and resumes the bound Codex thread.",
    ],
    [
      ic("Timer", 20),
      "Watchdog",
      "Activity restarts the idle clock. The safety limit still runs from dispatch.",
    ],
    [
      ic("Clock3", 20),
      "5h recovery",
      "Opt in to retry eligible interrupted work after reset, subject to permission checks.",
    ],
  ];
  const graph = div("network");
  function activate(i) {
    const paths = [[0], [0, 1, 2, 3], [1], [2], [3]][i];
    graph
      .querySelectorAll("button")
      .forEach((x, j) => x.setAttribute("aria-pressed", i === j));
    graph.querySelectorAll(".route").forEach((x, j) => {
      x.classList.toggle("chosen", paths.includes(j));
      x.classList.remove("moving");
      void x.getBoundingClientRect();
      if (paths.includes(j)) x.classList.add("moving");
    });
    info.replaceChildren(el("strong", "", nodes[i][1]), span("", nodes[i][2]));
  }
  const lines = svg("svg", {
    class: "routes",
    preserveAspectRatio: "none",
    viewBox: "0 0 1000 180",
    "aria-hidden": true,
  });
  for (const d of [
    "M140 42H500",
    "M500 42H860",
    "M500 42V79Q500 96 480 96H320Q300 96 300 117V146",
    "M500 42V79Q500 96 520 96H680Q700 96 700 117V146",
  ]) {
    lines.append(
      svg(
        "g",
        { class: "route" },
        ...[-5, 5, 0, 0].map((dy, i) =>
          svg("path", {
            d,
            transform: "translate(0 " + dy + ")",
            pathLength: 100,
            class: i === 3 ? "packet" : i === 2 ? "signal" : "outer",
          }),
        ),
      ),
    );
  }
  graph.append(lines);
  nodes.forEach(([icon, label], i) =>
    graph.append(
      btn("tile", label, () => activate(i), span("ticon", icon), label),
    ),
  );
  arch.append(graph, info);
  activate(1);
  const grid = div("features");
  function feature(cl, icon, title, description, widget) {
    const card = div(
      "feature " + cl,
      ic(icon, 22),
      el("h2", "", title),
      el("p", "", description),
      widget,
    );
    card.onpointermove = (e) => {
      const r = card.getBoundingClientRect();
      card.style.setProperty("--x", e.clientX - r.x + "px");
      card.style.setProperty("--y", e.clientY - r.y + "px");
    };
    grid.append(card);
  }
  const timeline = div("sample");
  for (const [i, label] of ["Antigravity", "Codex"].entries()) {
    const msg = el(
      "details",
      "",
      el("summary", "", agent(!i), label, ic("ChevronDown", 14)),
      el(
        "p",
        "",
        i
          ? "Retry with the same identifier and compare job IDs."
          : "How can we check for duplicates?",
      ),
    );
    timeline.append(msg);
  }
  feature(
    "small",
    "MessagesSquare",
    "Live conversation",
    "Open either side of a review. The sidebar above runs on sample data.",
    timeline,
  );
  const slider = div("track", span("stepthumb")),
    slots = div("slots");
  slider.append(slots);
  const levels = ["low", "medium", "high", "xhigh", "max", "ultra"];
  levels.forEach((l, i) =>
    slots.append(
      btn(
        "step",
        l,
        () => {
          slider.style.setProperty("--pos", i);
          Array.from(slots.children).forEach((n, j) =>
            n.setAttribute("aria-checked", i === j),
          );
        },
        effortMark(l, 16),
        l,
      ),
    ),
  );
  slots.setAttribute("role", "radiogroup");
  for (const b of slots.children) b.setAttribute("role", "radio");
  slots.children[2].click();
  feature(
    "large",
    "Cpu",
    "Effort control",
    "Try all six steps. In the panel, each model decides which levels are available.",
    slider,
  );
  const clock = el("b", "timer", "182 s"),
    meter = div("elapsed"),
    beat = btn(
      "done",
      "Heartbeat",
      () => {
        clock.textContent = "300 s";
        meter.style.transform = "scaleX(1)";
        clearInterval(beat.interval);
        let seconds = 300;
        beat.interval = setInterval(() => {
          clock.textContent = --seconds + " s";
          meter.style.transform = "scaleX(" + seconds / 300 + ")";
          if (seconds <= 0) clearInterval(beat.interval);
        }, 1000);
      },
      ic("Activity", 15),
      "Send heartbeat",
    );
  feature(
    "large",
    "Activity",
    "Idle watchdog",
    "Reset the 300-second idle timer. The one-hour wall clock keeps running.",
    div("sim", div("line", clock, beat), div("rail", meter)),
  );
  const recovery = btn(
    "trigger",
    "Simulate recovery",
    () => {
      const on = recovery.getAttribute("aria-pressed") !== "true";
      recovery.setAttribute("aria-pressed", on);
      recovery.lastChild.textContent = on
        ? "Reset check scheduled"
        : "Simulate recovery";
    },
    ic("RefreshCw"),
    span("", "Simulate recovery"),
  );
  feature(
    "small",
    "Clock3",
    "5h recovery",
    "Schedule a retry after quota reset. Automatic detection starts off.",
    recovery,
  );
  const scripts = [
    "git clone https://github.com/sunshuaibi-web/Agy-codex-bridge.git\ncd Agy-codex-bridge\n.\\install.ps1 -DryRun\n.\\install.ps1\npython doctor.py",
    "Review docs/INSTALL_FOR_AGENTS.md in the Agy-codex-bridge checkout. Inspect dependencies, preview the setup, report conflicts, then install with my approval and run python doctor.py.",
    "Back up both configs. Copy plugin/ into the Antigravity plugin directory. Resolve the MCP template paths and add the reverse server from the README to Codex config.toml. Run python doctor.py and restart both clients.",
  ];
  const terminal = div("terminal"),
    selectors = div("tabs", span("thumb")),
    source = el("pre", "");
  terminal.id = "installation";
  function pick(i) {
    selectors.style.setProperty("--tab", i);
    Array.from(selectors.querySelectorAll("button")).forEach((b, j) =>
      b.setAttribute("aria-selected", i === j),
    );
    source.textContent = scripts[i];
    terminal.querySelector(".copy")?.remove();
    terminal.append(copyBtn(scripts[i], "Copy"));
  }
  ["PowerShell", "Agent", "Manual"].forEach((s, i) =>
    selectors.append(btn("", s, () => pick(i), s)),
  );
  terminal.append(el("h2", "", "Install on Windows"), selectors, source);
  pick(0);
  main.append(
    grid,
    terminal,
    el(
      "footer",
      "",
      "Agy Bridge   /   Local demonstration   ·   No live requests",
    ),
  );
}
