// Home page: title and full-text search (Pagefind, baseURL-safe), language filter, and "continue reading".
(() => {
  const bnNum = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

  // Search
  const form = document.getElementById("search");
  const input = document.getElementById("q");
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  const found = document.getElementById("found");
  const titleHits = document.getElementById("title-hits");
  const books = [...document.querySelectorAll("a[data-book]")];
  const titleOf = (a) => a.querySelector(".t").firstChild.textContent;
  const pagefindPath = form.dataset.pagefindPath || "/pagefind/pagefind.js";

  // Book titles (Bangla or original) that contain the query, found at once from the list on the page.
  function matchTitles(q) {
    const ul = titleHits.querySelector("ul");
    const needle = q.trim().toLowerCase();
    const hits = needle ? books.filter((a) => a.dataset.name.toLowerCase().includes(needle)) : [];
    ul.replaceChildren(...hits.map((a) => {
      const li = a.closest("li").cloneNode(true);
      li.hidden = false;
      li.querySelector("a").removeAttribute("data-book"); // so "continue reading" never picks the copy
      return li;
    }));
    titleHits.hidden = hits.length === 0;
  }

  let pagefind, timer, seq = 0;
  // A failed load is forgotten, so the next search tries again (e.g. after a dropped connection).
  const load = () => (pagefind ??= import(pagefindPath).catch((e) => { pagefind = undefined; throw e; }));

  async function run(q) {
    const mine = ++seq; // a slower earlier query must not overwrite a newer one
    list.replaceChildren();
    matchTitles(q);
    found.hidden = !q.trim();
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
        p.innerHTML = r.excerpt; // excerpt of our own built pages, with Pagefind's <mark> around matches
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
  input.addEventListener("focus", () => load().catch(() => {}), { once: true }); // warm up; run() reports a failure
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run(input.value), 250); });
  form.addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(timer); run(input.value); input.blur(); }); // Enter / mobile "Go"
  const focusSearch = () => location.hash === "#q" && input.focus();
  focusSearch();
  addEventListener("hashchange", focusSearch); // header search button while already on the home page

  // Tabs: বই, প্রবন্ধ, ভিডিও. The hash keeps the choice across reload and back.
  const tabs = [...document.querySelectorAll(".tabs a")];
  const showTab = () => {
    if (location.hash === "#q") return; // header search button: leave the tab as it is
    const current = tabs.find((a) => a.hash === location.hash) || tabs[0];
    for (const a of tabs) {
      a.setAttribute("aria-current", String(a === current));
      document.getElementById(`tab-${a.hash.slice(1)}`).hidden = a !== current;
    }
  };
  showTab();
  addEventListener("hashchange", showTab);

  // Language filter
  const pills = [...document.querySelectorAll(".filters [data-lang]")];
  const authors = [...document.querySelectorAll("#tab-books details.author")];
  for (const pill of pills) {
    pill.addEventListener("click", () => {
      const lang = pill.dataset.lang;
      for (const p of pills) p.setAttribute("aria-pressed", String(p === pill));
      for (const sec of authors) {
        let visible = 0;
        for (const li of sec.querySelectorAll("li[data-lang]")) {
          li.hidden = lang !== "all" && li.dataset.lang !== lang;
          if (!li.hidden) visible++;
        }
        sec.hidden = visible === 0;
      }
    });
  }

  // Continue reading: reader.js saves pathagar:last:<book id> = {url, title, mark, at}. Show the 3 most recently read books.
  const cont = document.getElementById("continue");
  const read = (id) => { try { return JSON.parse(localStorage.getItem(`pathagar:last:${id}`) || "null"); } catch { return null; } };
  const seen = books
    .map((a) => ({ a, last: read(a.dataset.book) }))
    .filter((x) => typeof x.last?.url === "string" && typeof x.last.title === "string")
    .sort((x, y) => (y.last.at || 0) - (x.last.at || 0))
    .slice(0, 3);
  for (const { a, last } of seen) {
    const li = document.createElement("li");
    const link = Object.assign(document.createElement("a"), { href: last.url });
    const t = Object.assign(document.createElement("span"), { className: "t", textContent: titleOf(a) });
    const where = [...last.title.split(" · ")[0].split(" — "), a.closest("#tab-books") ? last.mark : ""].filter((s) => s && !a.dataset.name.includes(s)).join(", ");
    if (where) t.append(Object.assign(document.createElement("small"), { textContent: where }));
    link.append(t);
    li.append(link);
    cont.querySelector("ul").append(li);
  }
  cont.hidden = seen.length === 0;
})();
