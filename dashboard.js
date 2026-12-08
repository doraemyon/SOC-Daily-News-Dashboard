"use strict";
const byId = id => document.getElementById(id);
const unicodeDate = new Intl.DateTimeFormat("ko-KR", {
  month: "long", day: "numeric", weekday: "short", timeZone: "Asia/Seoul"
});
const labelDate = iso => unicodeDate.format(new Date(iso + "T12:00:00+09:00"));
const fieldNames = {title: "제목", press: "언론사", summary: "요약", body: "본문", caption: "사진 설명"};
const fields = ["url", "title", "press", "published", "summary", "body"];
const bodyHasCve = article => /\bCVE-\d{4}-\d{4,}\b/i.test(article.body || "");
const input = byId("article-input");
const edit = byId("edit-dialog");
const settings = byId("calendar-dialog");
const reviewDialog = byId("review-dialog");
let currentPlan;
let draft = {articles: []};
let editing;
let busy = false;
let inspected;
let calendarStatus = {};
let preparedWordText = "";
let pendingReportLogo = null;
let reportLogoObjectUrl = "";
let savedReportLogoUrl = "";
let honeypotPage = 1;
let honeypotLoading = false;
const honeypotSelected = new Map();
let honeypotRequest = 0;

async function api(path, data) {
  const headers = {"X-Report-Client": "dashboard"};
  const options = {headers};
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    options.method = "POST";
    options.body = JSON.stringify(data);
  }
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "대시보드에서 요청을 처리할 수 없습니다.");
  return result;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function iconButton(label, id, handler) {
  const btn = element("button", "icon-button");
  btn.type = "button";
  btn.setAttribute("aria-label", label);
  btn.title = label;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#" + id);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  btn.append(svg);
  btn.onclick = handler;
  btn.disabled = busy;
  return btn;
}

function composerNotice(value, error = false) {
  const status = byId("composer-status");
  status.textContent = value;
  status.toggleAttribute("data-error", error);
}

function result(title, message, error = false, links, files = []) {
  const panel = byId("result-panel");
  panel.hidden = false;
  panel.dataset.mode = error ? "error" : "success";
  byId("result-title").textContent = title;
  byId("result-message").textContent = message;
  byId("downloads").hidden = !links;
  if (links) {
    byId("ko-download").href = "/download/" + links + "/ko";
  }
}

function clearReview() {
  inspected = null;
  byId("result-panel").hidden = true;
}

function updateControls() {
  byId("add-link").disabled = busy || !currentPlan || !input.value.trim();
  byId("review").disabled = busy || !currentPlan || !draft.articles.length;
  byId("add-manual").disabled = busy || !currentPlan;
  byId("import-file").disabled = busy;
  byId("open-honeypot").disabled = busy || !currentPlan;
  byId("anchor-date").disabled = busy;
  byId("calendar-settings").disabled = busy || !currentPlan;
  byId("report-settings").disabled = busy;
  byId("guide-report-settings").disabled = busy;
  byId("guide-calendar-settings").disabled = busy || !currentPlan;
  byId("include-images").disabled = busy || !currentPlan;
  input.disabled = busy;
  document.querySelector(".composer").setAttribute("aria-busy", String(busy));
}

function setBusy(value) {
  busy = value;
  updateControls();
  renderArticles();
}

function showPlan() {
  const {dispatch, window: days, sources, unknown, anchorClosed} = currentPlan;
  byId("dispatch").textContent = labelDate(dispatch);
  const range = days.length === 1 ? labelDate(days[0].date) : labelDate(days[0].date) + " ~ " + labelDate(days.at(-1).date);
  byId("coverage").textContent = "포함하는 뉴스  " + range;
  byId("closures").replaceChildren(...days.filter(d => d.reason).map(d => element("li", "", labelDate(d.date) + " · " + d.reason)));
  byId("calendar-source").textContent = sources.join(" / ");
  if (calendarStatus.error) byId("calendar-source").textContent += " · " + calendarStatus.error;
  byId("calendar-source").classList.toggle("warning-text", unknown.length > 0 || Boolean(calendarStatus.error));
  byId("date-hint").textContent = anchorClosed
    ? "선택한 기준일은 비영업일입니다. 같은 발송일 기사 목록을 열었습니다."
    : "이 날짜의 뉴스가 포함될 다음 영업일 보고서를 엽니다.";
  byId("plan").setAttribute("aria-busy", "false");
}

