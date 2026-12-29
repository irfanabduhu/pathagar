// Reader conveniences. Every preference lives only in this browser's localStorage.
(() => {
  const root = document.documentElement;
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: preference just isn't remembered */ } },
  };

  // Theme: "auto" follows the phone or computer; the others are fixed.
  const themes = [...document.querySelectorAll("[data-theme-pick]")];
  const syncTheme = () => {
    const cur = root.dataset.theme || "auto";
    for (const b of themes) b.setAttribute("aria-checked", String(b.dataset.themePick === cur));
  };
  for (const b of themes) b.addEventListener("click", () => {
    const t = b.dataset.themePick;
    if (t === "auto") delete root.dataset.theme;
    else root.dataset.theme = t;
    store.set("pathagar:theme", t);
    syncTheme();
  });
  syncTheme();

  // Text size
  for (const btn of document.querySelectorAll("[data-fs]")) {
    btn.addEventListener("click", () => {
      const now = parseFloat(getComputedStyle(document.body).fontSize);
      const next = Math.min(28, Math.max(14, now + Number(btn.dataset.fs)));
      root.style.setProperty("--fs", `${next}px`);
      store.set("pathagar:fs", String(next));
    });
  }

  // Original text beside the translation
  const src = document.getElementById("src-toggle");
  const syncSrc = () => src?.setAttribute("aria-checked", String(root.dataset.src === "on"));
  syncSrc();
  src?.addEventListener("click", () => {
    if (root.dataset.src === "on") delete root.dataset.src;
    else root.dataset.src = "on";
    store.set("pathagar:src", root.dataset.src || "off");
    syncSrc();
  });

  // The top bar steps aside while reading down and comes back on the way up; a thin line shows how far through the page.
  const bar = document.getElementById("bar");
  const progress = document.getElementById("progress");
  let lastY = scrollY, ticking = false;
  addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      const y = scrollY;
      if (Math.abs(y - lastY) > 6) bar.classList.toggle("away", y > lastY && y > 80);
      lastY = y;
      const max = root.scrollHeight - innerHeight;
      progress.style.transform = `scaleX(${max > 0 ? Math.min(1, y / max) : 0})`;
      ticking = false;
    });
  }, { passive: true });

  // Book panels: a link inside closes its panel; the contents opens at the part being read.
  for (const pop of document.querySelectorAll("[popover]")) pop.addEventListener("click", (e) => { if (e.target.closest("a")) pop.hidePopover(); });
  const toc = document.getElementById("toc");
  toc?.addEventListener("toggle", (e) => {
    if (e.newState !== "open") return;
    const page = [...document.querySelectorAll(".pmark")].filter((m) => m.getBoundingClientRect().top < 140).at(-1)?.id.slice(2);
    const parts = [...toc.querySelectorAll("li[data-page]")];
    for (const li of parts) li.removeAttribute("aria-current");
    const now = page ? parts.filter((li) => +li.dataset.page <= +page).at(-1) : null;
    now?.setAttribute("aria-current", "true");
    (now ?? toc.querySelector("li[aria-current]"))?.scrollIntoView({ block: "center" });
  });

  // Previous/next with arrow keys and horizontal swipe; targets are the pager's rel links.
  const go = (rel) => {
    const a = document.querySelector(`a[rel="${rel}"]`);
    if (a) location.href = a.href;
  };
  addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.key === "ArrowLeft") go("prev");
    if (e.key === "ArrowRight") go("next");
  });
  let touch = null;
  addEventListener("touchstart", (e) => { touch = e.touches.length === 1 ? e.touches[0] : null; }, { passive: true });
  addEventListener("touchend", (e) => {
    if (!touch || String(getSelection())) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - touch.clientX, dy = t.clientY - touch.clientY;
    if (Math.abs(dx) > 90 && Math.abs(dx) > 2.5 * Math.abs(dy)) go(dx < 0 ? "next" : "prev");
    touch = null;
  }, { passive: true });

  // Remember reading position per book (the book page's "continue" button and the home page's "continue reading").
  // document.title is "<where> — <book> · <site>"; the site name is dropped.
  const where = () => document.title.split(" · ")[0];
  const book = document.body.dataset.resume;
  if (book) {
    const marks = [...document.querySelectorAll(".pmark")];
    const save = () => {
      const passed = marks.filter((m) => m.getBoundingClientRect().top < 140).at(-1);
      store.set(`pathagar:last:${book}`, JSON.stringify({ url: location.pathname + (passed ? `#${passed.id}` : ""), title: where(), mark: passed?.textContent.trim() || "", at: Date.now() }));
    };
    save();
    let queued = false;
    addEventListener("scroll", () => {
      if (queued) return;
      queued = true;
      setTimeout(() => { queued = false; save(); }, 500);
    }, { passive: true });
  }
  const resume = document.getElementById("resume");
  if (resume) {
    try {
      const last = JSON.parse(store.get(`pathagar:last:${resume.dataset.book}`) || "null");
      if (last?.url) {
        resume.href = last.url;
        const title = resume.dataset.title; // the label shows where, not the book's own title again
        resume.querySelector("small").textContent = [...last.title.split(" · ")[0].split(" — "), last.mark].filter((s) => s && s !== title).join(", ");
        resume.hidden = false;
      }
    } catch { /* corrupt entry: just don't offer resume */ }
  }
})();
