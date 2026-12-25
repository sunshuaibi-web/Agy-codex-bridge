// Decorations never wrap selectable content or change pointer hit boxes.
export function mountMotion(panel) {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const enabled = () => !document.hidden && !reduced.matches;
  const visible = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries)
      target.classList.toggle("fxOut", !isIntersecting);
  });
  const size = new ResizeObserver((entries) => {
    for (const { target, contentRect } of entries)
      target.classList.toggle("tall", contentRect.height > 900);
  });
  function watch(node) {
    visible.observe(node);
    if (node.matches("article")) size.observe(node);
  }
  function forget(node) {
    visible.unobserve(node);
    size.unobserve(node);
  }
  watch(panel.querySelector("#applyConfig"));

  // Rotate only the backing plate and its artwork. Text and range coordinates stay flat.
  let frame = 0,
    plate,
    point;
  function resetPlate() {
    cancelAnimationFrame(frame);
    frame = 0;
    if (!plate) return;
    plate.classList.remove("fxHover");
    for (const key of ["rx", "ry", "ix", "iy", "px", "py"]) plate.style.removeProperty("--" + key);
    plate = null;
  }
  function track() {
    frame = 0;
    const box = plate.getBoundingClientRect();
    if (!box.width || !box.height) return resetPlate();
    const axis = (t) => Math.max(-1, Math.min(1, t * 2 - 1));
    const x = axis((point.clientX - box.left) / box.width);
    const y = axis((point.clientY - box.top) / box.height);
    plate.classList.add("fxHover");
    for (const [key, value] of Object.entries({
      px: (x + 1) * 50 + "%",
      py: (y + 1) * 50 + "%",
      rx: -y * 2.2 + "deg",
      ry: x * 2.2 + "deg",
      ix: x + "px",
      iy: y + "px",
    }))
      plate.style.setProperty("--" + key, value);
  }
  for (const el of panel.querySelectorAll("#deck,#quota")) {
    el.addEventListener("pointermove", (event) => {
      if (event.pointerType === "touch" || event.buttons || !enabled()) return;
      plate = el;
      point = event;
      frame ||= requestAnimationFrame(track);
    });
    el.addEventListener("pointerleave", resetPlate);
    el.addEventListener("pointerdown", resetPlate);
  }

  // Keep one-shot effects outside buttons: several controls own their child list.
  const overlays = new Set();
  function overlay(rect, radius, style) {
    const el = document.createElement("span");
    el.className = style;
    el.setAttribute("aria-hidden", "true");
    Object.assign(el.style, {
      left: rect.left + "px",
      top: rect.top + "px",
      width: rect.width + "px",
      height: rect.height + "px",
      borderRadius: radius,
    });
    document.body.append(el);
    overlays.add(el);
    return el;
  }
  function animate(el, frames, duration, target = el) {
    const anim = target.animate(frames, { duration, easing: "cubic-bezier(.16,.56,.33,1)" });
    anim.onfinish = anim.oncancel = () => {
      overlays.delete(el);
      el.remove();
    };
  }
  function ripple(button, event) {
    const r = button.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const x = event.detail ? event.clientX - r.left : r.width / 2;
    const y = event.detail ? event.clientY - r.top : r.height / 2;
    const clip = overlay(r, getComputedStyle(button).borderRadius, "fxPulse");
    const size = 2.35 * Math.hypot(Math.max(x, r.width - x), Math.max(y, r.height - y));
    const light = document.documentElement.dataset.theme === "light";
    const inverse = button.matches("#applyConfig,.tabs button[aria-selected=true]");
    const disk = document.createElement("span");
    Object.assign(disk.style, {
      width: size + "px",
      height: size + "px",
      left: x - size / 2 + "px",
      top: y - size / 2 + "px",
    });
    disk.style.setProperty("--waveColor", light !== inverse ? "#6836ef" : "#e1d1ff");
    clip.append(disk);
    animate(
      clip,
      [
        { opacity: 0.34, transform: "scale(.025)" },
        { opacity: 0, transform: "scale(1)" },
      ],
      440,
      disk,
    );
  }
  function sparks(anchor) {
    if (!enabled()) return;
    const b = anchor.getBoundingClientRect();
    if (!b.width || b.bottom < 0 || b.top > innerHeight) return;
    for (let i = 0; i < 6; i++) {
      const angle = ((i + 0.32) * Math.PI) / 3,
        diameter = 2.1 - 0.6 * (i % 2),
        distance = 17 + (i % 3) * 3;
      const particle = overlay(
        {
          left: b.left + (b.width - diameter) / 2,
          top: b.top + (b.height - diameter) / 2,
          width: diameter,
          height: diameter,
        },
        "50%",
        "fxDot",
      );
      particle.style.color = i % 2 ? "var(--hot)" : "var(--uv)";
      const pose = (k, s) => {
        const dx = Math.cos(angle) * (b.width * 0.39 + distance * k);
        const dy = Math.sin(angle) * (b.height * 0.4 + distance * k);
        return "translate(" + dx + "px," + dy + "px) scale(" + s + ")";
      };
      animate(
        particle,
        [
          { opacity: 0, transform: pose(0, 0.35) },
          { opacity: 1, offset: 0.2, transform: pose(0.3, 1) },
          { opacity: 0, transform: pose(1, 0.27) },
        ],
        480,
      );
    }
  }

  // CSS controls translate. Animate scale independently of the selected slot.
  const cursor = panel.querySelector(".cursor"),
    thumb = panel.querySelector(".thumb");
  let spring,
    lastMove = 0;
  function squeeze(el, values, duration, hold = false) {
    if (!enabled()) return;
    const initial = getComputedStyle(el).scale;
    spring?.cancel();
    const shape = (v) => 1 + v * (el === thumb ? 0.75 : 1) + " " + (1 - v * 1.35);
    spring = el.animate(
      { scale: [initial, ...values.map(shape)] },
      { duration, fill: hold ? "forwards" : "none" },
    );
  }
  function release(el) {
    squeeze(el, [0.075, -0.051, 0.025, -0.01, 0.004, 0], 465);
  }
  const tabs = panel.querySelector(".tabs");
  tabs.addEventListener("pointerdown", (e) => {
    if (e.isPrimary && !e.button) squeeze(thumb, [0.072, 0.048], 165, true);
  });
  document.addEventListener("pointerup", (e) => {
    if (
      e.isPrimary &&
      spring?.effect.target === thumb &&
      spring.effect.getTiming().fill === "forwards"
    )
      release(thumb);
  });
  document.addEventListener(
    "click",
    (event) => {
      const b = event.target.closest("button:not(:disabled)");
      if (!enabled() || !b || b.closest(".ruler")) return;
      if (event.isTrusted) ripple(b, event);
      if (!event.detail && tabs.contains(b)) release(thumb);
    },
    true,
  );
  function clear() {
    resetPlate();
    spring?.cancel();
    for (const el of overlays) el.remove();
    overlays.clear();
  }
  window.addEventListener("blur", clear);
  document.addEventListener("pointercancel", clear);
  document.addEventListener("visibilitychange", clear);
  reduced.addEventListener("change", clear);
  return {
    watch,
    forget,
    sparks,
    press: () => squeeze(cursor, [0.072, 0.048], 165, true),
    drag(event) {
      if (event.timeStamp - lastMove < 90) return;
      lastMove = event.timeStamp;
      squeeze(
        cursor,
        [0.035 + 0.054 * Math.min(1, Math.abs(event.movementX) / 14), 0.035],
        190,
        true,
      );
    },
    settle: () => release(cursor),
  };
}