async function loadPlan(value = "") {
  setBusy(true);
  clearReview();
  try {
    const loaded = await api("plan" + (value ? "?date=" + encodeURIComponent(value) : ""));
    const changed = currentPlan?.dispatch !== loaded.plan.dispatch;
    currentPlan = loaded.plan;
    calendarStatus = loaded.calendar || {};
    draft = loaded.draft;
    byId("anchor-date").value = currentPlan.anchor;
    showPlan();
    if (changed) composerNotice("");
  } catch (error) {
    if (currentPlan) byId("anchor-date").value = currentPlan.anchor;
    result("달력을 열 수 없습니다", error.message, true);
  } finally {
    setBusy(false);
  }
}

function renderArticles() {
  const groups = byId("article-groups");
  groups.replaceChildren();
  byId("article-count").textContent = draft.articles.length;
  byId("empty-list").hidden = draft.articles.length > 0;
  const list = element("ul", "article-list");
  for (const article of draft.articles) {
    const row = element("li", "article-row");
    const title = article.title || (article.url && new URL(article.url).hostname) || "제목 없는 기사";
    row.append(element("span", "item-icon", "N"));
    const text = element("div", "item-content");
    const headline = element(article.url ? "a" : "div", "item-title", title);
    if (article.url) {
      headline.href = article.url;
      headline.target = "_blank";
      headline.rel = "noopener noreferrer";
    }
    const details = element("div", "item-meta");
    if (bodyHasCve(article)) details.append(element("span", "item-status check", "본문 내 CVE 포함"));
    const complete = article.title && article.press && article.published && article.body;
    details.append(element("span", "item-status" + (complete ? "" : " check"), article.discoveryUrl ? "원문 주소 확인 필요" : complete ? "입력 완료" : "확인 필요"));
    if (article.press) details.append(element("span", "", article.press));
    if (article.published) details.append(element("span", "", article.published));
    if (article.images?.length) details.append(element("span", "", "사진 " + article.images.length + "장"));
    text.append(headline, details);
    row.append(text, iconButton("편집 · " + title, "edit", () => openEdit(article)),
      iconButton("목록에서 빼기 · " + title, "close", () => mutate({...draft, articles: draft.articles.filter(a => a.id !== article.id)})));
    list.append(row);
  }
  groups.append(list);
}

function payload(next = draft) {
  return {...next, anchor: currentPlan.anchor, dispatch: currentPlan.dispatch,
    includeImages: byId("include-images").checked};
}

async function persist(next) {
  const stored = await api("draft", payload(next));
  draft = stored.draft || next;
  clearReview();
}

async function mutate(next) {
  setBusy(true);
  try {
    await persist(next);
  } catch (error) {
    composerNotice(error.message, true);
  } finally {
    setBusy(false);
  }
}

function newArticle(url = "", title = "") {
  return {id: crypto.randomUUID(), language: "ko", url, title, press: "", published: "", summary: "", body: "", images: []};
}

