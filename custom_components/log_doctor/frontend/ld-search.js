// WP Log Doctor panel - the Search page, <log-doctor-search> (see
// log-doctor-panel.js for how the modules fit together): search every log
// for some text - home-assistant.log (this run's and the previous run's)
// and, on Home Assistant OS / Supervised, the Supervisor, Host and every
// add-on's log (log_search.py). Matches are listed newest first, with the
// match highlighted; click one for the lines around it. The counts per log
// filter the list.

const V = new URL(import.meta.url).search;
const { SWS, downloadFile, num, upgradeProperties } = await import(`./ld-util.js${V}`);

const STATE_KEY = "log_doctor.search";
const PAGE = 200;

const STYLE = `
:host { display: block; }
:host([hidden]) { display: none; }
* { box-sizing: border-box; }
.card {
  background: var(--card-background-color, #fff);
  border-radius: var(--ha-card-border-radius, 12px);
  border: 1px solid var(--divider-color, #e0e0e0);
  margin-bottom: 12px; padding: 14px 16px 16px;
}
h2 { font-size: 16px; font-weight: 500; margin: 0 0 4px; }
.sub { color: var(--secondary-text-color, #727272); font-size: 13px; }
form { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; margin-top: 12px; }
input[type="search"] {
  flex: 1 1 320px; min-width: 0; font: inherit; padding: 8px 10px; border-radius: 6px;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff);
  color: var(--primary-text-color, #212121);
}
input[type="search"]:focus { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: -1px; }
label.opt { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
button.action {
  font: inherit; font-weight: 500; padding: 8px 16px; border-radius: 6px; cursor: pointer;
  border: 1px solid var(--primary-color, #03a9f4); background: var(--primary-color, #03a9f4);
  color: var(--text-primary-color, #fff);
}
button.action.secondary { background: transparent; color: var(--primary-color, #03a9f4); }
button.action:disabled { opacity: 0.5; cursor: default; }
.status { margin-top: 10px; font-size: 13px; color: var(--secondary-text-color, #727272); }
.status.error { color: var(--error-color, #db4437); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 10px; }
.chip {
  font: inherit; font-size: 12px; padding: 4px 10px; border-radius: 14px; cursor: pointer;
  border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color, #212121);
}
.chip[aria-pressed="true"] { background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
.chip:disabled { opacity: 0.45; cursor: default; }
.chip.failed { border-style: dashed; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; justify-content: space-between; }
table { width: 100%; border-collapse: collapse; font-size: 13px; table-layout: fixed; }
th, td { text-align: left; padding: 6px 8px; border-top: 1px solid var(--divider-color, #e0e0e0); vertical-align: top; }
th { font-weight: 500; color: var(--secondary-text-color, #727272); white-space: nowrap; }
col.when { width: 150px; } col.log { width: 170px; } col.level { width: 80px; }
tr.hit { cursor: pointer; }
tr.hit:hover td { background: var(--secondary-background-color, #f5f5f5); }
tr.hit:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: -2px; }
td.when { white-space: nowrap; font-variant-numeric: tabular-nums; color: var(--secondary-text-color, #727272); }
td.log { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
td.line, .context { font-family: var(--code-font-family, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace); font-size: 12px; white-space: pre-wrap; word-break: break-word; }
mark { background: rgba(255, 193, 7, 0.45); color: inherit; border-radius: 2px; padding: 0 1px; }
.level { font-size: 11px; font-weight: 600; letter-spacing: 0.3px; }
.level.ERROR, .level.CRITICAL { color: var(--error-color, #db4437); }
.level.WARNING { color: var(--warning-color, #e68a00); }
.level.DEBUG, .level.INFO { color: var(--secondary-text-color, #727272); }
.caret { color: var(--secondary-text-color, #727272); margin-right: 4px; }
tr.details td { background: var(--secondary-background-color, #f5f5f5); }
.context div { padding: 1px 0; color: var(--secondary-text-color, #727272); }
.context div.match { color: var(--primary-text-color, #212121); font-weight: 600; }
.context .where { font-family: inherit; font-size: 12px; margin-top: 6px; color: var(--secondary-text-color, #727272); }
.empty { padding: 28px 8px; text-align: center; color: var(--secondary-text-color, #727272); }
.more { padding: 12px; text-align: center; }
.label { display: none; }
@media (max-width: 700px) {
  .card { padding: 12px; }
  table, tbody, tr, td { display: block; width: auto; }
  thead, colgroup { display: none; }
  tr.hit { border-top: 1px solid var(--divider-color, #e0e0e0); padding: 6px 0; }
  td { border: 0; padding: 2px 4px; }
  td.log, td.when { display: inline-block; white-space: normal; }
  td.level { display: inline-block; }
}
`;

