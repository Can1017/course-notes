const THEMES = {
  indigo: {
    ink: "var(--indigo-ink)", soft: "var(--indigo-soft)", wash: "var(--indigo-wash)",
    feat: "var(--indigo-feat)", cover: "var(--indigo-cover)", cover2: "var(--indigo-cover-2)", accent: "var(--indigo-accent)"
  },
  crimson: {
    ink: "var(--crimson-ink)", soft: "var(--crimson-soft)", wash: "var(--crimson-wash)",
    feat: "var(--crimson-feat)", cover: "var(--crimson-cover)", cover2: "var(--crimson-cover-2)", accent: "var(--crimson-accent)"
  },
  jade: {
    ink: "var(--jade-ink)", soft: "var(--jade-soft)", wash: "var(--jade-wash)",
    feat: "var(--jade-feat)", cover: "var(--jade-cover)", cover2: "var(--jade-cover-2)", accent: "var(--jade-accent)"
  },
  teal: {
    ink: "var(--teal-ink)", soft: "var(--teal-soft)", wash: "var(--teal-wash)",
    feat: "var(--teal-feat)", cover: "var(--teal-cover)", cover2: "var(--teal-cover-2)", accent: "var(--teal-accent)"
  },
  amber: {
    ink: "var(--amber-ink)", soft: "var(--amber-soft)", wash: "var(--amber-wash)",
    feat: "var(--amber-feat)", cover: "var(--amber-cover)", cover2: "var(--amber-cover-2)", accent: "var(--amber-accent)"
  },
  plum: {
    ink: "var(--plum-ink)", soft: "var(--plum-soft)", wash: "var(--plum-wash)",
    feat: "var(--plum-feat)", cover: "var(--plum-cover)", cover2: "var(--plum-cover-2)", accent: "var(--plum-accent)"
  }
};

const SUN_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';
const MOON_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>';

let DATA = null;
let SEARCH_INDEX = null;
let searchIndexPromise = null;
let searchHits = [];
let searchActiveIdx = -1;
let activeCategory = "all";
let selectedCourseId = "";
let query = "";

// Reader state
let readerOpen = false;
let curCourse = null;
let curDoc = null;
let curMode = "web"; // "web" | "pdf"
let pendingSectionId = "";
let pendingPdfPage = 0;
let activeSectionId = "";
let webLoadToken = 0;
let pdfLoadToken = 0;
let webAbortCtrl = null;
let proseSize = parseInt(localStorage.getItem("notes-prose-size") || "16", 10);
let tocWidth = parseInt(localStorage.getItem("notes-toc-width") || "256", 10);
let articleCache = new Map();
let tocObserver = null;
let widthObserver = null;

// PDF.js Book Desk state
let pdfjsLibPromise = null;
let pdfDoc = null;
let pdfDocUrl = "";
let pdfViewMode = window.innerWidth >= 960 ? "spread" : "stream"; // "spread" | "stream"
let pdfFitMode = "width"; // "width" (comfortable readable size) | "page" (whole page in view)
let pdfTocOpen = window.innerWidth >= 1024;
let pdfOutlineItems = [];
let pdfPage = 1;
let pdfZoom = 1.0;
let pdfNightPaper = true;
let pdfRenderToken = 0;
let streamObserver = null;
let streamScrollCleanup = null;
let pdfResizeTimer = null;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function themeStyle(key) {
  const t = THEMES[key] || THEMES.indigo;
  return `--c-ink:${t.ink};--c-soft:${t.soft};--c-wash:${t.wash};--c-feat:${t.feat};--c-cover:${t.cover};--c-cover-2:${t.cover2};--c-accent:${t.accent};`;
}
function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.remove("show"), 2000);
}
function syncThemeButtons() {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  const icon = isDark ? SUN_SVG : MOON_SVG;
  document.getElementById("theme-toggle").innerHTML = icon;
  document.getElementById("reader-theme-toggle").innerHTML = icon;
  const nightWrap = document.getElementById("pdf-night-wrap");
  nightWrap.style.display = isDark ? "inline-flex" : "none";
  const nightBtn = document.getElementById("pdf-night-toggle");
  nightBtn.textContent = pdfNightPaper ? "护眼夜读" : "原色纸页";
  nightBtn.classList.toggle("active", pdfNightPaper);
  document.getElementById("pdf-desk").classList.toggle("night-paper", pdfNightPaper);
}
function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("notes-theme", next);
  syncThemeButtons();
}

function shortBookTitle(doc) {
  const parts = doc.title.split("·").map(s => s.trim());
  if (parts.length >= 2) return `${esc(parts[0])}<br/>${esc(parts.slice(1).join(" · "))}`;
  return esc(doc.title);
}

function syncTopRule() {
  const rule = document.getElementById("top-rule");
  if (!rule || !DATA || !DATA.courses.length) return;
  if (selectedCourseId) {
    const c = DATA.courses.find(x => x.id === selectedCourseId);
    if (c) {
      const t = THEMES[c.theme] || THEMES.indigo;
      rule.style.background = t.ink;
      return;
    }
  }
  const n = DATA.courses.length;
  const stops = DATA.courses.map((c, i) => {
    const t = THEMES[c.theme] || THEMES.indigo;
    const s = ((i / n) * 100).toFixed(2);
    const e = (((i + 1) / n) * 100).toFixed(2);
    return `${t.ink} ${s}%, ${t.ink} ${e}%`;
  }).join(", ");
  rule.style.background = `linear-gradient(90deg, ${stops})`;
}

function renderCoursePills() {
  const wrap = document.getElementById("course-pills");
  if (!wrap || !DATA) return;
  const cats = [...new Set(DATA.courses.map(c => c.category).filter(Boolean))];
  const items = [
    `<button class="cpill ${activeCategory === "all" ? "active" : ""}" data-cat="all" type="button">全部课程</button>`,
    ...cats.map(cat =>
      `<button class="cpill ${activeCategory === cat ? "active" : ""}" data-cat="${esc(cat)}" type="button">${esc(cat)}</button>`
    )
  ];
  wrap.innerHTML = items.join("");
  wrap.querySelectorAll(".cpill").forEach(btn => {
    btn.addEventListener("click", () => {
      activeCategory = btn.dataset.cat;
      renderCoursePills();
      renderCourses();
    });
  });
}

function matchesQuery(course, doc, q) {
  if (!q) return true;
  const hay = [course.name, ...(course.aliases || []), course.category, course.summary, doc.title, doc.badge, doc.note, ...(doc.tags || [])].join(" ").toLowerCase();
  if (hay.includes(q)) return true;
  if (Array.isArray(SEARCH_INDEX)) {
    const tokenGroups = expandQueryTokenGroups(q);
    return SEARCH_INDEX.some(item => {
      if (item.courseId !== course.id || item.docId !== doc.id) return false;
      const h = `${item.title || ""} ${item.body || item.snippet || ""}`.toLowerCase();
      return tokenGroups.every(alts => alts.some(a => h.includes(a)));
    });
  }
  return false;
}

function courseMatchesQuery(course, q) {
  if (!q) return true;
  const hay = [course.name, ...(course.aliases || []), course.category, course.summary].join(" ").toLowerCase();
  if (hay.includes(q)) return true;
  return course.docs.some(d => matchesQuery(course, d, q));
}

function triggerViewAnim(el) {
  if (!el) return;
  el.classList.remove("view-enter");
  void el.offsetWidth;
  el.classList.add("view-enter");
}

function showHomeView(pushHash) {
  selectedCourseId = "";
  const homeEl = document.getElementById("home-view");
  const courseEl = document.getElementById("course-view");
  courseEl.hidden = true;
  homeEl.hidden = false;
  triggerViewAnim(homeEl);
  syncTopRule();
  if (DATA) document.title = `${DATA.site.title} · ${DATA.site.org || DATA.site.subtitle}`;
  if (pushHash && location.hash && location.hash !== "#/" && location.hash !== "#top") {
    history.pushState(null, "", location.pathname + location.search);
  }
  window.scrollTo({ top: 0, behavior: "instant" });
}

function navigateToCourse(courseId, pushHash) {
  const course = (DATA?.courses || []).find(c => c.id === courseId);
  if (!course) {
    showHomeView(false);
    return;
  }
  selectedCourseId = course.id;
  renderCourseDetail(course);
  const homeEl = document.getElementById("home-view");
  const courseEl = document.getElementById("course-view");
  homeEl.hidden = true;
  courseEl.hidden = false;
  triggerViewAnim(courseEl);
  syncTopRule();
  document.title = `${course.name} · ${DATA.site.title}`;
  const targetHash = `#course/${encodeURIComponent(course.id)}`;
  if (pushHash && location.hash !== targetHash) {
    history.pushState(null, "", targetHash);
  }
  window.scrollTo({ top: 0, behavior: "instant" });
}

function splitCourseCoverTitle(name) {
  const m = String(name || "").match(/^(.+?)\s*（(.+?)）$/);
  if (m) return { main: m[1].trim(), alt: m[2].trim() };
  return { main: String(name || ""), alt: "" };
}