async function addLinks() {
  if (busy || !currentPlan || !input.value.trim()) return;
  setBusy(true);
  composerNotice("기사 주소 확인 중…");
  try {
    const {articles, errors = []} = await api("parse", {text: input.value});
    if (!articles.length) throw new Error(errors[0]?.error || "원문 주소를 확인할 수 없습니다.");
    const used = new Set(draft.articles.map(a => a.resolved || a.url));
    const next = articles.filter(a => !used.has(a.url)).map(a => newArticle(a.url, a.title));
    if (!next.length) {
      composerNotice("목록에 이미 있는 기사입니다.");
      return;
    }
    let complete = 0;
    let unavailable = 0;
    const importErrors = errors.map(item => item.error);
    for (let i = 0; i < next.length; i += 3) {
      await Promise.all(next.slice(i, i + 3).map(async article => {
        let page;
        try { page = await api("article", {url: article.url}); } catch { page = {error: true}; }
        if (typeof page.error === "string") importErrors.push(page.error);
        if (!page.error) {
          for (const key of ["press", "published", "summary", "body"]) {
            const sizes = {press: 160, published: 45, summary: 1000, body: 50000};
            if (typeof page[key] === "string") article[key] = page[key].slice(0, sizes[key]);
          }
          article.title ||= String(page.title || "").slice(0, 500);
          if (page.discoveredVia === "honeypot") {
            article.url = page.resolved;
            article.title = String(page.title || article.title).slice(0, 500);
          }
          article.resolved = page.resolved;
          article.images = page.images || [];
          article.extraction = page.extraction;
        }
        if (!article.body || !article.press || !article.published) unavailable += 1;
        complete += 1;
        composerNotice("기사 확인 중 · " + complete + " / " + next.length);
      }));
    }
    const known = new Set(draft.articles.map(a => a.resolved || a.url));
    const unique = next.filter(article => {
      const key = article.resolved || article.url;
      if (known.has(key)) return false;
      known.add(key);
      return true;
    });
    if (draft.articles.length + unique.length > 100) throw new Error("발송일당 100건까지 담을 수 있습니다.");
    await persist({...draft, articles: [...draft.articles, ...unique]});
    input.value = "";
    composerNotice(unique.length + "건을 추가했습니다." + (next.length > unique.length ? " 중복 기사 " + (next.length-unique.length) + "건은 제외했습니다." : "") +
      (unavailable ? " " + unavailable + "건은 기사 정보 확인이 필요합니다." : "") +
      (importErrors.length ? " " + importErrors[0] : ""), importErrors.length > 0);
  } catch (error) {
    composerNotice(error.message, true);
  } finally {
    setBusy(false);
  }
}

function openEdit(article, target) {
  editing = article;
  const form = byId("edit-form");
  for (const key of fields) form.elements[key].value = article[key] || "";
  form.elements.pictureUrls.value = (article.images || []).map(image => image.url).join("\n");
  byId("edit-title").textContent = "기사 정보";
  byId("edit-message").textContent = "";
  byId("reload-article").disabled = !article.url;
  edit.showModal();
  if (target && form.elements[target]) form.elements[target].focus();
}

byId("edit-form").onsubmit = async event => {
  event.preventDefault();
  if (busy) return;
  const values = Object.fromEntries(new FormData(event.currentTarget));
  const photoText = values.pictureUrls || "";
  delete values.pictureUrls;
  const item = {...editing, ...values};
  const photoUrls = [...new Set(photoText.split(/\r?\n/).map(url => url.trim()).filter(Boolean))];
  item.images = photoUrls.map(url => ({url, caption: (editing.images || []).find(image => image.url === url)?.caption || ""}));
  if (item.url !== editing.url) {
    item.resolved = ""; item.extraction = {};
    if (photoText === (editing.images || []).map(image => image.url).join("\n")) item.images = [];
  }
  if (!item.title.trim() && !item.url.trim()) {
    byId("edit-message").textContent = "제목이나 원문 링크를 입력하세요.";
    return;
  }
  const old = draft.articles.some(a => a.id === item.id);
  setBusy(true);
  try {
    await persist({...draft, articles: old
      ? draft.articles.map(a => a.id === item.id ? item : a) : [...draft.articles, item]});
    edit.close();
  } catch (error) {
    byId("edit-message").textContent = error.message;
  } finally {
    setBusy(false);
  }
};

byId("reload-article").onclick = async () => {
  if (busy) return;
  const form = byId("edit-form");
  const url = form.elements.url.value.trim();
  if (!url) return;
  const button = byId("reload-article");
  button.disabled = true;
  setBusy(true);
  try {
    byId("edit-message").textContent = "원문 본문을 가져오는 중…";
    const page = await api("article", {url});
    if (page.error) throw new Error(page.error);
    for (const key of fields.filter(key => key !== "url")) {
      if (typeof page[key] === "string") form.elements[key].value = page[key];
    }
    editing = {...editing, resolved: page.resolved, images: page.images || [], extraction: page.extraction};
    form.elements.pictureUrls.value = (page.images || []).map(image => image.url).join("\n");
    byId("edit-message").textContent = "본문과 관련 사진을 자동으로 정리했습니다.";
  } catch (error) {
    byId("edit-message").textContent = error.message;
  } finally {
    button.disabled = false;
    setBusy(false);
  }
};

