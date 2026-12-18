import {
  createElement,
  ChevronDown,
  ChevronsUpDown,
  ChevronRight,
  Command,
  Check,
  Copy,
  MessagesSquare,
  Activity,
  RotateCcw,
  MoreHorizontal,
  Square,
  ArrowUpRight,
  ArrowRight,
  Sun,
  Moon,
  Search,
  SlidersHorizontal,
  Pencil,
  Trash2,
  RefreshCw,
  GitBranch,
  Box,
  Clock3,
  Terminal,
  Layers,
  Folder,
  Link2,
  Cpu,
  CircleCheck,
  ShieldCheck,
  LockKeyhole,
  Ellipsis,
  MessageSquareText,
  FileCode2,
  Plus,
  CheckCheck,
  ArrowLeftRight,
  X,
  Timer,
  CodeXml,
  Radio,
  CornerDownLeft,
  PanelRight,
  Settings2,
  PlugZap,
  Workflow,
  Orbit,
  PanelTop,
  Keyboard,
  Unplug,
  ScanLine,
} from "lucide";
import {
  autoUpdate,
  computePosition,
  offset,
  shift,
  flip,
  size,
} from "@floating-ui/dom";
const icons = {
  ChevronDown,
  ChevronsUpDown,
  ChevronRight,
  Command,
  Check,
  Copy,
  MessagesSquare,
  Activity,
  RotateCcw,
  MoreHorizontal,
  Square,
  ArrowUpRight,
  ArrowRight,
  Sun,
  Moon,
  Search,
  SlidersHorizontal,
  Pencil,
  Trash2,
  RefreshCw,
  GitBranch,
  Box,
  Clock3,
  Terminal,
  Layers,
  Folder,
  Link2,
  Cpu,
  CircleCheck,
  ShieldCheck,
  LockKeyhole,
  Ellipsis,
  MessageSquareText,
  FileCode2,
  Plus,
  CheckCheck,
  ArrowLeftRight,
  X,
  Timer,
  CodeXml,
  Radio,
  CornerDownLeft,
  PanelRight,
  Settings2,
  PlugZap,
  Workflow,
  Orbit,
  PanelTop,
  Keyboard,
  Unplug,
  ScanLine,
};
export function el(tag, cl, ...kids) {
  const e = document.createElement(tag);
  e.className = cl;
  e.append(...kids);
  return e;
}
export const div = (cl, ...kids) => el("div", cl, ...kids),
  span = (cl, ...kids) => el("span", cl, ...kids);
export const ic = (k, n = 16) =>
  createElement(icons[k], {
    width: n,
    height: n,
    "stroke-width": 1.65,
    "aria-hidden": "true",
  });
export function btn(c, label, fn, ...kids) {
  const b = el("button", c, ...kids);
  b.title = label;
  b.setAttribute("aria-label", label);
  b.onclick = fn;
  return b;
}
export function svg(n, attrs, ...kids) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", n);
  for (const k in attrs) s.setAttribute(k, attrs[k]);
  s.append(...kids);
  return s;
}
let serial = 0;
export function logo(n = 25) {
  const id = "metal" + ++serial;
  return svg(
    "svg",
    {
      width: n,
      height: n,
      viewBox: "0 0 32 32",
      fill: "none",
      "aria-hidden": true,
    },
    svg(
      "defs",
      {},
      svg(
        "linearGradient",
        { id, x1: "20%", y1: 0, x2: "80%", y2: "100%" },
        ...["var(--brand1)", "var(--brand2)", "var(--brand1)"].map((c, i) =>
          svg("stop", { offset: i / 2, "stop-color": c }),
        ),
      ),
    ),
    svg("path", {
      d: "M1 20 11 4Q12 2 15 2H26L21 9H15L7 22H2Q0 22 1 20ZM31 12 21 28Q20 30 17 30H6L11 23H17L25 10H30Q32 10 31 12Z",
      fill: "url(#" + id + ")",
    }),
    svg("path", { d: "M10 20 15.5 11H22L16.5 20Z", fill: "var(--brand1)" }),
  );
}
export function agent(agy, n = 17) {
  return svg(
    "svg",
    {
      width: n,
      height: n,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": 2.2,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": true,
    },
    svg("path", {
      d: agy
        ? "M2 18Q6 18 9.5 7Q12 1 14.5 7Q18 18 22 18M10 16Q12 14 14 16"
        : "M4 7L10 12 4 17M12 18H20",
    }),
  );
}
export function copyBtn(source, label = "复制") {
  const title = span("", label),
    b = btn(
      "copy",
      "Copy",
      async () => {
        let ok = false;
        try {
          await navigator.clipboard.writeText(source);
          ok = true;
        } catch {
          const tmp = el("textarea", "temp");
          tmp.value = source;
          document.body.append(tmp);
          tmp.select();
          try {
            ok = document.execCommand("copy");
          } catch {}
          tmp.remove();
          b.focus({ preventScroll: true });
        }
        b.classList.toggle("copied", ok);
        title.textContent = ok
          ? label === "复制"
            ? "已复制"
            : "Copied"
          : "Select text";
        clearTimeout(b.timer);
        b.timer = setTimeout(() => {
          title.textContent = label;
          b.classList.remove("copied");
        }, 1800);
      },
      span("swap", ic("Copy", 14), ic("Check", 14)),
      title,
    );
  return b;
}
export const levels = ["low", "medium", "high", "xhigh", "max", "ultra"];
export function bars(v, cl = "mini") {
  return span(
    "bars " + cl,
    ...levels.map((l, i) => {
      let b = el("i", i <= levels.indexOf(v) ? "lit" : "");
      b.style.setProperty("--i", i);
      return b;
    }),
  );
}
export function ring(value) {
  return svg(
    "svg",
    {
      width: 32,
      height: 32,
      viewBox: "0 0 36 36",
      fill: "none",
      "aria-hidden": true,
    },
    svg("circle", {
      cx: 18,
      cy: 18,
      r: 14.3,
      stroke: "var(--track)",
      "stroke-width": 3,
    }),
    svg("circle", {
      cx: 18,
      cy: 18,
      r: 14.3,
      stroke: "currentColor",
      "stroke-width": 3,
      "stroke-linecap": "round",
      pathLength: 100,
      "stroke-dasharray": value + " 100",
      transform: "rotate(-90 18 18)",
    }),
    svg("circle", { cx: 18, cy: 18, r: 3.2, fill: "currentColor" }),
  );
}
export function wave() {
  return span(
    "wave",
    ...[5, 10, 17, 8, 14, 7, 4].map((v, i) => {
      let bar = el("i", "");
      bar.style.cssText =
        "height:" + v + "px;animation-delay:-" + i * 137 + "ms";
      return bar;
    }),
  );
}
