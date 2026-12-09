"use strict";

const byId = (id) => document.getElementById(id);
const demo = byId("demo");
const upload = byId("upload");
const file = byId("file");
const filter = byId("domain");
const status = byId("status");
const labels = {
  review: "Требует проверки",
  unscored: "Без оценки модели",
  phishing: "Повышенная оценка риска",
  safe: "Ниже порога модели",
};
const dates = new Intl.DateTimeFormat("ru-RU", {
  dateStyle: "medium", timeStyle: "medium", timeZone: "UTC",
});
const numbers = new Intl.NumberFormat("ru-RU");
const percentages = new Intl.NumberFormat("ru-RU", {style: "percent", maximumFractionDigits: 1});
let data;
let selected = null;

function element(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function time(value) {
  return dates.format(new Date(value)) + " UTC";
}

function showEvent(event) {
  const container = byId("event");
  container.hidden = !event;
  byId("no-selection").hidden = Boolean(event);
  container.replaceChildren();
  if (!event) return;
  const details = document.createElement("dl");
  for (const [label, value] of [
    ["Заголовок", event.title || "Без заголовка"],
    ["Посещение", time(event.visit_time)],
    ["Домен", event.domain || "Без домена"],
    ["Адрес", event.url],
    ["Тип перехода", event.transition_type],
    ["Оценка", labels[event.verdict] || event.verdict],
    ["Вероятность по модели", event.phishing_probability == null ? "Нет оценки" : percentages.format(event.phishing_probability)],
  ]) {
    details.append(element("dt", label), element("dd", value));
  }
  container.append(details, element("h3", "Признаки адреса"));
  if (!event.signals.length) {
    container.append(element("p", "Отмеченных признаков нет."));
    return;
  }
  const signals = document.createElement("ul");
  for (const signal of event.signals) signals.append(element("li", signal));
  container.append(signals);
}

function summarizeDomains(events) {
  const groups = new Map();
  for (const event of events) {
    if (!groups.has(event.domain)) {
      groups.set(event.domain, {domain: event.domain, visits: 0, urls: new Set(), suspicious: 0});
    }
    const group = groups.get(event.domain);
    group.visits += 1;
    group.urls.add(event.url);
    if (event.verdict === "review" || event.verdict === "phishing") group.suspicious += 1;
  }
  return Array.from(groups.values(), (group) => ({...group, urls: group.urls.size}))
    .sort((a, b) => b.visits - a.visits || a.domain.localeCompare(b.domain));
}

function renderFilter() {
  const query = filter.value.trim().toLowerCase();
  const matches = (item) => (item.domain || "").toLowerCase().includes(query);
  const events = data.events.filter(matches);
  const domains = query ? summarizeDomains(events) : data.summary.domains;
  const domainRows = byId("domain-rows");
  const timeline = byId("timeline");
  domainRows.replaceChildren();
  timeline.replaceChildren();
  byId("match-count").textContent = "Показано посещений: " + numbers.format(events.length);
  byId("no-domains").hidden = domains.length !== 0;
  byId("no-events").hidden = events.length !== 0;

  const rows = document.createDocumentFragment();
  for (const domain of domains) {
    const row = document.createElement("tr");
    for (const value of [domain.domain || "Без домена", domain.visits, domain.urls, domain.suspicious]) {
      row.append(element("td", value));
    }
    rows.append(row);
  }
  domainRows.append(rows);

  if (!events.some((event) => event.index === selected)) selected = null;
  const items = document.createDocumentFragment();
  for (const event of events) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(selected === event.index));
    button.append(
      element("strong", event.title || event.domain || "Без заголовка"),
      element("small", time(event.visit_time) + " · " + (event.domain || "Без домена")),
      element("small", labels[event.verdict] || event.verdict),
    );
    button.addEventListener("click", () => {
      timeline.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
      selected = event.index;
      button.setAttribute("aria-pressed", "true");
      showEvent(event);
    });
    item.append(button);
    items.append(item);
  }
  timeline.append(items);
  showEvent(events.find((event) => event.index === selected));
}

async function analyze(endpoint, options) {
  demo.disabled = upload.disabled = true;
  byId("results").hidden = true;
  status.removeAttribute("data-error");
  status.textContent = "Анализируем историю…";
  try {
    const response = await fetch(endpoint, options);
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      status.setAttribute("data-error", "");
      status.textContent = response.status >= 500
        ? "Сервису не удалось обработать историю. Попробуйте ещё раз."
        : (typeof error?.detail === "string" ? error.detail : "Не удалось открыть выбранный файл.");
      return;
    }
    data = await response.json();
    selected = null;
    filter.value = "";
    for (const [id, value] of [
      ["total", data.summary.visits_total],
      ["analyzed", data.summary.visits_analyzed],
      ["domains-total", data.summary.unique_domains],
      ["review-total", data.summary.suspicious_count],
    ]) byId(id).textContent = numbers.format(value);

    const notices = [data.source.mode === "demo" ? "Демонстрационная история открыта." : "История обработана."];
    if (data.summary.truncated) notices.push("Достигнут лимит анализируемых посещений.");
    if (data.summary.skipped_rows) notices.push("Пропущено строк: " + numbers.format(data.summary.skipped_rows) + ".");
    status.textContent = notices.join(" ");
    byId("results").hidden = false;
    renderFilter();
  } catch {
    byId("results").hidden = true;
    status.setAttribute("data-error", "");
    status.textContent = "Не удалось получить результат. Проверьте, что сервис запущен, и попробуйте ещё раз.";
  } finally {
    demo.disabled = upload.disabled = false;
  }
}

demo.addEventListener("click", () => analyze("/api/demo"));
upload.addEventListener("click", () => file.click());
file.addEventListener("change", () => {
  const history = file.files[0];
  file.value = "";
  if (!history) return;
  const form = new FormData();
  form.set("file", history);
  analyze("/api/analyze", {method: "POST", body: form});
});
filter.addEventListener("input", renderFilter);