function renderCourses() {
  const root = document.getElementById("courses-root");
  const empty = document.getElementById("empty-state");
  const q = query.trim().toLowerCase();
  const cards = [];

  DATA.courses.forEach((course, idx) => {
    if (activeCategory !== "all" && course.category !== activeCategory) return;
    if (!courseMatchesQuery(course, q)) return;

    const leadDoc = course.docs.find(d => d.featured) || course.docs[0];
    const num = String(idx + 1).padStart(2, "0");
    const badgesPreview = course.docs.map(d => d.badge).filter(Boolean).slice(0, 3).join(" · ");

    const coverT = splitCourseCoverTitle(course.name);
    cards.push(`
      <button class="shelf-card" type="button" data-open-course="${esc(course.id)}" style="${themeStyle(course.theme)}--i:${cards.length};" aria-label="进入《${esc(course.name)}》，共 ${course.docCount} 份资料">
        <div class="shelf-book-stage">
          <div class="book-cover">
            <div class="book-top-bar">
              <span>NO.${num}</span>
              <span class="book-cat">${esc(course.category)}</span>
            </div>
            <div class="book-mid">
              <div class="book-title">${esc(coverT.main)}</div>
              ${coverT.alt ? `<div class="book-alt">${esc(coverT.alt)}</div>` : ""}
              <div class="book-rule"></div>
              <div class="book-sub">${esc(leadDoc?.note || course.summary)}</div>
            </div>
            <div class="book-foot">
              <span>${course.docCount} 份 PDF</span>
              <span>${course.totalPages} 页 <span class="book-foot-arrow">→</span></span>
            </div>
          </div>
        </div>
        <div class="shelf-meta">
          <p class="shelf-summary">${esc(course.summary)}</p>
          <div class="shelf-cta-row">
            <span class="shelf-doc-hint">${esc(badgesPreview)}</span>
            <span class="shelf-enter">进入课程 <span class="shelf-enter-arrow">→</span></span>
          </div>
        </div>
      </button>
    `);
  });

  root.innerHTML = cards.length ? `<div class="shelf-grid">${cards.join("")}</div>` : "";
  empty.hidden = cards.length > 0;

  root.querySelectorAll("[data-open-course]").forEach(el => {
    el.addEventListener("click", () => navigateToCourse(el.dataset.openCourse, true));
  });
}

function renderCourseDetail(course) {
  const view = document.getElementById("course-view");
  const idx = DATA.courses.findIndex(c => c.id === course.id);
  const num = String(idx + 1).padStart(2, "0");
  const leadDoc = course.docs.find(d => d.featured) || course.docs[0];

  const rowsHtml = course.docs.map(doc => {
    const isFeat = !!doc.featured;
    const srcLink = doc.sourceUrl
      ? `<a class="act-link subtle" href="${esc(doc.sourceUrl)}" target="_blank" rel="noopener">源码</a>`
      : "";
    return `
      <div class="doc-row ${isFeat ? "is-featured" : ""}">
        <div class="doc-main">
          <div class="doc-title-line">
            <button class="doc-title-btn" type="button" data-read-course="${esc(course.id)}" data-read-doc="${esc(doc.id)}">${esc(doc.title)}</button>
            ${doc.badge ? `<span class="doc-tag">${esc(doc.badge)}</span>` : ""}
          </div>
          <p class="doc-desc">${esc(doc.subtitle || doc.note || "")}</p>
        </div>
        <div class="doc-spec">
          <span class="pages">${doc.pages ? `${doc.pages} 页` : "—"}</span>
          <span>${esc(doc.sizeText)}</span>
        </div>
        <div class="doc-actions">
          <button class="act-link primary" type="button" data-read-course="${esc(course.id)}" data-read-doc="${esc(doc.id)}">阅读</button>
          <a class="act-link" href="${esc(doc.pdfUrl)}" download="${esc(doc.downloadName)}" data-dl-toast="${esc(doc.downloadName)}">下载 PDF</a>
          ${srcLink}
        </div>
      </div>
    `;
  }).join("");

  const coverT = splitCourseCoverTitle(course.name);
  view.style.cssText = themeStyle(course.theme);
  view.innerHTML = `
    <div class="course-breadcrumb">
      <div class="crumb-trail">
        <button class="crumb-back" id="course-back-home" type="button">← 全部课程</button>
        <span class="crumb-sep">/</span>
        <span class="crumb-muted">${esc(course.category)}</span>
        <span class="crumb-sep">/</span>
        <span class="crumb-cur">${esc(course.name)}</span>
      </div>
      <button class="crumb-share" id="course-share-btn" type="button" title="复制本课程直达链接">分享本课</button>
    </div>

    <header class="course-hero">
      <div class="course-hero-book-wrap">
        <button class="book-cover is-mini" type="button" data-read-course="${esc(course.id)}" data-read-doc="${esc(leadDoc.id)}" title="点击直读《${esc(leadDoc.title)}》">
          <div class="book-top-bar">
            <span>NO.${num}</span>
            <span class="book-cat">${esc(course.category)}</span>
          </div>
          <div class="book-mid">
            <div class="book-title">${esc(coverT.main)}</div>
            ${coverT.alt ? `<div class="book-alt" style="font-size:10.5px;margin-top:3px;">${esc(coverT.alt)}</div>` : ""}
            <div class="book-rule"></div>
          </div>
          <div class="book-foot">
            <span>${leadDoc.pages ? `${leadDoc.pages}P` : "PDF"}</span>
            <span>直读 →</span>
          </div>
        </button>
      </div>

      <div class="course-hero-info">
        <div class="course-index-line">
          <span>NO.${num}</span>
          <span class="course-index-bar"></span>
          <span>${esc(course.category)}</span>
        </div>
        <h2>${esc(course.name)}</h2>
        <p class="course-hero-summary">${esc(course.summary)}</p>
        <div class="course-hero-actions">
          <button class="hero-btn primary" type="button" data-read-course="${esc(course.id)}" data-read-doc="${esc(leadDoc.id)}">阅读「${esc(leadDoc.badge || "全部资料")}」</button>
          <a class="hero-btn secondary" href="${esc(leadDoc.pdfUrl)}" download="${esc(leadDoc.downloadName)}" data-dl-toast="${esc(leadDoc.downloadName)}">下载${leadDoc.featured ? "合订 " : " "}PDF（${leadDoc.pages ? `${leadDoc.pages} 页` : esc(leadDoc.sizeText)}）</a>
          <span class="course-hero-stats">共 ${course.docCount} 份 PDF · 累计 ${course.totalPages} 页</span>
        </div>
      </div>
    </header>

    <div class="index-list">
      <div class="index-header">
        <div>本课程 PDF 文件与资料说明</div>
        <div class="col-spec">页数 / 体积</div>
        <div class="col-act">操作</div>
      </div>
      ${rowsHtml}
    </div>
  `;

  view.querySelector("#course-back-home").addEventListener("click", () => showHomeView(true));
  view.querySelector("#course-share-btn").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      showToast(`已复制《${course.name}》链接`);
    } catch {
      showToast("请复制地址栏链接");
    }
  });
  view.querySelectorAll("[data-read-doc]").forEach(el => {
    el.addEventListener("click", () => openReader(el.dataset.readCourse, el.dataset.readDoc));
  });
  view.querySelectorAll("[data-dl-toast]").forEach(el => {
    el.addEventListener("click", () => showToast(`开始下载 ${el.dataset.dlToast}`));
  });
}

/* ===================================================================== */
/* READER WORKSPACE CONTROLLER                                           */
/* ===================================================================== */
function findDoc(courseId, docId) {
  const course = (DATA?.courses || []).find(c => c.id === courseId);
  if (!course) return null;
  const doc = course.docs.find(d => d.id === docId) || course.docs[0];
  return { course, doc };
}

