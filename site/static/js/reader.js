// Reader conveniences: theme, font size, side-by-side original toggle, keyboard/swipe nav, and reading progress.
(() => {
  const root = document.documentElement;
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch {} },
  };

  // Light/dark theme
  document.getElementById("theme")?.addEventListener("click", () => {
    const cur = root.dataset.theme || "light";
    root.dataset.theme = cur === "dark" ? "light" : "dark";
    store.set("pathagar:theme", root.dataset.theme);
  });

  // Text size (অ− / অ+)
  for (const btn of document.querySelectorAll("[data-fs]")) {
    btn.addEventListener("click", () => {
      const now = parseFloat(getComputedStyle(document.body).fontSize);
      const next = Math.min(28, Math.max(14, now + Number(btn.dataset.fs)));
      root.style.setProperty("--fs", `${next}px`);
      store.set("pathagar:fs", String(next));
    });
  }

  // Side-by-side original source toggle
  const srcToggle = document.getElementById("src-toggle");
  if (srcToggle) {
    const sync = () => srcToggle.setAttribute("aria-pressed", String(root.dataset.src === "on"));
    sync();
    srcToggle.addEventListener("click", () => {
      if (root.dataset.src === "on") delete root.dataset.src;
      else root.dataset.src = "on";
      store.set("pathagar:src", root.dataset.src || "off");
      sync();
    });
  }

  // Previous/next navigation via arrow keys and horizontal swipe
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
    const dx = t.clientX - touch.clientX;
    const dy = t.clientY - touch.clientY;
    if (Math.abs(dx) > 90 && Math.abs(dx) > 2.5 * Math.abs(dy)) go(dx < 0 ? "next" : "prev");
    touch = null;
  }, { passive: true });

  // Remember reading position per book
  const book = document.body.dataset.resume;
  if (book) {
    const marks = [...document.querySelectorAll(".pmark")];
    const save = () => {
      const passed = marks.filter((m) => m.getBoundingClientRect().top < 140).at(-1);
      const where = passed ? `#${passed.id}` : "";
      store.set(`pathagar:last:${book}`, JSON.stringify({
        url: location.pathname + where,
        title: document.title,
        mark: passed?.textContent.trim() || "",
        at: Date.now(),
      }));
    };
    save();
    let queued = false;
    addEventListener("scroll", () => {
      if (queued) return;
      queued = true;
      setTimeout(() => { queued = false; save(); }, 500);
    }, { passive: true });
  }

  // Book overview page "Resume reading" button
  const resume = document.getElementById("resume");
  if (resume) {
    try {
      const last = JSON.parse(store.get(`pathagar:last:${resume.dataset.book}`) || "null");
      if (last?.url) {
        resume.href = last.url;
        const bookTitle = document.querySelector("h1")?.textContent;
        const details = [...last.title.split(" — "), last.mark].filter((s) => s && s !== bookTitle).join(" · ");
        resume.querySelector("small").textContent = details;
        resume.hidden = false;
      }
    } catch {}
  }
})();