export class LogDoctorSearch extends HTMLElement {
  constructor() {
    super();
    this._hass = null;
    this._query = "";
    this._caseSensitive = false;
    this._regex = false;
    this._result = null;
    this._error = null;
    this._busy = false;
    this._source = null; // the log the list is filtered to, or null
    this._expanded = new Set();
    this._limit = PAGE;
    try {
      const saved = JSON.parse(localStorage.getItem(STATE_KEY) || "{}");
      this._query = saved.query || "";
      this._caseSensitive = !!saved.case_sensitive;
      this._regex = !!saved.regex;
    } catch (_err) { /* defaults */ }
    this.attachShadow({ mode: "open" });
    this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    this.shadowRoot.addEventListener("keydown", (ev) => this._onKey(ev));
    this.shadowRoot.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this._search();
    });
    this._build();
  }

  set hass(hass) {
    this._hass = hass;
  }

  connectedCallback() {
    upgradeProperties(this, ["hass"]);
  }

  // Called whenever the page is shown.
  activate() {
    const input = this.shadowRoot.querySelector("input[type=search]");
    if (input) setTimeout(() => input.focus(), 0);
  }

  _save() {
    try {
      localStorage.setItem(STATE_KEY, JSON.stringify({ query: this._query, case_sensitive: this._caseSensitive, regex: this._regex }));
    } catch (_err) { /* not remembered */ }
  }

  async _search() {
    const input = this.shadowRoot.querySelector("input[type=search]");
    this._query = input.value;
    this._caseSensitive = this.shadowRoot.querySelector("[name=case]").checked;
    this._regex = this.shadowRoot.querySelector("[name=regex]").checked;
    this._save();
    if (!this._query.trim() || !this._hass || this._busy) return;
    this._busy = true;
    this._error = null;
    this._build();
    try {
      this._result = await this._hass.callWS({
        type: SWS.SEARCH, query: this._query, case_sensitive: this._caseSensitive, regex: this._regex,
      });
      this._source = null;
      this._expanded.clear();
      this._limit = PAGE;
    } catch (err) {
      this._result = null;
      this._error = err.message || err.code || String(err);
    }
    this._busy = false;
    this._build();
  }

  // -- formatting ---------------------------------------------------------

  _when(iso) {
    const d = new Date(iso);
    if (!iso || Number.isNaN(d.getTime())) return "—";
    const opts = { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false };
    try {
      return new Intl.DateTimeFormat("sv-SE", { ...opts, timeZone: this._hass?.config?.time_zone }).format(d);
    } catch (_err) {
      return new Intl.DateTimeFormat("sv-SE", opts).format(d);
    }
  }

  // The line with its matches in <mark>.
  _highlighted(text, spans) {
    const frag = document.createDocumentFragment();
    let at = 0;
    for (const [start, end] of spans || []) {
      if (start < at) continue;
      frag.append(text.slice(at, start));
      const mark = document.createElement("mark");
      mark.textContent = text.slice(start, end);
      frag.appendChild(mark);
      at = end;
    }
    frag.append(text.slice(at));
    return frag;
  }

  _el(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  // -- building -------------------------------------------------------------

  _build() {
    const root = this.shadowRoot;
    const focused = root.activeElement?.matches?.("input[type=search]");
    root.replaceChildren();
    const style = document.createElement("style");
    style.textContent = STYLE;
    root.append(style, this._formCard());
    if (this._result || this._error) root.appendChild(this._resultsCard());
    if (focused) root.querySelector("input[type=search]").focus();
  }

  _formCard() {
    const card = this._el("div", "card");
    card.append(
      this._el("h2", "", "Search all logs"),
      this._el("div", "sub", "Finds every line containing the text in home-assistant.log (this run's and the previous run's) and, on Home Assistant OS, the Supervisor, Host and every add-on's log - all of each, not only warnings and errors."),
    );
    const form = document.createElement("form");
    form.setAttribute("role", "search");
    const input = document.createElement("input");
    input.type = "search";
    input.placeholder = "Text to find, e.g. zigbee, 192.168.1.20 or an entity id";
    input.value = this._query;
    input.setAttribute("aria-label", "Text to find");
    input.spellcheck = false;
    input.autocomplete = "off";
    const opt = (name, label, checked, title) => {
      const l = this._el("label", "opt");
      l.title = title;
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.name = name;
      cb.checked = checked;
      l.append(cb, label);
      return l;
    };
    const go = this._el("button", "action", this._busy ? "Searching…" : "Search");
    go.type = "submit";
    go.disabled = this._busy;
    form.append(
      input, go,
      opt("case", "Match case", this._caseSensitive, "Only lines with the same upper and lower case letters"),
      opt("regex", "Regular expression", this._regex, "Search with a regular expression (Python syntax), e.g. timeout|timed out"),
    );
    card.appendChild(form);
    if (this._error) card.appendChild(this._el("div", "status error", this._error));
    return card;
  }

  _visible() {
    const results = this._result?.results || [];
    return this._source ? results.filter((r) => r.source === this._source) : results;
  }

  _resultsCard() {
    const card = this._el("div", "card");
    const res = this._result;
    if (!res) {
      card.appendChild(this._el("div", "empty", "No results."));
      return card;
    }
    const searched = res.sources.filter((s) => !s.error);
    const withHits = res.sources.filter((s) => s.matches);
    const summary = res.total
      ? `${num(res.total)} ${res.total === 1 ? "line" : "lines"} in ${withHits.length} of ${searched.length} logs`
      : `Not found in any of the ${searched.length} logs searched`;
    const lines = res.sources.reduce((n, s) => n + (s.lines || 0), 0);
    const head = this._el("div", "toolbar");
    const left = this._el("div");
    left.append(
      this._el("h2", "", summary),
      this._el("div", "sub", `${num(lines)} lines searched in ${(res.took_ms / 1000).toFixed(1)} s`
        + (res.supervisor ? "" : res.supervisor_unavailable
          ? ` · Supervisor and add-on logs couldn't be searched: ${res.supervisor_unavailable}`
          : " · Supervisor and add-on logs aren't available on this installation")
        + (res.truncated ? ` · showing the newest ${num(res.results.length)} matches (at most 500 per log)` : "")),
    );
    head.appendChild(left);
    if (res.results.length) {
      const dl = this._el("button", "action secondary", "Download matches");
      dl.dataset.action = "download";
      dl.title = "Save the matches as a text file";
      head.appendChild(dl);
    }
    card.appendChild(head);

    // Each log, with its count: click to show only its matches.
    const chips = this._el("div", "chips");
    const all = this._el("button", "chip", `All logs (${num(res.results.length)})`);
    all.dataset.source = "";
    all.setAttribute("aria-pressed", String(!this._source));
    chips.appendChild(all);
    for (const s of res.sources) {
      const chip = this._el("button", "chip" + (s.error ? " failed" : ""), s.error ? `${s.name} ⚠` : `${s.name} (${num(s.matches)})`);
      chip.dataset.source = s.id;
      chip.disabled = !s.shown;
      chip.title = s.error ? `${s.name}: ${s.error}` : `${num(s.lines)} lines searched`;
      chip.setAttribute("aria-pressed", String(this._source === s.id));
      chips.appendChild(chip);
    }
    card.appendChild(chips);

    const rows = this._visible();
    if (!rows.length) {
      card.appendChild(this._el("div", "empty", res.total ? "Nothing in this log." : `"${res.query}" doesn't appear in any log.`));
      return card;
    }
    const names = Object.fromEntries(res.sources.map((s) => [s.id, s.name]));
    const table = document.createElement("table");
    table.innerHTML = `<colgroup><col class="when"><col class="log"><col class="level"><col></colgroup>
      <thead><tr><th>When</th><th>Log</th><th>Level</th><th>Line</th></tr></thead>`;
    const body = document.createElement("tbody");
    for (const [i, r] of rows.slice(0, this._limit).entries()) {
      const key = `${r.source}:${r.line}`;
      const open = this._expanded.has(key);
      const tr = this._el("tr", "hit");
      tr.dataset.key = key;
      tr.tabIndex = 0;
      tr.setAttribute("aria-expanded", String(open));
      tr.append(
        this._el("td", "when", this._when(r.time)),
        this._el("td", "log", names[r.source] || r.source),
      );
      tr.lastChild.title = names[r.source] || r.source;
      const tdLevel = this._el("td", "level");
      if (r.level) tdLevel.appendChild(this._el("span", `level ${r.level}`, r.level));
      const tdLine = this._el("td", "line");
      tdLine.append(this._el("span", "caret", open ? "▾" : "▸"), this._highlighted(r.text, r.spans));
      if (r.cut) tdLine.append("…");
      tr.append(tdLevel, tdLine);
      body.appendChild(tr);
      if (open) body.appendChild(this._details(r, names));
      if (i > 10_000) break;
    }
    table.appendChild(body);
    card.appendChild(table);
    if (rows.length > this._limit) {
      const more = this._el("div", "more");
      const btn = this._el("button", "action secondary", `Show more (${num(rows.length - this._limit)} left)`);
      btn.dataset.action = "more";
      more.appendChild(btn);
      card.appendChild(more);
    }
    return card;
  }

  _details(r, names) {
    const tr = this._el("tr", "details");
    const td = this._el("td", "context");
    td.colSpan = 4;
    for (const text of r.before) td.appendChild(this._el("div", "", text || " "));
    const match = this._el("div", "match");
    match.appendChild(this._highlighted(r.text, r.spans));
    td.appendChild(match);
    for (const text of r.after) td.appendChild(this._el("div", "", text || " "));
    td.appendChild(this._el("div", "where", `${names[r.source] || r.source}, line ${num(r.line)}`));
    tr.appendChild(td);
    return tr;
  }

  // -- events -----------------------------------------------------------------

  _onClick(ev) {
    const path = ev.composedPath();
    const find = (sel) => path.find((el) => el instanceof Element && el.matches(sel));
    const chip = find("button.chip");
    if (chip) {
      this._source = chip.dataset.source || null;
      this._limit = PAGE;
      this._build();
      return;
    }
    const action = find("[data-action]")?.dataset.action;
    if (action === "more") {
      this._limit += PAGE;
      this._build();
      return;
    }
    if (action === "download") {
      this._download();
      return;
    }
    const row = find("tr.hit");
    // Selecting text in a line doesn't open it.
    if (row && !String(window.getSelection?.() || "")) this._toggle(row.dataset.key);
  }

  _onKey(ev) {
    const row = ev.composedPath().find((el) => el instanceof Element && el.matches("tr.hit"));
    if (row && (ev.key === "Enter" || ev.key === " ")) {
      ev.preventDefault();
      this._toggle(row.dataset.key);
      this.shadowRoot.querySelector(`tr.hit[data-key="${CSS.escape(row.dataset.key)}"]`)?.focus();
    }
  }

  _toggle(key) {
    if (this._expanded.has(key)) this._expanded.delete(key);
    else this._expanded.add(key);
    this._build();
  }

  _download() {
    const res = this._result;
    const names = Object.fromEntries(res.sources.map((s) => [s.id, s.name]));
    const lines = [`Log Doctor search for "${res.query}" - ${this._when(res.searched_at)}`, ""];
    for (const r of this._visible()) {
      lines.push(`[${names[r.source] || r.source}:${r.line}] ${r.text}`);
    }
    const stamp = this._when(res.searched_at).replace(/[^\d]/g, "").slice(0, 12);
    downloadFile(`log-doctor-search-${stamp}.txt`, lines.join("\n") + "\n", "text/plain");
  }
}