function openReader(courseId, docId, preferredMode, targetSectionId, explicitPdfPage) {
  const found = findDoc(courseId, docId);
  if (!found) return;
  // Invalidate any in-flight async loads immediately (prevents race/cross-doc overwrite)
  webLoadToken++;
  pdfLoadToken++;
  pdfRenderToken++;
  if (webAbortCtrl) { try { webAbortCtrl.abort(); } catch (_) {} webAbortCtrl = null; }

  curCourse = found.course;
  curDoc = found.doc;
  const sections = curCourse.sectionAliases || {};
  pendingSectionId = Object.hasOwn(sections, targetSectionId) ? sections[targetSectionId] : (targetSectionId || "");
  pendingPdfPage = (Number.isFinite(explicitPdfPage) && explicitPdfPage >= 1) ? explicitPdfPage : 0;
  activeSectionId = pendingSectionId;
  const hasWeb = !!curDoc.htmlUrl;
  if (preferredMode === "pdf") {
    curMode = "pdf";
  } else if (preferredMode === "web" && hasWeb) {
    curMode = "web";
  } else {
    curMode = hasWeb ? "web" : "pdf";
  }

  const overlay = document.getElementById("reader-overlay");
  const t = THEMES[curCourse.theme] || THEMES.indigo;
  overlay.style.setProperty("--r-ink", t.ink);
  overlay.style.setProperty("--r-wash", t.wash);
  overlay.style.setProperty("--r-soft", t.soft);

  // Keep Layer 2 synced beneath Layer 3 so returning lands on this course's PDF list
  if (selectedCourseId !== curCourse.id) {
    selectedCourseId = curCourse.id;
    renderCourseDetail(curCourse);
    document.getElementById("home-view").hidden = true;
    document.getElementById("course-view").hidden = false;
    syncTopRule();
  }
  const backLbl = document.getElementById("rb-back-label");
  if (backLbl) {
    const shortName = curCourse.name.replace(/（.*?）/g, "").trim();
    backLbl.innerHTML = `返回<span class="hide-xs">《${esc(shortName)}》</span>`;
  }

  // Populate same-course switcher
  const sel = document.getElementById("rb-doc-select");
  sel.innerHTML = curCourse.docs.map(d =>
    `<option value="${esc(d.id)}" ${d.id === curDoc.id ? "selected" : ""}>${esc(d.title)}</option>`
  ).join("");

  // Download & raw links
  const dl = document.getElementById("rb-download");
  dl.href = curDoc.pdfUrl;
  dl.setAttribute("download", curDoc.downloadName);
  document.getElementById("rb-open-raw").href = curDoc.pdfUrl;

  // Mode switch visibility
  const modeSwitch = document.getElementById("mode-switch");
  const webBtn = document.getElementById("mode-web-btn");
  const pdfBtn = document.getElementById("mode-pdf-btn");
  webBtn.style.display = hasWeb ? "" : "none";
  modeSwitch.style.display = hasWeb ? "inline-flex" : "none";

  readerOpen = true;
  overlay.classList.add("open");
  document.body.classList.add("reading-open");
  syncThemeButtons();
  applyReaderMode(curMode, true);
}

function closeReader(fromHash) {
  if (!readerOpen) return;
  readerOpen = false;
  webLoadToken++;
  pdfLoadToken++;
  pdfRenderToken++;
  if (webAbortCtrl) { try { webAbortCtrl.abort(); } catch (_) {} webAbortCtrl = null; }
  activeSectionId = "";
  pendingSectionId = "";
  pendingPdfPage = 0;
  document.getElementById("reader-overlay").classList.remove("open");
  document.body.classList.remove("reading-open");
  cleanupObservers();
  if (!fromHash && location.hash.startsWith("#read/")) {
    if (selectedCourseId) {
      history.replaceState(null, "", `#course/${encodeURIComponent(selectedCourseId)}`);
    } else {
      history.replaceState(null, "", location.pathname + location.search);
    }
  }
}

function cleanupObservers() {
  if (widthObserver) { widthObserver.disconnect(); widthObserver = null; }
  if (tocObserver) { tocObserver.disconnect(); tocObserver = null; }
  if (streamObserver) { streamObserver.disconnect(); streamObserver = null; }
  if (streamScrollCleanup) { streamScrollCleanup(); streamScrollCleanup = null; }
}

function syncHash() {
  if (!readerOpen || !curCourse || !curDoc) return;
  let target = `#read/${encodeURIComponent(curCourse.id)}/${encodeURIComponent(curDoc.id)}/${curMode}`;
  if (curMode === "web" && activeSectionId) {
    target += `/${encodeURIComponent(activeSectionId)}`;
  } else if (curMode === "pdf" && pdfPage >= 1) {
    target += `/p${pdfPage}`;
  }
  if (location.hash !== target) {
    history.replaceState(null, "", target);
  }
}

function applyReaderMode(mode, updateUrl) {
  if (mode === "web" && !curDoc.htmlUrl) mode = "pdf";
  webLoadToken++;
  pdfLoadToken++;
  pdfRenderToken++;
  if (webAbortCtrl) { try { webAbortCtrl.abort(); } catch (_) {} webAbortCtrl = null; }
  curMode = mode;
  const isWeb = mode === "web";

  document.getElementById("mode-web-btn").classList.toggle("active", isWeb);
  document.getElementById("mode-pdf-btn").classList.toggle("active", !isWeb);
  document.getElementById("web-reader").classList.toggle("active", isWeb);
  document.getElementById("pdf-desk").classList.toggle("active", !isWeb);
  document.getElementById("pdf-subbar").classList.toggle("active", !isWeb);
  document.getElementById("reader-viewport").classList.toggle("is-pdf-mode", !isWeb);

  // Show/hide mode-specific right controls
  const isNarrow = window.innerWidth <= 960;
  document.getElementById("web-toc-toggle").style.display = (isWeb && isNarrow && (curDoc.toc || []).length) ? "inline-flex" : "none";
  document.getElementById("font-dec").style.display = isWeb ? "" : "none";
  document.getElementById("font-inc").style.display = isWeb ? "" : "none";
  document.getElementById("web-sep").style.display = isWeb ? "" : "none";

  document.getElementById("reader-viewport").scrollTop = 0;
  // The PDF loader owns the URL until the requested page is validated.
  if (updateUrl && isWeb) syncHash();

  if (isWeb) {
    loadWebArticle();
  } else {
    loadPdfDesk();
  }
}

function scrollToArticleSection(prose, sectionId, instant) {
  if (!sectionId) return false;
  const el = prose.querySelector(`#${CSS.escape(sectionId)}`);
  if (!el) return false;
  // Open all enclosing <details> ancestors (outer answers container + per-question answer card)
  let det = el.closest("details");
  while (det) {
    if (!det.open) det.open = true;
    det = det.parentElement ? det.parentElement.closest("details") : null;
  }
  activeSectionId = sectionId;
  syncHash();
  el.scrollIntoView({ behavior: instant ? "instant" : "smooth", block: "start" });
  el.classList.remove("sec-flash");
  void el.offsetWidth;
  el.classList.add("sec-flash");
  setTimeout(() => el.classList.remove("sec-flash"), 1600);
  return true;
}

/* ---------- MODE 3: WEB ARTICLE LOADER + KATEX + TOC SPY ---------- */
function watchWideContent(prose) {
  // Only give oversized KaTeX runs a scroll box. Short expressions stay inline.
  const math = [...prose.querySelectorAll(".math.inline")];
  const tables = [...prose.querySelectorAll(".table-wrap")];
  const displays = [...prose.querySelectorAll(".katex-display")];
  const update = () => {
    const wide = math.map(el => {
      const width = el.parentElement.clientWidth;
      return width > 0 && [...el.querySelectorAll(".katex-html > .base")]
        .some(run => run.getBoundingClientRect().width > width - 2);
    });
    const overflow = tables.map(el => el.scrollWidth > el.clientWidth + 1);
    const longDisplays = displays.map(el => el.scrollWidth > el.clientWidth + 1);
    displays.forEach((el, i) => {
      el.classList.toggle("wide-display", longDisplays[i]);
      if (longDisplays[i]) el.tabIndex = 0;
      else el.removeAttribute("tabindex");
    });
    math.forEach((el, i) => {
      el.classList.toggle("wide-math", wide[i]);
      if (wide[i]) el.tabIndex = 0;
      else el.removeAttribute("tabindex");
    });
    tables.forEach((el, i) => {
      el.classList.toggle("wide-table", overflow[i]);
      if (overflow[i]) el.tabIndex = 0;
      else el.removeAttribute("tabindex");
    });
  };
  update();
  if (window.ResizeObserver) {
    widthObserver = new ResizeObserver(update);
    widthObserver.observe(prose);
  }
}