for (const button of document.querySelectorAll("[data-close]")) button.onclick = () => button.closest("dialog").close();
byId("anchor-date").onchange = event => { if (event.target.value) loadPlan(event.target.value); };
byId("include-images").onchange = clearReview;
byId("edit-form").elements.url.oninput = event => {
  byId("reload-article").disabled = !event.target.value.trim();
};
byId("add-manual").onclick = () => openEdit(newArticle());
byId("add-link").onclick = addLinks;
function updateHoneypotSelection() {
  byId("honeypot-import").disabled = honeypotLoading || !honeypotSelected.size;
  byId("honeypot-import").textContent = honeypotSelected.size ? "선택한 " + honeypotSelected.size + "건 담기" : "선택 기사 담기";
}
async function loadHoneypot(page = 1) {
  if (honeypotLoading) return;
  const request = ++honeypotRequest;
  honeypotLoading = true;
  updateHoneypotSelection();
  byId("honeypot-query").disabled = true;
  byId("honeypot-search").querySelector("button").disabled = true;
  byId("honeypot-prev").disabled = byId("honeypot-next").disabled = true;
  byId("honeypot-status").textContent = "공개 기사 목록을 불러오는 중…";
  try {
    const params = new URLSearchParams({date: currentPlan.anchor, page: String(page), q: byId("honeypot-query").value.trim()});
    const data = await api("honeypot?" + params);
    if (request !== honeypotRequest) return;
    honeypotPage = data.page;
    byId("honeypot-source").href = data.source;
    const list = byId("honeypot-results");
    list.replaceChildren();
    data.articles.forEach((article, index) => {
      const row = element("li", "honeypot-result");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.id = "honeypot-choice-" + index;
      checkbox.checked = honeypotSelected.has(article.url);
      checkbox.onchange = () => {
        if (checkbox.checked && honeypotSelected.size >= 50) {
          checkbox.checked = false;
          byId("honeypot-status").textContent = "한 번에 50건까지 선택할 수 있습니다.";
          return;
        }
        if (checkbox.checked) honeypotSelected.set(article.url, article);
        else honeypotSelected.delete(article.url);
        updateHoneypotSelection();
      };
      const label = element("label");
      label.htmlFor = checkbox.id;
      label.append(element("strong", "", article.title), element("small", "", article.source + " · " + article.published));
      const link = element("a", "", "상세 ↗");
      link.href = article.url; link.target = "_blank"; link.rel = "noopener noreferrer";
      row.append(checkbox, label, link);
      list.append(row);
    });
    byId("honeypot-page").textContent = data.page + "페이지";
    byId("honeypot-prev").disabled = data.page <= 1;
    byId("honeypot-next").disabled = !data.hasNext;
    byId("honeypot-status").textContent = data.articles.length ? data.articles.length + "건 · 선택 후 언론사 원문 주소를 가져옵니다." + (data.cached ? " · 최근 조회 결과" : "") : (data.hasNext ? "이번 페이지에는 국문 기사가 없습니다. 다음 페이지를 확인하세요." : "해당 기간과 검색어에 맞는 국문 기사가 없습니다.");
  } catch (error) {
    if (request !== honeypotRequest) return;
    byId("honeypot-results").replaceChildren();
    byId("honeypot-status").textContent = error.message;
    byId("honeypot-page").textContent = "";
  } finally {
    if (request === honeypotRequest) {
      honeypotLoading = false;
      byId("honeypot-query").disabled = false;
      byId("honeypot-search").querySelector("button").disabled = false;
      updateHoneypotSelection();
    }
  }
}
byId("open-honeypot").onclick = () => {
  honeypotSelected.clear();
  byId("honeypot-query").value = "";
  const days = currentPlan.window;
  byId("honeypot-range").textContent = "발송일 " + currentPlan.dispatch + " · " + days[0].date + " ~ " + days.at(-1).date + " 뉴스";
  byId("honeypot-dialog").showModal();
  loadHoneypot();
};
byId("honeypot-dialog").onclose = () => { honeypotRequest++; honeypotLoading = false; };
byId("honeypot-search").onsubmit = event => { event.preventDefault(); loadHoneypot(1); };
byId("honeypot-prev").onclick = () => loadHoneypot(honeypotPage - 1);
byId("honeypot-next").onclick = () => loadHoneypot(honeypotPage + 1);
byId("honeypot-import").onclick = async () => {
  if (honeypotLoading || !honeypotSelected.size) return;
  honeypotLoading = true;
  updateHoneypotSelection();
  byId("honeypot-status").textContent = "선택한 기사의 언론사 원문 주소를 확인하는 중…";
  try {
    const data = await api("honeypot/resolve", {articles: [...honeypotSelected.values()]});
    if (!data.articles.length) throw new Error(data.errors[0]?.error || "원문 주소를 확인할 수 없습니다.");
    const lines = data.articles.map(article => article.url);
    input.value = [input.value.trim(), ...lines].filter(Boolean).join("\n\n");
    byId("honeypot-dialog").close();
    await addLinks();
    if (data.errors.length) composerNotice(byId("composer-status").textContent + " 원문 주소 미확인 " + data.errors.length + "건은 제외했습니다. " + data.errors[0].error, true);
  } catch (error) {
    byId("honeypot-status").textContent = error.message;
  } finally {
    honeypotLoading = false;
    updateHoneypotSelection();
  }
};
input.oninput = updateControls;
input.onkeydown = event => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    addLinks();
  }
};
byId("import-file").onclick = () => byId("file-input").click();
byId("file-input").onchange = async event => {
  const file = event.target.files[0];
  if (file) {
    if (file.size > 600000) {
      composerNotice("텍스트 파일이 너무 큽니다.", true);
    } else {
      const value = await file.text();
      input.value += (input.value ? "\n" : "") + value;
      input.focus();
      updateControls();
    }
    event.target.value = "";
  }
};

