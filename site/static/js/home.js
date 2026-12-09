// Home page: Pagefind search (baseURL-safe), language filter pills, and "Continue reading".
(() => {
  const bnNum = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

  // Full-text search via Pagefind
  const form = document.getElementById("search");
  const input = document.getElementById("q");
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  const pagefindPath = form?.dataset.pagefindPath || "/pagefind/pagefind.js";
  let pagefind;
  let timer;
  let seq = 0;

  const load = () => (pagefind ??= import(pagefindPath).catch((e) => { pagefind = undefined; throw e; }));

  async function run(q) {
    const mine = ++seq;
    list.replaceChildren();
    if (!q.trim()) { status.textContent = ""; return; }
    status.textContent = "খোঁজা হচ্ছে…";
    try {
      const search = await (await load()).search(q);
      const top = await Promise.all(search.results.slice(0, 20).map((r) => r.data()));
      if (mine !== seq) return;
      status.textContent = search.results.length
        ? `${bnNum(search.results.length)}টি পৃষ্ঠা পাওয়া গেছে${search.results.length > 20 ? ", প্রথম ২০টি দেখানো হলো" : ""}`
        : "কিছু পাওয়া যায়নি।";
      for (const r of top) {
        const li = document.createElement("li");
        li.append(Object.assign(document.createElement("a"), { href: r.url, textContent: r.meta.title }));
        const p = document.createElement("p");
        p.innerHTML = r.excerpt;
        li.append(p);
        list.append(li);
      }
    } catch (e) {
      console.error("search failed", e);
      if (mine === seq) {
        status.textContent = location.hostname === "localhost" || location.hostname === "127.0.0.1"
          ? "সার্চ ইনডেক্স শুধু পূর্ণ বিল্ডে থাকে (make build)।"
          : "খোঁজা যাচ্ছে না। সংযোগ দেখে আবার চেষ্টা করুন।";
      }
    }
  }

  if (input && form) {
    input.addEventListener("focus", () => load().catch(() => {}), { once: true });
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run(input.value), 250); });
    form.addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(timer); run(input.value); input.blur(); });
    const focusSearch = () => location.hash === "#search" && input.focus();
    focusSearch();
    addEventListener("hashchange", focusSearch);
  }

  // Language filter pills
  const pills = [...document.querySelectorAll(".pill[data-lang]")];
  const authorSections = [...document.querySelectorAll("section.author")];
  for (const pill of pills) {
    pill.addEventListener("click", () => {
      const lang = pill.dataset.lang;
      pills.forEach((p) => p.classList.toggle("active", p === pill));
      for (const sec of authorSections) {
        let visible = 0;
        for (const li of sec.querySelectorAll("li[data-lang]")) {
          const match = lang === "all" || li.dataset.lang === lang;
          li.hidden = !match;
          if (match) visible++;
        }
        sec.hidden = visible === 0;
      }
    });
  }

  // Continue reading: show up to 3 most recently read books
  const cont = document.getElementById("continue");
  if (cont) {
    const read = (id) => { try { return JSON.parse(localStorage.getItem(`pathagar:last:${id}`) || "null"); } catch { return null; } };
    const seen = [...document.querySelectorAll("a[data-book]")]
      .map((a) => ({ a, last: read(a.dataset.book) }))
      .filter((x) => typeof x.last?.url === "string" && typeof x.last.title === "string")
      .sort((x, y) => (y.last.at || 0) - (x.last.at || 0))
      .slice(0, 3);
    for (const { a, last } of seen) {
      const li = document.createElement("li");
      li.append(Object.assign(document.createElement("a"), { href: last.url, textContent: a.textContent }));
      const where = [...last.title.split(" — "), last.mark].filter((s) => s && s !== a.textContent).join(" · ");
      if (where) li.append(Object.assign(document.createElement("small"), { className: "note", textContent: ` — ${where}` }));
      cont.querySelector("ul").append(li);
    }
    cont.hidden = seen.length === 0;
  }
})();