async function loadWebArticle() {
  cleanupObservers();
  const reqToken = ++webLoadToken;
  const courseSnap = curCourse;
  const docSnap = curDoc;
  const targetUrl = docSnap.htmlUrl;
  const targetSec = pendingSectionId;
  pendingSectionId = "";
  const prose = document.getElementById("article-prose");
  const head = document.getElementById("article-head");
  const tocList = document.getElementById("toc-list");
  const tocAside = document.getElementById("toc-aside");
  tocAside.classList.remove("mobile-open");

  prose.style.setProperty("--prose-size", `${proseSize}px`);
  head.innerHTML = `
    <div class="article-kicker">
      <span>${esc(courseSnap.name)}</span>
      ${docSnap.badge ? `<span>·</span><span>${esc(docSnap.badge)}</span>` : ""}
    </div>
    <h1>${esc(docSnap.title)}</h1>
    ${docSnap.note ? `<p>${esc(docSnap.note)}</p>` : ""}
    <div class="article-head-meta">
      <span>原版共 ${docSnap.pages || "—"} 页 · ${esc(docSnap.sizeText)}</span>
      ${docSnap.docType === "exam" ? `<span>· 自测模式：答案逐题默认折叠</span>` : ""}
      <button type="button" id="head-switch-pdf">切换至原版 PDF 双页书桌 →</button>
    </div>
  `;
  document.getElementById("head-switch-pdf").addEventListener("click", () => applyReaderMode("pdf", true));

  // Render TOC
  const toc = docSnap.toc || [];
  tocList.innerHTML = toc.map(item =>
    `<li><a class="toc-link lv-${item.level}" href="#${esc(item.id)}" data-target="${esc(item.id)}">${esc(item.text)}</a></li>`
  ).join("");
  tocList.querySelectorAll(".toc-link").forEach(a => {
    a.addEventListener("click", e => {
      e.preventDefault();
      if (scrollToArticleSection(prose, a.dataset.target)) {
        tocAside.classList.remove("mobile-open");
      }
    });
  });

  // Render prev/next document pager within same course
  const idx = courseSnap.docs.findIndex(d => d.id === docSnap.id);
  const prevD = idx > 0 ? courseSnap.docs[idx - 1] : null;
  const nextD = idx >= 0 && idx < courseSnap.docs.length - 1 ? courseSnap.docs[idx + 1] : null;
  const pager = document.getElementById("article-pager");
  pager.innerHTML = `
    ${prevD ? `<button class="pager-btn" type="button" data-go="${esc(prevD.id)}"><small>← 上一份资料</small><span>${esc(prevD.title)}</span></button>` : `<span></span>`}
    ${nextD ? `<button class="pager-btn" type="button" data-go="${esc(nextD.id)}" style="text-align:right"><small>下一份资料 →</small><span>${esc(nextD.title)}</span></button>` : `<span></span>`}
  `;
  pager.querySelectorAll("[data-go]").forEach(b => {
    b.addEventListener("click", () => openReader(courseSnap.id, b.dataset.go, "web"));
  });

  prose.innerHTML = '<p style="color:var(--muted)">正在载入网页精排正文…</p>';
  try {
    let html = articleCache.get(targetUrl);
    if (!html) {
      const ctrl = new AbortController();
      webAbortCtrl = ctrl;
      const resp = await fetch(targetUrl, { signal: ctrl.signal });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      html = await resp.text();
      // Always cache under the captured targetUrl (never mutable curDoc!)
      articleCache.set(targetUrl, html);
    }
    // Bail out immediately if user switched doc/mode or closed reader while fetching
    if (reqToken !== webLoadToken || !readerOpen || curMode !== "web" || curDoc !== docSnap) return;

    prose.innerHTML = html;
    // Open external practice links (e.g. LeetCode) safely in new tab
    prose.querySelectorAll("a[href^='http']").forEach(a => {
      a.setAttribute("target", "_blank");
      a.setAttribute("rel", "noopener noreferrer");
    });

    // Bind per-question expand/collapse-all button inside exam answers
    prose.querySelectorAll(".exam-q-toggle-all").forEach(btn => {
      const cards = [...btn.closest(".exam-answers-body").querySelectorAll(".exam-q-answer")];
      btn.addEventListener("click", () => {
        const shouldOpen = cards.some(c => !c.open);
        cards.forEach(c => { c.open = shouldOpen; });
        btn.textContent = shouldOpen ? "收起全部解析" : "展开全部解析";
      });
      cards.forEach(card => card.addEventListener("toggle", () => {
        btn.textContent = cards.every(c => c.open) ? "收起全部解析" : "展开全部解析";
      }));
    });

    // Render KaTeX formulas on Pandoc .math.inline / .math.display spans
    if (window.katex) {
      prose.querySelectorAll(".math.inline, .math.display").forEach(el => {
        const displayMode = el.classList.contains("display");
        const tex = el.textContent || "";
        try {
          window.katex.render(tex, el, { displayMode, throwOnError: false, strict: false });
        } catch (_) {}
      });
    }

    watchWideContent(prose);

    // Scroll directly to search-jumped / URL-hashed section if requested
    if (targetSec) {
      requestAnimationFrame(() => {
        if (reqToken !== webLoadToken || !readerOpen || curMode !== "web") return;
        scrollToArticleSection(prose, targetSec, true);
      });
    }

    // ScrollSpy for TOC
    const viewport = document.getElementById("reader-viewport");
    const headings = Array.from(prose.querySelectorAll("h1[id], h2[id], h3[id]"));
    if (headings.length && "IntersectionObserver" in window) {
      tocObserver = new IntersectionObserver(entries => {
        if (reqToken !== webLoadToken) return;
        const visible = entries.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (!visible.length) return;
        const id = visible[0].target.id;
        tocList.querySelectorAll(".toc-link").forEach(l => l.classList.toggle("active", l.dataset.target === id));
      }, { root: viewport, rootMargin: "-10px 0px -72% 0px", threshold: 0 });
      headings.forEach(h => tocObserver.observe(h));
    }
  } catch (err) {
    if (err && err.name === "AbortError") return;
    if (reqToken !== webLoadToken || !readerOpen || curMode !== "web" || curDoc !== docSnap) return;
    prose.innerHTML = `<p style="color:var(--muted)">网页精排加载失败（${esc(err.message)}），请点击上方切换至「原版 PDF」阅读。</p>`;
  }
}

/* ---------- MODE 1: FRAMELESS PDF.JS WARM-PAPER BOOK DESK ---------- */
async function getPdfJs() {
  if (!pdfjsLibPromise) {
    pdfjsLibPromise = import("./vendor/pdfjs/pdf.min.mjs").then(mod => {
      mod.GlobalWorkerOptions.workerSrc = new URL("./vendor/pdfjs/pdf.worker.min.mjs", location.href).href;
      return mod;
    });
  }
  return pdfjsLibPromise;
}

function pdfProgressKey(doc) {
  return `notes-pdf-page:${doc.pdfUrl}:${doc.pdfSha256 || "legacy"}`;
}

function savePdfPage(pageNum) {
  if (!curDoc) return;
  try { localStorage.setItem(pdfProgressKey(curDoc), String(pageNum)); } catch (_) {}
}

function syncPdfControls() {
  const total = pdfDoc ? pdfDoc.numPages : (curDoc?.pages || 0);
  document.getElementById("pdf-page-input").max = String(total || 1);
  document.getElementById("pdf-page-input").value = String(pdfPage);
  document.getElementById("pdf-page-total").textContent = `/ ${total || "—"}`;
  document.getElementById("pdf-zoom-reset").textContent = `${Math.round(pdfZoom * 100)}%`;

  const isSpread = pdfViewMode === "spread" && window.innerWidth >= 960;
  document.getElementById("pdf-view-spread").classList.toggle("active", isSpread);
  document.getElementById("pdf-view-stream").classList.toggle("active", !isSpread);
  document.getElementById("pdf-fit-width").classList.toggle("active", pdfFitMode === "width");
  document.getElementById("pdf-fit-page").classList.toggle("active", pdfFitMode === "page");

  const tocAside = document.getElementById("pdf-toc-aside");
  tocAside.classList.toggle("collapsed", !pdfTocOpen);
  document.getElementById("pdf-toc-toggle").classList.toggle("active", pdfTocOpen);
  highlightPdfToc();
}

async function resolvePdfDestPage(doc, dest) {
  try {
    const arr = typeof dest === "string" ? await doc.getDestination(dest) : dest;
    if (Array.isArray(arr) && arr[0] !== undefined && arr[0] !== null) {
      const ref = arr[0];
      if (typeof ref === "number") return ref + 1;
      const idx = await doc.getPageIndex(ref);
      return idx + 1;
    }
  } catch (_) {}
  return null;
}

async function extractPdfOutline(doc) {
  const flat = [];
  async function walk(items, level) {
    if (!Array.isArray(items)) return;
    for (const item of items) {
      const title = (item.title || "").trim();
      const pg = item.dest ? await resolvePdfDestPage(doc, item.dest) : null;
      if (title && pg) flat.push({ title, page: pg, level: Math.min(level, 3) });
      if (item.items && item.items.length) await walk(item.items, level + 1);
    }
  }
  try {
    const raw = await doc.getOutline();
    if (raw && raw.length) await walk(raw, 1);
  } catch (_) {}

  if (flat.length) return flat;
  if (Array.isArray(curDoc?.pdfOutline) && curDoc.pdfOutline.length) {
    return curDoc.pdfOutline.map(x => ({
      title: x.title,
      page: x.page,
      level: x.level || 1,
    }));
  }
  const fallback = [];
  for (let p = 1; p <= doc.numPages; p++) {
    fallback.push({ title: `第 ${p} 页`, page: p, level: 1 });
  }
  return fallback;
}

function renderPdfToc() {
  const list = document.getElementById("pdf-toc-list");
  list.innerHTML = pdfOutlineItems.map((item, idx) => `
    <li>
      <button class="pdf-toc-item lv-${item.level}" type="button" data-toc-idx="${idx}" data-page="${item.page}">
        <span class="pdf-toc-label">${esc(item.title)}</span>
        <span class="pdf-toc-pg">P.${item.page}</span>
      </button>
    </li>
  `).join("");
  list.querySelectorAll(".pdf-toc-item").forEach(btn => {
    btn.addEventListener("click", () => {
      const targetPage = parseInt(btn.dataset.page, 10);
      if (Number.isFinite(targetPage)) {
        jumpPdfPage(targetPage);
        if (window.innerWidth <= 960) {
          pdfTocOpen = false;
          syncPdfControls();
        }
      }
    });
  });
  highlightPdfToc();
}