byId("calendar-settings").onclick = async () => {
  byId("calendar-message").textContent = "";
  settings.showModal();
  try {
    const {closed, calendar: status} = await api("calendar");
    showCalendarStatus(status);
    byId("extra-closures").value = Object.entries(closed).map(([day, name]) => day + " " + name).join("\n");
  } catch (error) {
    byId("calendar-message").textContent = error.message;
  }
};

function showCalendarStatus(status) {
  byId("calendar-key").placeholder = status?.configured ? "저장된 인증키 사용 · 변경할 때만 입력" : "인증키 입력";
  byId("calendar-key-status").textContent = status?.configured
    ? (status.expired ? status.error : "인증키 등록됨 · 만료일 " + (status.expiresOn || "미등록"))
    : "인증키를 입력하면 다음 실행에서도 사용할 수 있습니다.";
  byId("calendar-issued").value = status?.issuedOn || "";
  byId("calendar-expires").value = status?.expiresOn || "";
}

async function changeCalendar(path, data) {
  const actions = [byId("sync-calendar"), byId("save-closures")];
  for (const button of actions) button.disabled = true;
  const message = byId("calendar-message");
  message.textContent = "달력을 확인하는 중…";
  try {
    const response = await api(path, data);
    byId("calendar-key").value = "";
    await loadPlan(currentPlan.anchor);
    showCalendarStatus(calendarStatus);
    message.textContent = [response.message, response.warning].filter(Boolean).join(" ");
  } catch (error) {
    message.textContent = error.message;
  } finally {
    for (const button of actions) button.disabled = false;
  }
}
byId("sync-calendar").onclick = () => changeCalendar("calendar", {
  date: currentPlan.anchor, key: byId("calendar-key").value,
  issuedOn: byId("calendar-issued").value, expiresOn: byId("calendar-expires").value
});
byId("calendar-issued").onchange = () => { byId("calendar-expires").value = ""; };
byId("save-closures").onclick = () => changeCalendar("closures", {text: byId("extra-closures").value});

