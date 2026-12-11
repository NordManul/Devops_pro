"use strict";

const byId = (id) => document.getElementById(id);
const categories = {
  social: "Общение и соцсети",
  news: "Новости",
  entertainment: "Развлечения",
  shopping: "Покупки и услуги",
  education: "Учёба и справочные материалы",
  technology: "Разработка и технологии",
  other: "Другое",
};
const statusLabels = {
  safe: "Проверка пройдена",
  review: "Требует проверки",
  unscored: "Без оценки модели",
};
const number = new Intl.NumberFormat("ru-RU");
const plural = new Intl.PluralRules("ru-RU");
const formIndex = { one: 0, few: 1, many: 2, other: 2 };
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
const dateTime = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });
const shortDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short" });
const dayTitle = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long" });
const weekday = new Intl.DateTimeFormat("ru-RU", { weekday: "long" });
const monthTitle = new Intl.DateTimeFormat("ru-RU", { month: "long", year: "numeric" });
const time = new Intl.DateTimeFormat("ru-RU", { timeStyle: "short" });
const PAGE_SIZE = 100;
const file = byId("file");
const domainFilter = byId("domain");
const status = byId("status");
const state = {
  data: null, events: [], tab: "overview", month: null, day: null, dayMode: null,
  activeEvent: null, exactDomain: false, limits: {}, busy: false,
};

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function button(label, action, className) {
  const node = element("button", label, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function countWithForms(count, forms) {
  return number.format(count) + " " + forms[formIndex[plural.select(count)]];
}

const visits = (count) => countWithForms(count, ["посещение", "посещения", "посещений"]);
const domains = (count) => countWithForms(count, ["домен", "домена", "доменов"]);
const upperFirst = (value) => value.charAt(0).toUpperCase() + value.slice(1);
const monthLabel = (date) => upperFirst(monthTitle.format(date).replace(/\s+г\.$/u, ""));
const calendarDate = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
const firstOfMonth = (date) => new Date(date.getFullYear(), date.getMonth(), 1);
const dayKey = (date) => [date.getFullYear(), date.getMonth() + 1, date.getDate()]
  .map((part, index) => String(part).padStart(index === 0 ? 4 : 2, "0")).join("-");
const monthKey = (date) => dayKey(date).slice(0, 7);
const recent = (a, b) => b.timestamp - a.timestamp || b.index - a.index;
const verdictGroup = (verdict) => {
  if (verdict === "safe") return "safe";
  if (verdict === "phishing" || verdict === "review") return "review";
  return "unscored";
};
const topic = (event) => Object.hasOwn(categories, event.category) ? event.category : "other";

function matchingEvents() {
  const query = domainFilter.value.trim().toLowerCase();
  if (!query) return state.events;
  return state.events.filter(({ domain, host }) => {
    const name = (domain || "").toLowerCase();
    return state.exactDomain ? name === query : name.includes(query) || (host || "").toLowerCase().includes(query);
  });
}

function monthEvents(events) {
  const key = monthKey(state.month);
  return events.filter((event) => event.monthKey === key);
}

function countVerdicts(events) {
  const counts = { safe: 0, review: 0, unscored: 0 };
  for (const event of events) counts[event.group] += 1;
  return counts;
}

function periodSummary(events) {
  const counts = countVerdicts(events);
  const checked = plural.select(counts.safe) === "one" ? " прошло проверку" : " прошли проверку";
  const review = plural.select(counts.review) === "one" ? " требует проверки" : " требуют проверки";
  const fragments = [visits(events.length), number.format(counts.safe) + checked, number.format(counts.review) + review];
  if (counts.unscored) fragments.push(number.format(counts.unscored) + " без оценки");
  return fragments.join(" · ");
}

function selectDay(date, mode = null, eventIndex = null) {
  state.month = firstOfMonth(date);
  state.day = calendarDate(date);
  state.dayMode = mode;
  state.activeEvent = eventIndex;
  state.limits.calendar = PAGE_SIZE;
}

function goToDay(date, mode, eventIndex) {
  selectDay(date, mode, eventIndex);
  switchTab("calendar", true, true);
}

function switchTab(tab, focus = true, preserveEvent = false) {
  if (!state.data) return;
  if (state.tab !== tab && !preserveEvent) state.activeEvent = null;
  state.tab = tab;
  for (const item of document.querySelectorAll("[data-tab]")) {
    if (item.dataset.tab === tab) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.id !== tab;
  render();
  if (focus) document.querySelector("#" + tab + " h1").focus();
}

function changeMonth(offset) {
  const next = new Date(state.month.getFullYear(), state.month.getMonth() + offset, 1);
  const last = matchingEvents().find((event) => event.monthKey === monthKey(next));
  selectDay(last ? last.date : next);
  state.limits = {};
  render();
}

function renderOverview(events) {
  byId("overview-month").textContent = monthLabel(state.month);
  byId("overview-summary").textContent = periodSummary(events);
  const counts = new Map(Object.keys(categories).map((id) => [id, 0]));
  for (const event of events) {
    if (event.group === "safe") counts.set(topic(event), counts.get(topic(event)) + 1);
  }
  const tiles = document.createDocumentFragment();
  for (const [id, count] of [...counts].sort((a, b) => b[1] - a[1])) {
    const tile = button(null, () => {
      byId("category-filter").value = id;
      state.limits.domains = PAGE_SIZE;
      switchTab("domains");
    }, "cover");
    const art = element("img");
    art.alt = "";
    art.src = "/dashboard/static/covers/" + id + ".webp";
    art.width = art.height = 260;
    tile.append(art, element("strong", categories[id]), element("small", visits(count)));
    tiles.append(tile);
  }
  byId("category-tiles").replaceChildren(tiles);
  byId("review-banner-count").textContent = visits(countVerdicts(events).review) + " за выбранный месяц";
}

function renderCalendar(month, allMatching) {
  const calendarDays = byId("calendar-days");
  const grouped = new Map();
  for (const event of month) {
    if (!grouped.has(event.dayKey)) grouped.set(event.dayKey, []);
    grouped.get(event.dayKey).push(event);
  }

  byId("calendar-month").textContent = monthLabel(state.month);
  const selectedKey = dayKey(state.day);
  const year = state.month.getFullYear();
  const monthIndex = state.month.getMonth();
  const firstDay = new Date(year, monthIndex, 1);
  const lastDay = new Date(year, monthIndex + 1, 0).getDate();
  const days = document.createDocumentFragment();
  for (let gap = 0; gap < (firstDay.getDay() + 6) % 7; gap += 1) {
    const spacer = element("span");
    spacer.setAttribute("aria-hidden", "true");
    days.append(spacer);
  }
  for (let day = 1; day <= lastDay; day += 1) {
    const date = new Date(year, monthIndex, day);
    const key = dayKey(date);
    const dayButton = button(String(day), () => {
      selectDay(date);
      render();
      byId("day-" + key).focus({ preventScroll: true });
    });
    dayButton.id = "day-" + key;
    dayButton.setAttribute("aria-pressed", String(key === selectedKey));
    const label = dayTitle.format(date) + " · " + visits(grouped.get(key)?.length ?? 0);
    dayButton.setAttribute("aria-label", label);
    dayButton.title = label;
    days.append(dayButton);
  }
  calendarDays.replaceChildren(days);

  const items = grouped.get(selectedKey) ?? [];
  const counts = countVerdicts(items);
  byId("day-heading").textContent = dayTitle.format(state.day);
  byId("day-weekday").textContent = upperFirst(weekday.format(state.day));
  const stats = [
    ["Посещения", items.length], ["Проверка пройдена", counts.safe],
    ["Требуют проверки", counts.review, "needs-review"],
  ];
  if (counts.unscored) stats.push(["Без оценки модели", counts.unscored]);
  byId("day-totals").replaceChildren(...stats.map(([label, total, className]) => {
    const block = element("div", null, className);
    block.append(element("dt", label), element("dd", number.format(total)));
    return block;
  }));

  const next = allMatching.findLast((event) => event.group === "review" && event.dayKey > selectedKey);
  const nextButton = byId("next-review-day");
  nextButton.hidden = !next;
  nextButton.onclick = next ? () => goToDay(next.date, "review", next.index) : null;
  nextButton.textContent = next ? "Следующий день с отметкой · " + shortDate.format(next.date) + " ›" : "";

  const defaultMode = counts.safe ? "safe" : counts.review ? "review" : counts.unscored ? "unscored" : "safe";
  const activeMode = state.dayMode ?? defaultMode;
  const filters = [["safe", "Проверка пройдена"], ["review", "Требуют проверки"]];
  if (counts.unscored || activeMode === "unscored") filters.push(["unscored", "Без оценки"]);
  byId("day-filters").replaceChildren(...filters.map(([id, label]) => {
    const filter = button(label + " · " + number.format(counts[id]), () => {
      state.dayMode = id;
      state.activeEvent = null;
      state.limits.calendar = PAGE_SIZE;
      render();
      byId("day-filter-" + id).focus({ preventScroll: true });
    });
    filter.id = "day-filter-" + id;
    filter.setAttribute("aria-pressed", String(id === activeMode));
    return filter;
  }));

  const filtered = items.filter((event) => event.group === activeMode);
  const empty = byId("day-empty");
  empty.hidden = filtered.length !== 0;
  empty.textContent = items.length ? "За этот день нет посещений с выбранным статусом." : "В этот день посещений нет.";
  renderVisitRows("calendar", "day-rows", "day-detail", filtered);
}

function summarizeDomains(events, topicFilter) {
  const groups = new Map();
  for (const event of events) {
    if (event.group !== "safe" || (topicFilter && topic(event) !== topicFilter)) continue;
    const name = event.domain || "";
    if (!groups.has(name)) groups.set(name, { name, last: event, count: 0, topics: new Map() });
    const entry = groups.get(name);
    entry.count += 1;
    const category = topic(event);
    entry.topics.set(category, (entry.topics.get(category) ?? 0) + 1);
  }
  return [...groups.values()];
}

function renderDomains(events) {
  byId("domains-period").textContent = "Посещения, прошедшие проверку · " + monthLabel(state.month);
  const entries = summarizeDomains(events, byId("category-filter").value);
  const sorting = byId("domain-sort").value;
  const byName = (a, b) => a.name.localeCompare(b.name);
  const byLatest = (a, b) => b.last.timestamp - a.last.timestamp || byName(a, b);
  const domainSorts = { name: byName, recent: byLatest,
    visits: (a, b) => b.count - a.count || byLatest(a, b) };
  entries.sort(domainSorts[sorting]);

  const rows = document.createDocumentFragment();
  for (const entry of visibleResults("domains", entries)) {
    const row = element("tr");
    const name = element("td");
    if (entry.name) {
      const openDomain = () => {
        domainFilter.value = entry.name;
        state.exactDomain = true;
        goToDay(entry.last.date, "safe", entry.last.index);
      };
      name.append(button(entry.name, openDomain, "row-link"));
      makeRowClickable(row, openDomain);
    } else {
      name.textContent = "Без домена";
    }
    const leadingTopic = [...entry.topics].sort((a, b) => b[1] - a[1])[0][0];
    row.append(name, element("td", categories[leadingTopic]), element("td", number.format(entry.count)),
      element("td", dateTime.format(entry.last.date)));
    rows.append(row);
  }
  byId("domain-rows").replaceChildren(rows);
  byId("domains-empty").hidden = entries.length !== 0;
}

function renderReview(events) {
  const flagged = events.filter((event) => event.group === "review");
  if (byId("review-sort").value === "risk") {
    flagged.sort((a, b) => (b.phishing_probability ?? -1) - (a.phishing_probability ?? -1) || recent(a, b));
  }
  byId("review-summary").textContent = visits(flagged.length) + " для ручной проверки · " + monthLabel(state.month);
  byId("review-empty").hidden = flagged.length !== 0;
  renderVisitRows("review", "review-rows", "review-detail", flagged);
}

function visibleResults(tab, values) {
  const limit = state.limits[tab] ?? PAGE_SIZE;
  document.querySelector('[data-more="' + tab + '"]').hidden = values.length <= limit;
  return values.slice(0, limit);
}

function makeRowClickable(row, action) {
  row.classList.add("interactive-row");
  row.addEventListener("click", (event) => {
    if (!event.target.closest("button") && !window.getSelection()?.toString()) action();
  });
}

function renderVisitRows(tab, rowId, detailId, events) {
  const body = byId(rowId);
  const rows = document.createDocumentFragment();
  const visible = visibleResults(tab, events);
  for (const event of visible) {
    const row = element("tr");
    const current = event.index === state.activeEvent;
    row.dataset.selected = String(current);
    const pageCell = element("td");
    const select = () => {
      state.activeEvent = event.index;
      const previous = body.querySelector('[data-selected="true"]');
      if (previous) {
        previous.dataset.selected = "false";
        previous.querySelector("button").setAttribute("aria-pressed", "false");
      }
      row.dataset.selected = "true";
      titleButton.setAttribute("aria-pressed", "true");
      showDetail(detailId, event, tab === "review");
    };
    const titleButton = button(event.title || event.domain || "Без заголовка", select, "row-link");
    titleButton.setAttribute("aria-pressed", String(current));
    pageCell.append(titleButton, element("small", event.url, "url-text"));
    row.append(element("td", tab === "review" ? dateTime.format(event.date) : time.format(event.date)), pageCell);
    if (tab === "review") {
      const estimate = event.phishing_probability == null ? "Без оценки" : percent.format(event.phishing_probability);
      row.append(element("td", estimate, "needs-review"));
    } else {
      row.append(element("td", event.domain || "Без домена"),
        element("td", statusLabels[event.group], "verdict-" + event.group));
    }
    makeRowClickable(row, select);
    rows.append(row);
  }
  body.replaceChildren(rows);
  showDetail(detailId, visible.find((event) => event.index === state.activeEvent), tab === "review");
}

function showDetail(detailId, event, openInCalendar) {
  const detail = byId(detailId);
  detail.hidden = !event;
  detail.replaceChildren();
  if (!event) return;
  const heading = element("div", null, "section-heading");
  heading.append(element("h3", event.title || event.domain || "Без заголовка"));
  if (openInCalendar) heading.append(button("Открыть в календаре ›", () => goToDay(event.date, "review", event.index)));
  const text = element("p", event.url, "url-text");
  const information = element("dl", null, "event-fields");
  for (const [label, value] of [
    ["Посещение", dateTime.format(event.date)], ["Домен", event.domain || "Без домена"],
    ["Тип перехода", event.transition_type], ["Результат проверки", statusLabels[event.group]],
    ["Оценка риска по модели", event.phishing_probability == null ? "Нет оценки" : percent.format(event.phishing_probability)],
  ]) {
    const field = element("div");
    field.append(element("dt", label), element("dd", value));
    information.append(field);
  }
  const sourceSignals = event.signals ?? [];
  const signals = element(sourceSignals.length ? "ul" : "p");
  if (sourceSignals.length) signals.append(...sourceSignals.map((signal) => element("li", signal)));
  else signals.textContent = "Отмеченных признаков нет.";
  detail.append(heading, text, information, element("h4", "Признаки адреса"), signals);
}

function render() {
  if (!state.data) return;
  const matches = matchingEvents();
  const month = monthEvents(matches);
  const reviewCount = byId("review-count");
  const flagged = countVerdicts(month).review;
  reviewCount.textContent = number.format(flagged);
  reviewCount.hidden = flagged === 0;
  if (state.tab === "overview") renderOverview(month);
  if (state.tab === "calendar") renderCalendar(month, matches);
  if (state.tab === "domains") renderDomains(month);
  if (state.tab === "review") renderReview(month);

  const summary = state.data.summary;
  byId("footer").textContent = [
    "Обработано " + number.format(summary.visits_analyzed) + " из " + number.format(summary.visits_total),
    domains(summary.unique_domains), "За месяц " + visits(month.length),
  ].join(" · ");
}

function installResults(data) {
  state.data = data;
  state.events = data.events.map((event) => {
    const date = new Date(event.visit_time);
    return { ...event, date, timestamp: date.getTime(), dayKey: dayKey(date),
      monthKey: monthKey(date), group: verdictGroup(event.verdict) };
  }).sort(recent);
  selectDay(state.events[0]?.date ?? new Date());
  state.exactDomain = false;
  state.limits = {};
  domainFilter.value = "";
  byId("category-filter").value = "";
  byId("domain-sort").value = "visits";
  byId("review-sort").value = "recent";
  const isDemo = data.source.mode === "demo";
  const sourceName = isDemo ? "Демонстрационная история" : (data.source.filename || "Файл истории");
  byId("source-name").textContent = sourceName;
  byId("sidebar-source").textContent = sourceName;
  byId("source-mode").textContent = "История обработана";
  byId("source-mode").hidden = false;
  byId("api-link").hidden = true;
  byId("domain-filter").hidden = false;
  byId("source-period").textContent = data.summary.period ? [
    shortDate.format(new Date(data.summary.period.from)), dateTime.format(new Date(data.summary.period.to)),
  ].join(" — ") : "Посещений нет";
  byId("landing").hidden = true;
  byId("results").hidden = false;
  for (const item of document.querySelectorAll("[data-tab]")) item.disabled = false;
  switchTab("overview");
}

async function analyze(endpoint, options) {
  if (state.busy) return;
  state.busy = true;
  const actions = document.querySelectorAll("[data-analyze]");
  for (const action of actions) action.disabled = true;
  status.removeAttribute("data-error");
  status.textContent = "Анализируем историю…";
  try {
    const response = await fetch(endpoint, options);
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      const message = response.status < 500 && typeof error?.detail === "string"
        ? error.detail : "Сервису не удалось обработать историю. Попробуйте ещё раз.";
      throw new Error(message);
    }
    const data = await response.json();
    installResults(data);
    const notices = [data.source.mode === "demo" ? "Демонстрационная история открыта." : "История обработана."];
    if (data.summary.truncated) notices.push("Достигнут лимит анализируемых посещений.");
    if (data.summary.skipped_rows) notices.push("Пропущено строк: " + number.format(data.summary.skipped_rows) + ".");
    status.textContent = notices.join(" ");
  } catch (error) {
    status.setAttribute("data-error", "");
    status.textContent = error instanceof TypeError
      ? "Не удалось связаться с сервисом. Попробуйте ещё раз." : "Не удалось открыть историю. " + error.message;
  } finally {
    state.busy = false;
    for (const action of actions) action.disabled = false;
  }
}

for (const action of document.querySelectorAll("[data-analyze]")) {
  action.addEventListener("click", () => {
    if (action.dataset.analyze === "demo") analyze("/api/demo");
    else file.click();
  });
}
file.addEventListener("change", () => {
  const history = file.files[0];
  file.value = "";
  if (!history) return;
  const form = new FormData();
  form.set("file", history);
  analyze("/api/analyze", { method: "POST", body: form });
});
for (const tab of document.querySelectorAll("[data-tab]")) {
  tab.addEventListener("click", () => switchTab(tab.dataset.tab));
}
for (const control of document.querySelectorAll("[data-month]")) {
  control.addEventListener("click", () => changeMonth(Number(control.dataset.month)));
}
for (const control of document.querySelectorAll("[data-more]")) {
  control.addEventListener("click", () => {
    const tab = control.dataset.more;
    state.limits[tab] = (state.limits[tab] ?? PAGE_SIZE) + PAGE_SIZE;
    render();
  });
}
byId("open-review").addEventListener("click", () => switchTab("review"));
for (const [key, name] of Object.entries(categories)) {
  const option = element("option", name);
  option.value = key;
  byId("category-filter").append(option);
}
for (const [id, tab] of [["category-filter", "domains"], ["domain-sort", "domains"], ["review-sort", "review"]]) {
  byId(id).addEventListener("change", () => {
    state.limits[tab] = PAGE_SIZE;
    render();
  });
}
domainFilter.addEventListener("input", () => {
  state.exactDomain = false;
  state.activeEvent = null;
  state.limits = {};
  render();
});
byId("time-zone").textContent = "Часовой пояс " + dateTime.resolvedOptions().timeZone;