function highlightPdfToc() {
  if (!pdfOutlineItems.length) return;
  const isSpread = pdfViewMode === "spread" && window.innerWidth >= 960;
  const maxVisible = isSpread ? Math.min(pdfDoc?.numPages || pdfPage, pdfPage + pdfPage % 2) : pdfPage;
  let activeIdx = 0;
  for (let i = 0; i < pdfOutlineItems.length; i++) {
    if (pdfOutlineItems[i].page <= maxVisible) activeIdx = i;
    else break;
  }
  const list = document.getElementById("pdf-toc-list");
  list.querySelectorAll(".pdf-toc-item").forEach(btn => {
    const isAct = parseInt(btn.dataset.tocIdx, 10) === activeIdx;
    btn.classList.toggle("active", isAct);
  });
}

async function loadPdfDesk() {
  cleanupObservers();
  const reqToken = ++pdfLoadToken;
  const docSnap = curDoc;
  const targetUrl = docSnap.pdfUrl;
  const explicitPg = pendingPdfPage;
  pendingPdfPage = 0;

  const status = document.getElementById("pdf-status");
  const spreadWrap = document.getElementById("pdf-spread-wrap");
  const spreadNav = document.getElementById("spread-nav-row");
  const streamWrap = document.getElementById("pdf-stream-wrap");

  spreadWrap.innerHTML = "";
  streamWrap.innerHTML = "";
  spreadNav.style.display = "none";
  status.style.display = "block";
  status.textContent = "正在铺开原版 PDF 书页…";

  // Explicit URL hash page overrides localStorage progress
  if (explicitPg >= 1) {
    pdfPage = explicitPg;
  } else {
    let saved = 1;
    try { saved = Number(localStorage.getItem(pdfProgressKey(docSnap))); } catch (_) {}
    pdfPage = Number.isInteger(saved) && saved >= 1 ? saved : 1;
  }
  pdfZoom = 1.0;
  if (window.innerWidth < 960) {
    pdfViewMode = "stream";
    pdfTocOpen = false;
  }

  try {
    const pdfjsLib = await getPdfJs();
    if (reqToken !== pdfLoadToken || !readerOpen || curMode !== "pdf" || curDoc !== docSnap) return;
    if (pdfDocUrl !== targetUrl || !pdfDoc) {
      const loadingTask = pdfjsLib.getDocument({
        url: targetUrl,
        cMapUrl: "vendor/pdfjs/cmaps/",
        cMapPacked: true,
        standardFontDataUrl: "vendor/pdfjs/standard_fonts/",
      });
      const loadedDoc = await loadingTask.promise;
      if (reqToken !== pdfLoadToken || !readerOpen || curMode !== "pdf" || curDoc !== docSnap) {
        try { loadedDoc.destroy(); } catch (_) {}
        return;
      }
      const outline = await extractPdfOutline(loadedDoc);
      if (reqToken !== pdfLoadToken || !readerOpen || curMode !== "pdf" || curDoc !== docSnap) {
        try { loadedDoc.destroy(); } catch (_) {}
        return;
      }
      pdfDoc = loadedDoc;
      pdfDocUrl = targetUrl;
      pdfOutlineItems = outline;
    }
    if (pdfPage > pdfDoc.numPages) pdfPage = 1;
    savePdfPage(pdfPage);
    status.style.display = "none";
    syncPdfControls();
    syncHash();
    renderPdfToc();
    renderPdfView();
  } catch (err) {
    if (reqToken !== pdfLoadToken || !readerOpen || curMode !== "pdf" || curDoc !== docSnap) return;
    status.innerHTML = `PDF 书桌渲染失败（${esc(err.message)}），可 <a href="${esc(targetUrl)}" target="_blank" rel="noopener" style="color:var(--r-ink)">在新窗口打开原版 PDF</a>。`;
  }
}

async function renderCanvasPage(pageNum, targetCssWidth, token) {
  const pdfjsLib = await getPdfJs();
  const page = await pdfDoc.getPage(pageNum);
  if (token !== pdfRenderToken) return null;
  const baseVp = page.getViewport({ scale: 1 });
  const cssScale = targetCssWidth / baseVp.width;
  const cssW = Math.round(baseVp.width * cssScale);
  const cssH = Math.round(baseVp.height * cssScale);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const cssVp = page.getViewport({ scale: cssScale });
  const vp = page.getViewport({ scale: cssScale * dpr });

  const sheet = document.createElement("div");
  sheet.className = "pdf-sheet";
  sheet.dataset.page = String(pageNum);
  sheet.style.width = `${cssW}px`;
  sheet.style.height = `${cssH}px`;
  sheet.style.setProperty("--scale-factor", String(cssScale));

  const canvas = document.createElement("canvas");
  canvas.width = Math.floor(vp.width);
  canvas.height = Math.floor(vp.height);
  canvas.style.width = `${cssW}px`;
  canvas.style.height = `${cssH}px`;

  const textLayerDiv = document.createElement("div");
  textLayerDiv.className = "textLayer";

  const annotLayerDiv = document.createElement("div");
  annotLayerDiv.className = "pdf-annot-layer";

  const badge = document.createElement("span");
  badge.className = "pdf-sheet-num";
  badge.textContent = `${pageNum} / ${pdfDoc.numPages}`;

  sheet.appendChild(canvas);
  sheet.appendChild(textLayerDiv);
  sheet.appendChild(annotLayerDiv);
  sheet.appendChild(badge);

  const ctx = canvas.getContext("2d", { alpha: false });
  await page.render({ canvasContext: ctx, viewport: vp }).promise;
  if (token !== pdfRenderToken) return null;

  // Render selectable TextLayer asynchronously (non-blocking for crisp perceived speed)
  if (pdfjsLib.TextLayer) {
    (async () => {
      try {
        const tl = new pdfjsLib.TextLayer({
          textContentSource: page.streamTextContent(),
          container: textLayerDiv,
          viewport: cssVp,
        });
        await tl.render();
      } catch (_) {}
    })();
  }

  // Render clickable Link Annotation Layer (internal TOC/cross-refs & external URLs)
  (async () => {
    try {
      const annots = await page.getAnnotations({ intent: "display" });
      if (token !== pdfRenderToken || !Array.isArray(annots)) return;
      for (const annot of annots) {
        if (annot.subtype !== "Link" || !annot.rect) continue;
        if (!annot.url && !annot.dest) continue;
        const rect = cssVp.convertToViewportRectangle(annot.rect);
        const left = Math.min(rect[0], rect[2]);
        const top = Math.min(rect[1], rect[3]);
        const w = Math.abs(rect[2] - rect[0]);
        const h = Math.abs(rect[3] - rect[1]);
        if (w < 2 || h < 2) continue;

        const a = document.createElement("a");
        a.className = "pdf-link-annot";
        a.style.left = `${left}px`;
        a.style.top = `${top}px`;
        a.style.width = `${w}px`;
        a.style.height = `${h}px`;

        if (annot.url) {
          a.href = annot.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.title = annot.url;
        } else if (annot.dest) {
          a.href = "#";
          a.title = "点击跳转至文内位置";
          a.addEventListener("click", async e => {
            e.preventDefault();
            const targetPg = await resolvePdfDestPage(pdfDoc, annot.dest);
            if (targetPg) jumpPdfPage(targetPg);
          });
        }
        annotLayerDiv.appendChild(a);
      }
    } catch (_) {}
  })();

  return sheet;
}