function issue(text, id, field) {
  const item = element("li", "issue", text);
  if (id) {
    const button = element("button", "text-button", "편집");
    button.type = "button";
    button.onclick = () => {
      reviewDialog.close();
      openEdit(draft.articles.find(a => a.id === id), field);
    };
    item.append(button);
  }
  return item;
}

function showReview(data) {
  inspected = data;
  const blocked = data.missing.length > 0;
  byId("review-intro").textContent = labelDate(currentPlan.dispatch) + " 발송 예정 · 기사 " + data.count + "건" +
    (byId("include-images").checked ? " · 기사 사진 포함" : " · 기사 사진 제외");
  const issues = byId("review-issues");
  issues.replaceChildren();
  const cveArticles = draft.articles.filter(bodyHasCve);
  if (cveArticles.length) {
    const list = element("ul", "issue-list");
    list.append(...cveArticles.map(article => issue(article.title || "제목 없는 기사", article.id, "body")));
    issues.append(element("h3", "issue-label", "본문 내 CVE 포함"), list);
  }
  for (const [title, rows] of [
    ["입력 확인", data.missing.map(i => issue(i.message, i.id))],
    ["의심 IoC " + data.indicators.length + "건 · 수정하거나 확인 후 그대로 생성할 수 있습니다",
      data.indicators.map(i => issue(i.title + " · " + fieldNames[i.field] + " · " + i.kind + " " + i.value, i.id, i.field))]
  ]) {
    if (!rows.length) continue;
    const list = element("ul", "issue-list");
    list.append(...rows);
    issues.append(element("h3", "issue-label", title), list);
  }
  if (!blocked && !data.indicators.length) issues.append(element("p", "review-clear", "검사 규칙에 해당하는 의심 IoC가 없습니다."));
  byId("confirm-ioc").hidden = !data.indicators.length;
  byId("ioc-checked").checked = false;
  byId("confirm-label").hidden = Boolean(blocked);
  byId("confirm-calendar").hidden = Boolean(blocked || !currentPlan.unknown.length);
  byId("dispatch-checked").checked = false;
  byId("calendar-checked").checked = false;
  byId("review-message").textContent = "";
  byId("remove-indicators").hidden = !data.indicators.length;
  byId("export-label").textContent = "Word 파일 생성";
  refreshExport();
  reviewDialog.showModal();
}

function refreshExport() {
  byId("export").disabled = busy || !inspected || inspected.missing.length > 0 ||
    (inspected.indicators.length > 0 && !byId("ioc-checked").checked) ||
    !byId("dispatch-checked").checked || (currentPlan.unknown.length > 0 && !byId("calendar-checked").checked);
  byId("prepare-word-text").disabled = byId("export").disabled;
}
byId("dispatch-checked").onchange = refreshExport;
byId("calendar-checked").onchange = refreshExport;
byId("ioc-checked").onchange = refreshExport;
byId("remove-indicators").onclick = async () => {
  setBusy(true);
  byId("remove-indicators").disabled = true;
  try {
    const removed = await api("remove-indicators", payload());
    draft = removed.draft;
    const data = await api("review", payload());
    reviewDialog.close();
    setBusy(false);
    showReview(data);
    byId("review-message").textContent = removed.removed + "곳을 [침해지표 삭제]로 바꿨습니다. 편집에서 본문을 확인할 수 있습니다.";
  } catch (error) {
    byId("review-message").textContent = error.message;
  } finally {
    byId("remove-indicators").disabled = false;
    setBusy(false);
    refreshExport();
  }
};
byId("review").onclick = async () => {
  setBusy(true);
  try {
    const data = await api("review", payload());
    setBusy(false);
    showReview(data);
  } catch (error) {
    result("발송 전 확인에 실패했습니다", error.message, true);
    setBusy(false);
  }
};
byId("prepare-word-text").onclick = async () => {
  setBusy(true);
  refreshExport();
  byId("review-message").textContent = "서식과 로고를 담은 경량 Word 텍스트를 준비하는 중…";
  byId("review-message").classList.add("working");
  try {
    const result = await api("word-text", {
      ...payload(), receipt: inspected.receipt, confirmed: true,
      indicatorsConfirmed: byId("ioc-checked").checked,
      calendarConfirmed: byId("calendar-checked").checked
    });
    preparedWordText = result.text;
    byId("word-text-filename").textContent = result.filename;
    byId("word-text-info").textContent = "서식·로고 포함 · 글꼴 파일 제외 · 기사 사진 " + (byId("include-images").checked ? "포함" : "제외") +
      " · " + (result.characters ?? result.text.length).toLocaleString("ko-KR") + "자" +
      " · " + (result.textBytes / 1024).toLocaleString("ko-KR", {maximumFractionDigits: 1}) + " KB (UTF-8)" +
      (result.imageWarnings.length ? " · 사진을 받지 못한 기사 " + result.imageWarnings.length + "건" : "");
    byId("word-text-status").textContent = "";
    reviewDialog.close();
    byId("word-text-dialog").showModal();
  } catch (error) {
    byId("review-message").textContent = error.message;
  } finally {
    byId("review-message").classList.remove("working");
    setBusy(false);
    refreshExport();
  }
};