async function renderPdfView() {
  if (!pdfDoc) return;
  cleanupObservers();
  const token = ++pdfRenderToken;
  const spreadWrap = document.getElementById("pdf-spread-wrap");
  const spreadNav = document.getElementById("spread-nav-row");
  const streamWrap = document.getElementById("pdf-stream-wrap");
  const stage = document.getElementById("pdf-stage");

  const useSpread = pdfViewMode === "spread" && window.innerWidth >= 960;
  syncPdfControls();

  const stageW = Math.max(stage.clientWidth - 44, 300);
  const stageH = Math.max(stage.clientHeight - 40, 460);

  if (useSpread) {
    const leftPage = pdfPage % 2 === 0 ? pdfPage - 1 : pdfPage;
    const rightPage = leftPage + 1 <= pdfDoc.numPages ? leftPage + 1 : null;
    // Keep the selected even page in the URL when it is the right-hand sheet.
    savePdfPage(pdfPage);
    syncPdfControls();
    syncHash();

    streamWrap.style.display = "none";
    streamWrap.innerHTML = "";
    spreadWrap.style.display = "flex";
    spreadWrap.classList.toggle("is-two-page", !!rightPage);
    spreadNav.style.display = "flex";

    const firstPageObj = await pdfDoc.getPage(leftPage);
    if (token !== pdfRenderToken) return;
    const vp1 = firstPageObj.getViewport({ scale: 1 });
    const ratio = vp1.width / vp1.height;

    const maxByWidth = rightPage ? (stageW - 10) / 2 : Math.min(stageW, 860);
    let basePageWidth;
    if (pdfFitMode === "page") {
      const maxByHeight = (stageH - 64) * ratio;
      basePageWidth = Math.min(maxByHeight, maxByWidth);
    } else {
      // Comfortable readable width: fills desk generously (up to 700px per page)
      basePageWidth = Math.min(maxByWidth, 700);
    }
    const pageWidth = Math.max(280, basePageWidth * pdfZoom);

    spreadWrap.innerHTML = "";
    const leftSheet = await renderCanvasPage(leftPage, pageWidth, token);
    if (!leftSheet || token !== pdfRenderToken) return;
    spreadWrap.appendChild(leftSheet);

    if (rightPage) {
      const rightSheet = await renderCanvasPage(rightPage, pageWidth, token);
      if (!rightSheet || token !== pdfRenderToken) return;
      spreadWrap.appendChild(rightSheet);
    }

    document.getElementById("spread-range-label").textContent =
      rightPage ? `第 ${leftPage}–${rightPage} 页 / 共 ${pdfDoc.numPages} 页` : `第 ${leftPage} 页 / 共 ${pdfDoc.numPages} 页`;
    document.getElementById("spread-prev-bottom").disabled = leftPage <= 1;
    document.getElementById("spread-next-bottom").disabled = (rightPage || leftPage) >= pdfDoc.numPages;
    stage.scrollTop = 0;
  } else {
    spreadWrap.style.display = "none";
    spreadWrap.innerHTML = "";
    spreadNav.style.display = "none";
    streamWrap.style.display = "flex";
    streamWrap.innerHTML = "";

    const firstPageObj = await pdfDoc.getPage(1);
    if (token !== pdfRenderToken) return;
    const vp1 = firstPageObj.getViewport({ scale: 1 });
    const aspect = vp1.height / vp1.width;
    const ratio = vp1.width / vp1.height;
    let baseW;
    if (pdfFitMode === "page" && window.innerWidth >= 640) {
      baseW = Math.min((stageH - 20) * ratio, stageW);
    } else {
      baseW = Math.min(stageW, 880);
    }
    const pageW = Math.max(280, baseW * pdfZoom);
    const estH = Math.round(pageW * aspect);

    const placeholders = [];
    for (let p = 1; p <= pdfDoc.numPages; p++) {
      const holder = document.createElement("div");
      holder.className = "pdf-sheet";
      holder.dataset.page = String(p);
      holder.dataset.rendered = "0";
      holder.style.width = `${Math.round(pageW)}px`;
      holder.style.minHeight = `${estH}px`;
      streamWrap.appendChild(holder);
      placeholders.push(holder);
    }

    const renderHolder = async holder => {
      if (holder.dataset.rendered !== "0" || token !== pdfRenderToken) return;
      holder.dataset.rendered = "1";
      const p = parseInt(holder.dataset.page, 10);
      try {
        const rendered = await renderCanvasPage(p, pageW, token);
        if (!rendered || token !== pdfRenderToken) return;
        holder.innerHTML = "";
        holder.style.minHeight = "";
        holder.style.width = rendered.style.width;
        holder.style.height = rendered.style.height;
        holder.style.setProperty("--scale-factor", rendered.style.getPropertyValue("--scale-factor"));
        while (rendered.firstChild) holder.appendChild(rendered.firstChild);
        holder.dataset.rendered = "2";
      } catch (_) {
        holder.dataset.rendered = "0";
      }
    };

    // 1. Preload observer ONLY renders nearby pages (NEVER mutates active page or saved progress!)
    streamObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          renderHolder(entry.target);
        }
      });
    }, { root: stage, rootMargin: "600px 0px 600px 0px", threshold: 0 });

    placeholders.forEach(h => streamObserver.observe(h));

    // 2. Restore initial target page position cleanly before enabling scroll progress tracking
    if (pdfPage > 1 && placeholders[pdfPage - 1]) {
      placeholders[pdfPage - 1].scrollIntoView({ behavior: "instant", block: "start" });
    } else {
      stage.scrollTop = 0;
    }
    renderHolder(placeholders[pdfPage - 1] || placeholders[0]);
    if (placeholders[pdfPage]) renderHolder(placeholders[pdfPage]);
    syncPdfControls();
    syncHash();

    // 3. Separate true-viewport current-page tracker (runs ONLY after user scrolls, measuring actual visible area)
    let scrollRaf = 0;
    let userInteracted = false;
    const markInteracted = () => { userInteracted = true; };
    const updateVisiblePage = () => {
      scrollRaf = 0;
      if (token !== pdfRenderToken || !userInteracted) return;
      const stageRect = stage.getBoundingClientRect();
      let bestPage = pdfPage;
      let bestVisible = -1;
      for (const holder of placeholders) {
        const r = holder.getBoundingClientRect();
        const visTop = Math.max(r.top, stageRect.top);
        const visBot = Math.min(r.bottom, stageRect.bottom);
        const visH = visBot - visTop;
        if (visH > bestVisible) {
          bestVisible = visH;
          bestPage = parseInt(holder.dataset.page, 10);
        }
      }
      if (bestVisible > 0 && bestPage !== pdfPage) {
        pdfPage = bestPage;
        savePdfPage(pdfPage);
        syncPdfControls();
        syncHash();
      }
    };
    const onScroll = () => {
      if (!userInteracted || scrollRaf) return;
      scrollRaf = requestAnimationFrame(updateVisiblePage);
    };
    stage.addEventListener("wheel", markInteracted, { passive: true });
    stage.addEventListener("touchstart", markInteracted, { passive: true });
    stage.addEventListener("pointerdown", markInteracted, { passive: true });
    stage.addEventListener("scroll", onScroll, { passive: true });
    streamScrollCleanup = () => {
      stage.removeEventListener("wheel", markInteracted);
      stage.removeEventListener("touchstart", markInteracted);
      stage.removeEventListener("pointerdown", markInteracted);
      stage.removeEventListener("scroll", onScroll);
      if (scrollRaf) cancelAnimationFrame(scrollRaf);
    };
  }
}

function stepPdfPage(delta) {
  if (!pdfDoc) return;
  const isSpread = pdfViewMode === "spread" && window.innerWidth >= 960;
  const anchor = isSpread && pdfPage % 2 === 0 ? pdfPage - 1 : pdfPage;
  const next = anchor + (isSpread ? delta * 2 : delta);
  if (next < 1 || next > pdfDoc.numPages) return;
  if (next === pdfPage) return;
  pdfPage = next;
  if (isSpread) {
    renderPdfView();
  } else {
    const target = document.querySelector(`#pdf-stream-wrap .pdf-sheet[data-page="${pdfPage}"]`);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    savePdfPage(pdfPage);
    syncPdfControls();
    syncHash();
  }
}

function jumpPdfPage(num) {
  if (!pdfDoc) return;
  const clamped = Math.max(1, Math.min(pdfDoc.numPages, num));
  pdfPage = clamped;
  const isSpread = pdfViewMode === "spread" && window.innerWidth >= 960;
  if (isSpread) {
    renderPdfView();
  } else {
    const target = document.querySelector(`#pdf-stream-wrap .pdf-sheet[data-page="${pdfPage}"]`);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    savePdfPage(pdfPage);
    syncPdfControls();
    syncHash();
  }
}

/* ===================================================================== */
/* FULL-TEXT CHAPTER SEARCH WITH SYNONYMS & MATCH-CENTERED SNIPPETS      */
/* ===================================================================== */
const SEARCH_SYNONYM_GROUPS = [
  ["霍夫曼", "哈夫曼", "huffman"],
  ["分枝定界", "分支定界", "branch and bound", "bbs"],
  ["动态规划", "动规", "dp"],
  ["最短路径", "最短路", "dijkstra", "迪杰斯特拉"],
  ["最大团", "clique", "dclique", "k-core"],
  ["最近点对", "closest pair"],
  ["汉诺塔", "hanoi"],
  ["最小延迟", "minimum lateness"],
  ["松弛", "松弛量", "relax", "slack"],
  ["背包", "knapsack"],
  ["人工智能", "ai", "agi"],
  ["主元素", "多数元素", "majority"],
  ["中位数", "bfprt", "select"],
];

function expandQueryTokenGroups(rawQuery) {
  const tokens = rawQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return tokens.map(tok => {
    const set = new Set([tok]);
    for (const grp of SEARCH_SYNONYM_GROUPS) {
      if (grp.some(w => w === tok || (tok.length >= 2 && w.includes(tok)) || (w.length >= 2 && tok.includes(w)))) {
        grp.forEach(w => set.add(w));
      }
    }
    return Array.from(set);
  });
}