async function copyWordText(value, message) {
  try {
    await navigator.clipboard.writeText(value);
    byId("word-text-status").textContent = message;
  } catch {
    byId("word-xml-details").open = true;
    byId("word-xml").value = value;
    byId("word-xml").focus();
    byId("word-xml").select();
    byId("word-text-status").textContent = "자동 복사를 사용할 수 없어 텍스트를 선택했습니다. Ctrl+C로 복사하세요.";
  }
}

byId("copy-word-all").onclick = () => copyWordText(preparedWordText, "복사했습니다. 로컬 메모장에 붙여넣고 안내된 이름으로 저장하세요.");
byId("word-xml-details").ontoggle = () => {
  if (byId("word-xml-details").open && !byId("word-xml").value) byId("word-xml").value = preparedWordText;
};
byId("word-text-dialog").onclose = () => {
  preparedWordText = "";
  byId("word-xml").value = "";
  byId("word-xml-details").open = false;
};
byId("export").onclick = async () => {
  setBusy(true);
  refreshExport();
  const status = byId("review-message");
  status.textContent = "Word 파일 생성 중…";
  status.classList.add("working");
  try {
    const {token, files, imageWarnings = []} = await api("export", {
      ...payload(), receipt: inspected.receipt, confirmed: true,
      indicatorsConfirmed: byId("ioc-checked").checked,
      calendarConfirmed: byId("calendar-checked").checked
    });
    reviewDialog.close();
    const count = files.length;
    const message = labelDate(currentPlan.dispatch) + " 발송용입니다." +
      (imageWarnings.length ? " 사진을 받지 못한 기사 " + imageWarnings.length + "건이 있습니다. 원문 연결을 확인하세요." : "");
    result("Word 파일 " + count + "개가 준비됐습니다", message, false, token, files);
    byId(files[0] + "-download").click();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    status.classList.remove("working");
    setBusy(false);
    refreshExport();
  }
};

function clearPendingReportLogo() {
  pendingReportLogo = null;
  byId("report-logo-file").value = "";
  if (reportLogoObjectUrl) URL.revokeObjectURL(reportLogoObjectUrl);
  reportLogoObjectUrl = "";
}

function renderReportLogo() {
  const previewUrl = pendingReportLogo ? reportLogoObjectUrl : savedReportLogoUrl;
  const image = byId("report-logo-preview");
  image.hidden = !previewUrl;
  if (previewUrl) image.src = previewUrl;
  else image.removeAttribute("src");
  byId("report-logo-placeholder").toggleAttribute("hidden", Boolean(previewUrl));
  byId("report-logo-title").textContent = pendingReportLogo ? "새 로고가 선택됐습니다" : savedReportLogoUrl ? "로고 이미지 변경" : "로고 이미지 선택";
  const details = byId("report-logo-details");
  details.textContent = pendingReportLogo
    ? pendingReportLogo.name + " · " + (pendingReportLogo.size / 1024).toLocaleString("ko-KR", {maximumFractionDigits: 1}) + " KB"
    : "PNG, JPEG, GIF · 최대 8MB";
  details.title = pendingReportLogo?.name || "";
  byId("choose-report-logo").classList.toggle("has-selection", Boolean(pendingReportLogo));
  const disabled = !byId("report-use-logo").checked || byId("save-report-settings").disabled;
  byId("report-logo-file").disabled = disabled;
  byId("choose-report-logo").classList.toggle("is-disabled", disabled);
  byId("cancel-report-logo").hidden = !pendingReportLogo;
}

byId("report-logo-file").onchange = () => {
  const file = byId("report-logo-file").files[0];
  if (!file) return;
  clearPendingReportLogo();
  const message = byId("report-settings-message");
  if (file.size > 8_000_000 || (file.type && !["image/png", "image/jpeg", "image/gif"].includes(file.type))) {
    message.textContent = "8MB 이하의 PNG, JPEG 또는 GIF 이미지를 선택하세요.";
  } else {
    pendingReportLogo = file;
    reportLogoObjectUrl = URL.createObjectURL(file);
    message.textContent = "미리보기를 확인한 뒤 설정을 저장하세요.";
  }
  renderReportLogo();
};
byId("cancel-report-logo").onclick = () => {
  clearPendingReportLogo();
  renderReportLogo();
  byId("report-settings-message").textContent = "선택을 취소했습니다. 현재 저장된 로고를 사용합니다.";
};
byId("report-use-logo").onchange = renderReportLogo;
byId("report-settings-dialog").onclose = clearPendingReportLogo;

byId("report-settings").onclick = async () => {
  const dialog = byId("report-settings-dialog");
  byId("report-settings-message").textContent = "설정을 읽는 중…";
  clearPendingReportLogo();
  byId("report-logo-file").disabled = true;
  dialog.showModal();
  try {
    const config = await api("report-settings");
    byId("report-author").value = config.author;
    byId("report-font").value = config.font;
    byId("report-use-logo").checked = Boolean(config.logo);
    savedReportLogoUrl = config.logo ? "/api/report-logo?time=" + Date.now() : "";
    renderReportLogo();
    byId("report-settings-message").textContent = "설정은 이 PC에 저장되며 다음 보고서부터 적용됩니다.";
  } catch(error) { byId("report-settings-message").textContent = error.message; }
};
byId("report-settings-form").onsubmit = async event => {
  event.preventDefault();
  const button = byId("save-report-settings");
  button.disabled = true;
  byId("report-logo-file").disabled = true;
  byId("cancel-report-logo").disabled = true;
  const message = byId("report-settings-message");
  try {
    const file = byId("report-use-logo").checked ? pendingReportLogo : null;
    if (file && file.size > 8_000_000) throw new Error("로고는 8MB 이하로 선택하세요.");
    const logoData = file ? await new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("로고 파일을 읽을 수 없습니다."));
      reader.readAsDataURL(file);
    }) : "";
    const saved = await api("report-settings", {author:byId("report-author").value,
      font:byId("report-font").value, useLogo:byId("report-use-logo").checked, logoData});
    message.textContent = saved.message;
    clearPendingReportLogo();
    savedReportLogoUrl = saved.settings.logo ? "/api/report-logo?time=" + Date.now() : "";
    clearReview();
  } catch(error) { message.textContent = error.message; }
  finally {
    button.disabled = false;
    byId("cancel-report-logo").disabled = false;
    renderReportLogo();
  }
};

byId("open-guide").onclick = () => byId("guide-dialog").showModal();
for (const [button, target] of [["guide-report-settings", "report-settings"], ["guide-calendar-settings", "calendar-settings"]]) {
  byId(button).onclick = () => {
    if (byId(target).disabled) return;
    byId("guide-dialog").close();
    byId(target).click();
  };
}

loadPlan();