function buildMatchSnippet(body, allAlts) {
  if (!body) return "";
  const lower = body.toLowerCase();
  let bestPos = -1;
  for (const alt of allAlts) {
    if (!alt) continue;
    const pos = lower.indexOf(alt);
    if (pos >= 0 && (bestPos < 0 || pos < bestPos)) bestPos = pos;
  }
  if (bestPos < 0) {
    return body.length > 110 ? body.slice(0, 110).trim() + "…" : body;
  }
  const start = Math.max(0, bestPos - 32);
  const end = Math.min(body.length, bestPos + 76);
  return (start > 0 ? "…" : "") + body.slice(start, end).trim() + (end < body.length ? "…" : "");
}

async function ensureSearchIndex() {
  if (SEARCH_INDEX) return SEARCH_INDEX;
  if (!searchIndexPromise) {
    searchIndexPromise = fetch("search_index.json", { cache: "no-cache" })
      .then(r => r.ok ? r.json() : null)
      .then(arr => { SEARCH_INDEX = Array.isArray(arr) ? arr : null; return SEARCH_INDEX; })
      .catch(() => null)
      .finally(() => { searchIndexPromise = null; });
  }
  return searchIndexPromise;
}

function highlightTokens(text, tokens) {
  let safe = esc(text);
  const uniq = Array.from(new Set(tokens.filter(Boolean))).sort((a, b) => b.length - a.length);
  if (!uniq.length) return safe;
  const pat = new RegExp(uniq.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
  return safe.replace(pat, m => `<mark>${m}</mark>`);
}

function closeSearchDropdown() {
  const dd = document.getElementById("search-dropdown");
  dd.hidden = true;
  searchActiveIdx = -1;
}

function openSearchHit(hit) {
  if (!hit) return;
  closeSearchDropdown();
  document.getElementById("search-input").blur();
  openReader(hit.courseId, hit.docId, "web", hit.sectionId || "");
}

function updateSearchDropdownSelection() {
  const dd = document.getElementById("search-dropdown");
  dd.querySelectorAll(".sd-item").forEach((el, idx) => {
    const isAct = idx === searchActiveIdx;
    el.classList.toggle("active", isAct);
    if (isAct) el.scrollIntoView({ block: "nearest" });
  });
}

async function renderSearchDropdown() {
  const dd = document.getElementById("search-dropdown");
  const raw = query.trim();
  if (!raw || !DATA) {
    closeSearchDropdown();
    return;
  }
  const index = await ensureSearchIndex();
  if (query.trim() !== raw || document.activeElement !== document.getElementById("search-input")) return;
  if (!index) {
    searchHits = [];
    searchActiveIdx = -1;
    dd.innerHTML = '<button type="button" class="sd-item">暂时无法载入搜索索引，点此重试</button>';
    dd.firstElementChild.addEventListener("click", () => {
      const input = document.getElementById("search-input");
      if (document.activeElement === input) renderSearchDropdown();
      else input.focus();
    });
    dd.hidden = false;
    return;
  }
  renderCourses();
  const tokenGroups = expandQueryTokenGroups(raw);
  const rawTokens = raw.toLowerCase().split(/\s+/).filter(Boolean);
  const highlightTerms = Array.from(new Set([...rawTokens, ...tokenGroups.flat()]));
  const scored = [];
  for (const item of index) {
    const titleL = (item.title || "").toLowerCase();
    const docL = (item.docTitle || "").toLowerCase();
    const courseL = [item.courseName, ...(item.aliases || [])].join(" ").toLowerCase();
    const bodyRaw = item.body || item.snippet || "";
    const bodyL = bodyRaw.toLowerCase();
    const hay = `${titleL} ${docL} ${courseL} ${bodyL}`;
    let ok = true;
    let score = 0;
    for (let gi = 0; gi < tokenGroups.length; gi++) {
      const alts = tokenGroups[gi];
      const primary = rawTokens[gi];
      if (!alts.some(a => hay.includes(a))) { ok = false; break; }
      if (titleL.includes(primary)) score += titleL.startsWith(primary) ? 20 : 14;
      else if (alts.some(a => titleL.includes(a))) score += 10;
      if (docL.includes(primary) || courseL.includes(primary)) score += 6;
      if (bodyL.includes(primary)) score += 5;
      else if (alts.some(a => bodyL.includes(a))) score += 3;
    }
    if (ok) {
      score += item.level === 1 ? 2 : (item.level === 2 ? 1 : 0);
      scored.push({
        item,
        score,
        matchedSnippet: buildMatchSnippet(bodyRaw, highlightTerms),
      });
    }
  }
  scored.sort((a, b) => b.score - a.score || (a.item.level - b.item.level));
  const top = scored.slice(0, 10);
  searchHits = top.map(x => x.item);
  searchActiveIdx = searchHits.length ? 0 : -1;

  if (!searchHits.length) {
    dd.innerHTML = `<div class="sd-empty">未在全站章节与正文中找到 “${esc(raw)}”</div>`;
    dd.hidden = false;
    return;
  }

  dd.innerHTML = `
    <div class="sd-head">
      <span>全文直达 · 匹配 ${scored.length} 处</span>
      <span>↑↓ 选择 · Enter 跳转</span>
    </div>
    ${top.map((entry, i) => {
      const h = entry.item;
      return `
      <button class="sd-item ${i === 0 ? "active" : ""}" type="button" role="option" data-hit-idx="${i}" style="${themeStyle(h.courseTheme)}">
        <div class="sd-meta">
          <span class="sd-dot"></span>
          <span>${esc(h.courseName)}</span>
          <span>·</span>
          <span>${esc(h.docTitle)}</span>
        </div>
        <div class="sd-title">${highlightTokens(h.title, highlightTerms)}</div>
        ${entry.matchedSnippet ? `<div class="sd-snippet">${highlightTokens(entry.matchedSnippet, highlightTerms)}</div>` : ""}
      </button>`;
    }).join("")}
  `;
  dd.hidden = false;
  dd.querySelectorAll(".sd-item").forEach(btn => {
    btn.addEventListener("mousedown", e => {
      e.preventDefault();
      const idx = parseInt(btn.dataset.hitIdx, 10);
      openSearchHit(searchHits[idx]);
    });
  });
}

function openFromHash() {
  const mRead = location.hash.match(/^#read\/([^/]+)\/([^/]+)(?:\/(web|pdf))?(?:\/([^/]+))?$/);
  if (mRead) {
    const courseId = decodeURIComponent(mRead[1]);
    const docId = decodeURIComponent(mRead[2]);
    const mode = mRead[3] || "";
    const extra = mRead[4] ? decodeURIComponent(mRead[4]) : "";
    let targetSec = "";
    let explicitPg = 0;
    if (mode === "pdf" && /^p(\d+)$/i.test(extra)) {
      explicitPg = parseInt(extra.slice(1), 10);
    } else if (extra && mode !== "pdf") {
      targetSec = extra;
    }
    openReader(courseId, docId, mode, targetSec, explicitPg);
    return;
  }
  if (readerOpen) closeReader(true);

  const mCourse = location.hash.match(/^#course\/([^/]+)$/);
  if (mCourse) {
    navigateToCourse(decodeURIComponent(mCourse[1]), false);
    return;
  }
  showHomeView(false);
}

async function init() {
  syncThemeButtons();
  document.getElementById("theme-toggle").addEventListener("click", toggleTheme);
  document.getElementById("reader-theme-toggle").addEventListener("click", toggleTheme);

  document.getElementById("copy-link-btn").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(location.href); showToast("已复制链接"); }
    catch { showToast("请复制地址栏链接"); }
  });

  const searchEl = document.getElementById("search-input");
  searchEl.addEventListener("focus", () => {
    ensureSearchIndex();
    if (searchEl.value.trim()) renderSearchDropdown();
  });
  searchEl.addEventListener("input", () => {
    query = searchEl.value;
    if (!DATA) return;
    if (!query.trim() || !SEARCH_INDEX) renderCourses();
    renderSearchDropdown();
  });
  searchEl.addEventListener("keydown", e => {
    const dd = document.getElementById("search-dropdown");
    if (dd.hidden) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (searchHits.length) {
        searchActiveIdx = (searchActiveIdx + 1) % searchHits.length;
        updateSearchDropdownSelection();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (searchHits.length) {
        searchActiveIdx = (searchActiveIdx - 1 + searchHits.length) % searchHits.length;
        updateSearchDropdownSelection();
      }
    } else if (e.key === "Enter" && searchActiveIdx >= 0 && searchHits[searchActiveIdx]) {
      e.preventDefault();
      openSearchHit(searchHits[searchActiveIdx]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      closeSearchDropdown();
      searchEl.blur();
    }
  });
  document.addEventListener("click", e => {
    if (!e.target.closest(".nav-search-wrap")) closeSearchDropdown();
  });

  // Reader toolbar events
  document.getElementById("rb-back").addEventListener("click", () => closeReader(false));
  document.getElementById("rb-share").addEventListener("click", async () => {
    syncHash();
    try {
      await navigator.clipboard.writeText(location.href);
      showToast(curMode === "pdf" ? `已复制第 ${pdfPage} 页直达链接` : "已复制当前章节直达链接");
    } catch {
      showToast("请复制地址栏直达链接");
    }
  });
  document.getElementById("rb-doc-select").addEventListener("change", e => {
    if (curCourse) openReader(curCourse.id, e.target.value, curMode);
  });
  document.getElementById("mode-web-btn").addEventListener("click", () => applyReaderMode("web", true));
  document.getElementById("mode-pdf-btn").addEventListener("click", () => applyReaderMode("pdf", true));

  document.getElementById("web-toc-toggle").addEventListener("click", () => {
    document.getElementById("toc-aside").classList.toggle("mobile-open");
  });
  document.getElementById("font-dec").addEventListener("click", () => {
    proseSize = Math.max(13, proseSize - 1);
    localStorage.setItem("notes-prose-size", String(proseSize));
    document.getElementById("article-prose").style.setProperty("--prose-size", `${proseSize}px`);
  });
  document.getElementById("font-inc").addEventListener("click", () => {
    proseSize = Math.min(21, proseSize + 1);
    localStorage.setItem("notes-prose-size", String(proseSize));
    document.getElementById("article-prose").style.setProperty("--prose-size", `${proseSize}px`);
  });

  // PDF Desk events
  const togglePdfToc = () => {
    pdfTocOpen = !pdfTocOpen;
    syncPdfControls();
    if (pdfDoc && window.innerWidth >= 960) renderPdfView();
  };
  document.getElementById("pdf-toc-toggle").addEventListener("click", togglePdfToc);
  document.getElementById("pdf-toc-close").addEventListener("click", togglePdfToc);
  document.getElementById("pdf-view-spread").addEventListener("click", () => { pdfViewMode = "spread"; renderPdfView(); });
  document.getElementById("pdf-view-stream").addEventListener("click", () => { pdfViewMode = "stream"; renderPdfView(); });
  document.getElementById("pdf-fit-width").addEventListener("click", () => { pdfFitMode = "width"; pdfZoom = 1.0; renderPdfView(); });
  document.getElementById("pdf-fit-page").addEventListener("click", () => { pdfFitMode = "page"; pdfZoom = 1.0; renderPdfView(); });
  document.getElementById("pdf-prev").addEventListener("click", () => stepPdfPage(-1));
  document.getElementById("pdf-next").addEventListener("click", () => stepPdfPage(1));
  document.getElementById("spread-prev-bottom").addEventListener("click", () => stepPdfPage(-1));
  document.getElementById("spread-next-bottom").addEventListener("click", () => stepPdfPage(1));
  document.getElementById("pdf-page-input").addEventListener("change", e => {
    const val = parseInt(e.target.value, 10);
    if (Number.isFinite(val)) jumpPdfPage(val);
  });
  document.getElementById("pdf-zoom-out").addEventListener("click", () => {
    pdfZoom = Math.max(0.65, +(pdfZoom - 0.15).toFixed(2));
    renderPdfView();
  });
  document.getElementById("pdf-zoom-reset").addEventListener("click", () => {
    pdfZoom = 1.0;
    renderPdfView();
  });
  document.getElementById("pdf-zoom-in").addEventListener("click", () => {
    pdfZoom = Math.min(1.75, +(pdfZoom + 0.15).toFixed(2));
    renderPdfView();
  });
  document.getElementById("pdf-night-toggle").addEventListener("click", () => {
    pdfNightPaper = !pdfNightPaper;
    syncThemeButtons();
  });
  window.addEventListener("resize", () => {
    if (!readerOpen || curMode !== "pdf" || !pdfDoc) return;
    clearTimeout(pdfResizeTimer);
    pdfResizeTimer = setTimeout(() => renderPdfView(), 180);
  });

  // Draggable TOC width splitter for BOTH Web Editorial Reader & PDF Book Desk
  const applyTocWidth = w => {
    tocWidth = Math.max(176, Math.min(440, Math.round(w)));
    document.getElementById("reader-overlay").style.setProperty("--toc-w", `${tocWidth}px`);
  };
  applyTocWidth(Number.isFinite(tocWidth) ? tocWidth : 256);

  const bindTocResizer = (el, isPdf) => {
    if (!el) return;
    el.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      e.preventDefault();
      const startX = e.clientX;
      const startW = tocWidth;
      el.classList.add("dragging");
      el.setPointerCapture(e.pointerId);
      document.body.style.userSelect = "none";
      document.body.style.cursor = "col-resize";

      const onMove = ev => {
        applyTocWidth(startW + (ev.clientX - startX));
      };
      const onUp = () => {
        el.classList.remove("dragging");
        document.body.style.userSelect = "";
        document.body.style.cursor = "";
        try { localStorage.setItem("notes-toc-width", String(tocWidth)); } catch (_) {}
        el.removeEventListener("pointermove", onMove);
        el.removeEventListener("pointerup", onUp);
        el.removeEventListener("pointercancel", onUp);
        if (isPdf && pdfDoc && curMode === "pdf") renderPdfView();
      };
      el.addEventListener("pointermove", onMove);
      el.addEventListener("pointerup", onUp);
      el.addEventListener("pointercancel", onUp);
    });
    el.addEventListener("dblclick", () => {
      applyTocWidth(256);
      try { localStorage.setItem("notes-toc-width", "256"); } catch (_) {}
      if (isPdf && pdfDoc && curMode === "pdf") renderPdfView();
    });
  };
  bindTocResizer(document.getElementById("web-toc-resizer"), false);
  bindTocResizer(document.getElementById("pdf-toc-resizer"), true);

  // Global keyboard shortcuts
  document.addEventListener("keydown", e => {
    if (readerOpen) {
      if (e.key === "Escape") { closeReader(false); return; }
      if (curMode === "pdf" && document.activeElement.tagName !== "INPUT") {
        if (e.key === "ArrowLeft" || e.key === "k") { e.preventDefault(); stepPdfPage(-1); }
        else if (e.key === "ArrowRight" || e.key === "j") { e.preventDefault(); stepPdfPage(1); }
      }
      return;
    }
    if ((e.key === "/" || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) && document.activeElement !== searchEl) {
      e.preventDefault();
      searchEl.focus();
    }
  });

  const brandHome = document.getElementById("brand-home");
  if (brandHome) {
    brandHome.addEventListener("click", e => {
      e.preventDefault();
      if (readerOpen) closeReader(true);
      showHomeView(true);
    });
  }



  const resp = await fetch("manifest.json", { cache: "no-cache" });
  DATA = await resp.json();

  document.title = `${DATA.site.title} · ${DATA.site.org || DATA.site.subtitle}`;
  document.getElementById("nav-title").textContent = DATA.site.title;
  document.getElementById("nav-sub").textContent = DATA.site.subtitle;
  const heroOrgEl = document.getElementById("hero-org");
  if (heroOrgEl) {
    heroOrgEl.textContent = DATA.site.org || "";
    heroOrgEl.hidden = !DATA.site.org;
  }
  const footerOrgEl = document.getElementById("footer-org");
  if (footerOrgEl && DATA.site.org) footerOrgEl.textContent = DATA.site.org;
  document.getElementById("hero-title").textContent = DATA.site.title;
  document.getElementById("hero-en").textContent = DATA.site.subtitle;
  document.getElementById("hero-desc").textContent = DATA.site.description;
  const repoEl = document.getElementById("repo-link");
  if (repoEl) repoEl.href = DATA.site.repoUrl;
  const clEl = document.getElementById("footer-changelog");
  if (clEl) clEl.href = `${DATA.site.repoUrl}/blob/main/CHANGELOG.md`;
  const issEl = document.getElementById("footer-issue");
  if (issEl) issEl.href = `${DATA.site.repoUrl}/issues`;

  const dateOnly = (DATA.updatedAt || "").split(" ")[0].replace(/-/g, ".");
  document.getElementById("colophon-stats").innerHTML = `
    <span>${String(DATA.stats.courseCount).padStart(2, "0")} 门课程</span>
    <span class="sep">/</span>
    <span>${String(DATA.stats.docCount).padStart(2, "0")} 份资料</span>
    <span class="sep">/</span>
    <span>${DATA.stats.totalPages} 页</span>
    <span class="sep">/</span>
    <span>${esc(dateOnly)}</span>
  `;

  // A visitor may already have typed while the manifest was loading.
  query = searchEl.value;
  renderCoursePills();
  renderCourses();
  syncTopRule();
  ensureSearchIndex();
  if (query.trim() && document.activeElement === searchEl) renderSearchDropdown();
  // The same history traversal may emit both popstate and hashchange.
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}

init().catch(err => {
  document.getElementById("courses-root").innerHTML =
    `<div class="empty-state">加载课程清单失败：${esc(err.message)}</div>`;
});
