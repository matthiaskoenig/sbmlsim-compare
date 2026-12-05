// The dashboard in headless Chrome on the committed fixture of published results, at the width
// of a desktop (1440 px) and of a phone (390 px), light and dark: the comparison of the run times
// it opens on (the distributions and the scatter plots on the first screen of a desktop, the
// filter of the paths, the reference, the phase, the read-out and the selection of a model, the
// engines hidden in every plot), no horizontal scroll of the page, labels of at least 11 px on a
// phone, controls which do not move while the data loads, the filters in the URL, the detail of a
// model with its figure, whose legend toggles a line.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'
//   SITE=site node --test --test-force-exit 'tests/dashboard/*.test.mjs'   # the built site, with the fixture in site/results
//
// `--test-force-exit` ends the run when the tests ended, also when a process of Chrome which
// outlives it keeps a pipe of Node open.
//
// Chrome is driven through its DevTools protocol over the WebSocket of Node, without a package;
// `CHROME` names the browser, else the first of `google-chrome`, `chromium` and
// `chromium-browser` on the path. Without one the tests are skipped.

import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createReadStream, existsSync, mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { extname, join, normalize, resolve } from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const ROOT = resolve(fileURLToPath(new URL("../..", import.meta.url)));

/** Where a path of the server is read from: the built site, or the dashboard and the fixture. */
function fileOf(pathname) {
  const path = normalize(decodeURIComponent(pathname));
  if (process.env.SITE) return join(resolve(ROOT, process.env.SITE), path);
  if (path.startsWith("/dashboard/")) return join(ROOT, "docs", path);
  if (path.startsWith("/results/")) return join(ROOT, "tests/data/published", path.slice("/results/".length));
  return null;
}

const FIXTURE = join(ROOT, "tests/data/published");
const fixture = (path) => JSON.parse(readFileSync(join(FIXTURE, path), "utf8"));
const LATEST = fixture("index.json").runs.at(-1).id;
/** The runs of the benchmark of the variant `channels`: on the releases and on the development heads. */
const RELEASE_RUN = "2026-11-30-bench-1";
const DEVELOP_RUN = "2026-12-01-bench-2";

/**
 * Published results the dashboard has to cope with, served from memory at
 * `/<variant>/results/` beside the dashboard at `/<variant>/dashboard/`: a path to its JSON,
 * `null` for a 404, `undefined` for the file of the fixture.
 */
const VARIANTS = {
  // Eight independent sources and two accuracy-checked peers with opposite directions.
  verified: (path) => {
    if (!path.startsWith(`runs/${LATEST}/summary/`)) return undefined;
    const native = path.endsWith("/native-benchmark.json");
    if (!native && !path.endsWith("/complex-models.json")) return undefined;
    const summary = fixture(path);
    const column = Object.fromEntries(summary.columns.map((name, i) => [name, i]));
    const paths = native ? ["rust", "cpp"] : ["python"];
    const seed = summary.rows.find(row => row[column.engine] === "core" && row[column.path] === paths[0]);
    summary.models = Array.from({ length: 8 }, (_, i) => ({
      id: `source-${i}`, key: String(i), cluster: `sbml:${String(i + 1).padStart(64, "0")}`,
    }));
    summary.rows = summary.models.flatMap((_, i) => ["core", "roadrunner", "copasi"].map((engine, k) => {
      const row = [...seed];
      row[column.model] = i;
      row[column.engine] = engine;
      row[column.path] = k ? paths.at(-1) : paths[0];
      row[column.core_passed] = true;
      row[column.python_passed] = true;
      const seconds = (i + 1) * [1, 2 + i / 10, 0.4 + i / 100][k];
      row[column["t:simulate"]] = seconds;
      row[column["p:simulate"]] = seconds;
      return row;
    }));
    return summary;
  },
  // Historical summaries predate model sizes and verified SBML source groups.
  historical: (path) => {
    if (!path.startsWith(`runs/${LATEST}/summary/`)) return undefined;
    const summary = fixture(path);
    for (const model of summary.models) {
      delete model.size;
      delete model.cluster;
    }
    return summary;
  },
  // nothing published yet, the state before the first run
  empty: () => null,
  nativeonly: (path) => {
    if (path !== `runs/${LATEST}/run.json`) return undefined;
    const run = fixture(path);
    return { ...run, datasets: run.datasets.filter((d) => d.id === "native-benchmark") };
  },
  // the index lists a run whose run.json is not published
  unpublished: (path) => (path === `runs/${LATEST}/run.json` ? null : undefined),
  // a run.json of a shape the dashboard does not read
  // the latest run with the size of every model, which runs since the size was recorded publish
  sized: (path) => {
    const found = path.match(/^runs\/[^/]+\/summary\/[^/]+\.json$/);
    if (!found || !path.startsWith(`runs/${LATEST}/`)) return undefined;
    const summary = fixture(path);
    summary.models = summary.models.map((model, k) => ({
      ...model,
      size: { species: 2 + (k % 7) * 3, parameters: 1 + k, compartments: 1, reactions: k % 5, events: 0 },
    }));
    return summary;
  },
  // a run of the benchmark on the releases and one on the development heads of the engines,
  // after the runs of the corpora, both with the files of the latest run of the fixture
  channels: (path) => {
    const runs = { [RELEASE_RUN]: { kind: "benchmark" }, [DEVELOP_RUN]: { kind: "benchmark", channel: "develop" } };
    if (path === "index.json") {
      const index = fixture(path);
      const latest = index.runs.at(-1);
      index.runs.push(
        { ...latest, id: RELEASE_RUN, created: "2026-11-30T01:00:00+00:00", ...runs[RELEASE_RUN] },
        { ...latest, id: DEVELOP_RUN, created: "2026-12-01T01:00:00+00:00", ...runs[DEVELOP_RUN] },
      );
      return index;
    }
    const found = path.match(/^runs\/([^/]+)\/(.+)$/);
    if (!found || !(found[1] in runs)) return undefined;
    const value = fixture(`runs/${LATEST}/${found[2]}`);
    return found[2] === "run.json" ? { ...value, id: found[1], ...runs[found[1]] } : value;
  },
  unreadable: (path) => {
    if (path !== `runs/${LATEST}/run.json`) return undefined;
    const { notes, datasets, ...run } = fixture(path);
    return run;
  },
};

/** The body of a path of a variant: JSON text, `null` for a 404, `undefined` for the file. */
function variantOf(pathname) {
  const found = pathname.match(/^\/([a-z]+)(\/.*)$/);
  if (!found || !(found[1] in VARIANTS)) return { path: pathname };
  const [, name, path] = found;
  if (!path.startsWith("/results/")) return { path };
  const value = VARIANTS[name](path.slice("/results/".length));
  return value === undefined ? { path } : { path, body: value === null ? null : JSON.stringify(value) };
}

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".wasm": "application/wasm",
};

function serve() {
  const server = createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    const variant = variantOf(url.pathname);
    if (variant.body !== undefined) {
      if (variant.body === null) response.writeHead(404).end();
      else response.writeHead(200, { "content-type": TYPES[".json"] }).end(variant.body);
      return;
    }
    let file = fileOf(variant.path);
    if (file && existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    if (!file || !existsSync(file)) {
      response.writeHead(404).end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" });
    createReadStream(file).pipe(response);
  });
  return new Promise((done) => server.listen(0, "127.0.0.1", () => done(server)));
}

function chromeBinary() {
  if (process.env.CHROME) return process.env.CHROME;
  for (const name of ["google-chrome", "chromium", "chromium-browser"]) {
    if (spawnSync("which", [name]).status === 0) return name;
  }
  return null;
}

/** A session of the DevTools protocol on one page of a browser. */
class Browser {
  static async launch(binary) {
    const profile = mkdtempSync(join(tmpdir(), "dashboard-chrome-"));
    const child = spawn(binary, [
      "--headless=new",
      "--remote-debugging-port=0",
      `--user-data-dir=${profile}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-gpu",
      "--hide-scrollbars",
      "about:blank",
    ]);
    const url = await new Promise((done, fail) => {
      let text = "";
      child.stderr.on("data", (chunk) => {
        text += chunk;
        const found = text.match(/DevTools listening on (ws:\/\/\S+)/);
        if (found) done(found[1]);
      });
      child.on("exit", (code) => fail(new Error(`Chrome ended with ${code}: ${text}`)));
    });
    const browser = new Browser(child, profile, new WebSocket(url));
    await new Promise((done) => browser.socket.addEventListener("open", done, { once: true }));
    const { targetId } = await browser.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await browser.send("Target.attachToTarget", { targetId, flatten: true });
    browser.session = sessionId;
    await browser.page("Page.enable");
    await browser.page("Runtime.enable");
    return browser;
  }

  constructor(child, profile, socket) {
    this.child = child;
    this.profile = profile;
    this.socket = socket;
    this.next = 0;
    this.pending = new Map();
    this.errors = [];
    socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.id != null && this.pending.has(message.id)) {
        const { done, fail } = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) fail(new Error(message.error.message));
        else done(message.result);
      } else if (message.method === "Runtime.exceptionThrown") {
        this.errors.push(message.params.exceptionDetails.exception?.description ?? message.params.exceptionDetails.text);
      } else if (message.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(message.params.type)) {
        this.errors.push(message.params.args.map((a) => a.value ?? a.description).join(" "));
      }
    });
  }

  send(method, params = {}, sessionId = undefined) {
    const id = ++this.next;
    this.socket.send(JSON.stringify({ id, method, params, sessionId }));
    return new Promise((done, fail) => this.pending.set(id, { done, fail }));
  }

  page(method, params = {}) {
    return this.send(method, params, this.session);
  }

  async evaluate(expression) {
    const { result, exceptionDetails } = await this.page("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  }

  async until(expression, what, timeout = 15000) {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      if (await this.evaluate(expression)) return;
      await new Promise((done) => setTimeout(done, 50));
    }
    throw new Error(`timed out waiting for ${what}`);
  }

  async view(width, scheme) {
    const phone = width < 600;
    await this.page("Emulation.setDeviceMetricsOverride", {
      width,
      height: phone ? 844 : 900,
      deviceScaleFactor: 1,
      mobile: phone,
    });
    await this.page("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
  }

  async open(url) {
    await this.page("Page.navigate", { url });
    await this.until("document.readyState === 'complete' && 'ready' in document.body.dataset", `the page ${url}`);
  }

  async close() {
    // Chrome ends its own processes, whose pipes would keep Node waiting
    await Promise.race([this.send("Browser.close").catch(() => {}), new Promise((done) => setTimeout(done, 2000))]);
    this.socket.close();
    const ended = new Promise((done) => (this.child.exitCode !== null ? done() : this.child.once("exit", done)));
    this.child.kill();
    const timer = setTimeout(() => this.child.kill("SIGKILL"), 3000);
    await ended;
    clearTimeout(timer);
    this.child.stderr.destroy();
    this.child.stdout.destroy();
    // a process of Chrome which outlives the browser may still write into its profile, which
    // empties it again while it is removed (ENOTEMPTY): retried, and a temporary directory left
    // behind never fails the tests
    try {
      rmSync(this.profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
    } catch (error) {
      console.log(`the profile ${this.profile} of Chrome is left behind: ${error.message}`);
    }
  }
}

/** The visible texts of the page smaller than a size, as `tag.class: size`. */
const SMALL_TEXT = (size) => `[...document.querySelectorAll("body *")]
  .filter((e) => e.offsetParent !== null && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()))
  .filter((e) => parseFloat(getComputedStyle(e).fontSize) < ${size})
  .map((e) => e.tagName.toLowerCase() + "." + (e.getAttribute("class") ?? "") + ": " + getComputedStyle(e).fontSize)`;

const CHROME = chromeBinary();

describe("the dashboard in Chrome", { skip: CHROME ? false : "no Chrome on the path" }, () => {
  let server;
  let browser;
  let base;

  before(async () => {
    server = await serve();
    base = `http://127.0.0.1:${server.address().port}/dashboard/`;
    browser = await Browser.launch(CHROME);
  });

  after(async () => {
    await browser?.close();
    server?.closeAllConnections();
    server?.close();
  });

  for (const width of [1440, 390]) {
    for (const scheme of ["light", "dark"]) {
      test(`the agreement at ${width} px, ${scheme}`, async () => {
        browser.errors.length = 0;
        await browser.view(width, scheme);
        await browser.page("Page.addScriptToEvaluateOnNewDocument", {
          source: `document.addEventListener("DOMContentLoaded", () => {
            const rect = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
            // at the change of the attribute: \`loaded\` and \`ready\` may come within one frame
            const record = () => { window.__first ??= { filters: rect("#filters"), tabs: rect(".tabs"), run: rect("#run") }; };
            if ("loaded" in document.body.dataset) record();
            else new MutationObserver((changes, observer) => { if ("loaded" in document.body.dataset) { record(); observer.disconnect(); } })
              .observe(document.body, { attributes: true, attributeFilter: ["data-loaded"] });
          });`,
        });
        await browser.open(`${base}?tab=agreement`);
        await browser.until("document.querySelectorAll('#table tbody tr').length > 1", "the table");
        const layout = await browser.evaluate(`(() => {
          const rect = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
          return { scroll: document.documentElement.scrollWidth, inner: innerWidth, first: window.__first, now: { filters: rect("#filters"), tabs: rect(".tabs"), run: rect("#run") },
            background: getComputedStyle(document.body).backgroundColor, overview: document.querySelectorAll("#overview tbody tr").length };
        })()`);
        // the width set and not innerWidth, which a phone widens to fit what overflows
        assert.ok(layout.scroll <= width && layout.inner === width, `the page scrolls sideways: ${layout.scroll} > ${width}`);
        assert.deepEqual(layout.now, layout.first, "a control moved while the data loaded");
        assert.ok(layout.overview >= 6, "the overview has a row per engine and path");
        const dark = layout.background === "rgb(15, 16, 18)";
        assert.equal(dark, scheme === "dark", `the background is ${layout.background}`);
        if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
        assert.deepEqual(browser.errors, []);
      });
    }
  }

  test("the filters and the sorting are kept in the URL", async () => {
    await browser.view(1440, "light");
    await browser.open(`${base}?tab=agreement`);
    await browser.until("document.querySelectorAll('#table tbody tr').length > 1", "the table");
    await browser.evaluate(`(() => {
      const select = document.querySelector("#f-corpus");
      select.value = "biomodels";
      select.dispatchEvent(new Event("change"));
      const engine = document.querySelector("#f-engine");
      engine.value = "copasi";
      engine.dispatchEvent(new Event("change"));
    })()`);
    await browser.until("location.search.includes('engine=copasi')", "the URL");
    const rows = await browser.evaluate(`[...document.querySelectorAll("#table tbody tr")].map((tr) => tr.textContent)`);
    assert.ok(rows.length > 0 && rows.every((text) => text.includes("BIOMD") && text.includes("COPASI")));
    await browser.evaluate(`document.querySelector('[data-sort="core_rel"]').click()`);
    await browser.until("location.search.includes('sort=core_rel')", "the sort in the URL");
    const search = await browser.evaluate("location.search");
    assert.match(search, /corpus=biomodels/);
    assert.match(search, /dir=desc/);
    // the same URL opened again shows the same view
    await browser.open(`${base}${search}`);
    await browser.until("document.querySelectorAll('#table tbody tr').length > 0", "the table");
    assert.equal(await browser.evaluate("document.querySelector('#f-engine').value"), "copasi");
    assert.equal(await browser.evaluate(`document.querySelector('[data-sort="core_rel"]').closest("th").getAttribute("aria-sort")`), "descending");
  });

  for (const width of [1440, 390]) {
    test(`the detail of a model at ${width} px draws every engine and path`, async () => {
      browser.errors.length = 0;
      await browser.view(width, "dark");
      await browser.open(`${base}?model=native-benchmark:hctz`);
      await browser.until("'drawn' in (document.querySelector('#model-figure')?.dataset ?? {})", "the figure");
      const figure = await browser.evaluate(`(() => {
        const entries = [...document.querySelectorAll("#model-figure .sbmlsim-legend-entry")];
        return { scroll: document.documentElement.scrollWidth, inner: innerWidth, legend: entries.map((e) => e.dataset.legend),
          buttons: entries.every((e) => e.getAttribute("role") === "button" && e.tabIndex === 0),
          width: document.querySelector("#model-figure svg").getBoundingClientRect().width,
          box: document.querySelector("#model-figure").clientWidth };
      })()`);
      assert.ok(figure.scroll <= width && figure.inner === width, `the page scrolls sideways: ${figure.scroll} > ${width}`);
      assert.deepEqual(figure.legend, ["core/python", "core/rust", "roadrunner/python", "roadrunner/cpp"]);
      assert.ok(figure.buttons, "every legend entry is a button of the keyboard");
      assert.ok(figure.width <= figure.box, "the figure fits its box");
      // a legend entry hides the lines of its group
      await browser.evaluate(`document.querySelector('#model-figure .sbmlsim-legend-entry[data-legend="roadrunner/cpp"]').dispatchEvent(new MouseEvent("click", { bubbles: true }))`);
      const hidden = await browser.evaluate(`document.querySelectorAll('#model-figure .sbmlsim-hidden[data-legend="roadrunner/cpp"]').length`);
      assert.ok(hidden > 0);
      // the measurements are a table on a desktop and cards on a phone, whose rows hold no
      // empty space and whose badges are not cut off
      const shown = await browser.evaluate(`(() => {
        const visible = (e) => e && getComputedStyle(e).display !== "none";
        const cards = [...document.querySelectorAll("#detail .card")];
        return { table: visible(document.querySelector(".measurements-table")), cards: visible(document.querySelector(".cards")),
          clipped: cards.filter((c) => c.scrollWidth > c.clientWidth).length, count: cards.length,
          tall: Math.max(0, ...cards.map((c) => c.getBoundingClientRect().height)) };
      })()`);
      assert.equal(shown.table, width >= 600);
      assert.equal(shown.cards, width < 600);
      if (width < 600) {
        assert.equal(shown.count, 4);
        assert.equal(shown.clipped, 0);
      }
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  test("the overview counts the corpus runs and the native benchmark apart", async () => {
    await browser.view(1440, "light");
    await browser.open(`${base}?tab=agreement`);
    await browser.until("document.querySelectorAll('#overview tbody tr').length > 1", "the overview");
    const headings = await browser.evaluate(`[...document.querySelectorAll("#overview tr.kind-row")].map((r) => r.textContent)`);
    assert.deepEqual(headings, ["Corpus runs", "Native benchmark"]);
  });

  test("many other results of a row of the overview wrap within its table at 1440 px", async () => {
    // the copasi row of a full run has ten kinds of results, which ran out of the table
    await browser.view(1440, "light");
    await browser.open(`${base}?tab=agreement`);
    await browser.until("document.querySelectorAll('#overview td.others').length > 1", "the overview");
    const fits = await browser.evaluate(`(() => {
      const cell = document.querySelector("#overview td.others");
      const kinds = ["not_read", "differs", "simulation_error", "tolerance", "repeat", "time_limit", "no_reference", "not_converted", "error", "unstable", "not_compared", "unsupported"];
      cell.innerHTML = '<div class="result-counts">' + kinds.map((k) => '<span class="result-count"><span class="badge tone-warning"><span class="symbol">~</span>' + k.replaceAll("_", " ") + '</span> 1234</span>').join("") + "</div>";
      const wrap = cell.closest(".table-wrap");
      const counts = [...cell.querySelectorAll(".result-count")];
      return { fits: wrap.scrollWidth <= wrap.clientWidth, apart: counts.some((c) => c.getClientRects().length > 1), lines: new Set(counts.map((c) => Math.round(c.getBoundingClientRect().top))).size };
    })()`);
    assert.equal(fits.fits, true);
    assert.equal(fits.apart, false);
    assert.ok(fits.lines > 1);
    assert.deepEqual(browser.errors, []);
  });

  for (const width of [1440, 390]) {
    test(`the history at ${width} px draws the runs and lists every series`, async () => {
      browser.errors.length = 0;
      await browser.view(width, "light");
      await browser.open(`${base}?tab=history`);
      await browser.until("'drawn' in (document.querySelector('#history-figure')?.dataset ?? {})", "the history");
      const found = await browser.evaluate(`({ plots: document.querySelectorAll('#history-figure .sbmlsim-plot').length,
        series: document.querySelectorAll('#series tbody tr:not(.kind-row)').length,
        scroll: document.documentElement.scrollWidth, inner: innerWidth })`);
      assert.ok(found.plots >= 5);
      assert.ok(found.series >= 20);
      assert.ok(found.scroll <= width && found.inner === width, `the page scrolls sideways: ${found.scroll} > ${width}`);
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }
  /** Waits until the plots of the comparison of the run times are drawn. */
  const heroDrawn = () =>
    browser.until(
      "['t-dist', 't-scatter'].every((id) => { const e = document.getElementById(id); return e && ('drawn' in e.dataset || e.querySelector('.figure-placeholder:not(:empty)') && !e.textContent.includes('Drawing')); })",
      "the plots of the comparison",
    );

  for (const width of [1440, 390]) {
    for (const scheme of ["light", "dark"]) {
      test(`the dashboard opens on the comparison of the run times at ${width} px, ${scheme}`, async () => {
        browser.errors.length = 0;
        await browser.view(width, scheme);
        await openVariant("sized");
        await heroDrawn();
        const found = await browser.evaluate(`(() => {
          const rect = (s) => document.querySelector(s).getBoundingClientRect();
          return { scroll: document.documentElement.scrollWidth, inner: innerWidth, search: location.search,
            tab: document.querySelector("#tab-timings").getAttribute("aria-selected"),
            firstTab: document.querySelector('.tabs [role="tab"]').id,
            filters: document.querySelector("#filters").hidden,
            dist: 'drawn' in document.querySelector("#t-dist").dataset, scatter: 'drawn' in document.querySelector("#t-scatter").dataset,
            bottom: Math.max(rect("#t-dist").bottom, rect("#t-scatter").bottom), top: rect("#t-dist").top,
            pressed: [...document.querySelectorAll("[data-paths]")].filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent),
            phase: document.querySelector('[data-phase][aria-pressed="true"]').textContent,
            phases: [...document.querySelectorAll(".tc [data-phase]")].map((b) => b.textContent),
            reference: document.querySelector("#tc-ref").value, dataset: document.querySelector("#tc-dataset").value,
            first: document.querySelector("#tc-dataset option").textContent,
            corpora: [...document.querySelectorAll("#t-corpora tbody th")].map((th) => th.textContent),
            chips: [...document.querySelectorAll("[data-series]")].map((c) => c.dataset.series),
            cut: [...document.querySelectorAll(".tc .segment, .chip")].filter((b) => b.scrollWidth > b.clientWidth + 1).map((b) => b.textContent),
            fits: [...document.querySelectorAll(".tfig > svg")].every((svg) => svg.getBoundingClientRect().width <= svg.parentElement.clientWidth + 0.5) };
        })()`);
        assert.ok(found.scroll <= width && found.inner === width, `the page scrolls sideways: ${found.scroll} > ${width}`);
        assert.equal(found.search, "", "the default view writes no query");
        assert.equal(found.tab, "true");
        assert.equal(found.firstTab, "tab-timings");
        assert.equal(found.filters, true, "the filters of the agreement are hidden");
        assert.ok(found.dist && found.scatter, "the distribution and the scatter plot are drawn");
        // the first screen of a desktop shows the comparison without scrolling
        if (width >= 1440) assert.ok(found.bottom <= 900, `the plots end at ${found.bottom} px`);
        assert.deepEqual(found.pressed, ["Python"]);
        assert.equal(found.phase, "Simulate");
        assert.deepEqual(found.phases, ["Simulate", "Load + simulate", "Compile + load + simulate", "Compile", "Load"]);
        assert.equal(found.reference, "core/python");
        // a run of the corpora opens on every corpus together, the overall comparison
        assert.equal(found.dataset, "all");
        assert.equal(found.first, "All corpora");
        assert.deepEqual(found.corpora, ["BioModels", "Complex models", "PEtab benchmark collection", "PEtab test suite", "SBML Test Suite"]);
        assert.deepEqual(found.chips, ["core/python", "roadrunner/python", "copasi/python", "amici/python"]);
        assert.deepEqual(found.cut, [], "a control is cut off");
        assert.ok(found.fits, "a figure fits its box");
        if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
        assert.deepEqual(browser.errors, []);
      });
    }
  }

  test("the filter of the paths chooses the native paths, their reference and keeps them in the URL", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("sized");
    await heroDrawn();
    await browser.evaluate(`document.querySelector('[data-paths="native"]').click()`);
    await browser.until("location.search.includes('paths=native')", "the filter in the URL");
    await heroDrawn();
    await browser.until("document.activeElement?.dataset?.paths === 'native'", "the focus on the control");
    const found = await browser.evaluate(`({ chips: [...document.querySelectorAll("[data-series]")].map((c) => c.dataset.series),
      reference: document.querySelector("#tc-ref").value, title: document.querySelector("#t-dist-title").textContent,
      focus: document.activeElement?.dataset?.paths, bands: [...document.querySelectorAll('#t-dist [data-element^="tlabel/"]')].map((g) => g.dataset.element) })`);
    assert.deepEqual(await browser.evaluate(`[...document.querySelectorAll("[data-paths]")].map(b => b.textContent)`), ["Native", "Python"]);
    assert.equal(await browser.evaluate(`document.querySelector("#tc-dataset").value`), "all");
    assert.deepEqual(await browser.evaluate(`[...document.querySelector("#tc-dataset").options].map(o => o.value)`), ["all", "native-benchmark", "native-biomodels", "native-dosing"]);
    assert.ok(await browser.evaluate(`[...document.querySelector("#tc-ref").options].every(o => !o.value.endsWith("/python"))`));
    assert.ok(await browser.evaluate(`[...document.querySelectorAll("#table tbody tr")].every(tr => ["rust", "cpp"].includes(tr.cells[3].textContent))`));
    assert.deepEqual(found.chips, ["core/rust", "roadrunner/cpp"]);
    assert.equal(found.reference, "core/rust");
    assert.equal(found.title, "Simulate time relative to sbmlsim-core (Rust)");
    assert.equal(found.focus, "native", "the control keeps the focus");
    assert.deepEqual(found.bands, ["tlabel/roadrunner/cpp"]);
    await browser.evaluate(`document.querySelector('[data-paths="python"]').click()`);
    await browser.until("!location.search.includes('paths=')", "the Python paths");
    await heroDrawn();
    // the corpus of the most Python paths, every engine of the corpus runs, unless one is chosen
    assert.deepEqual(await browser.evaluate(`[...document.querySelectorAll("[data-series]")].map((c) => c.dataset.series)`), ["core/python", "roadrunner/python", "copasi/python", "amici/python"]);
    assert.equal(await browser.evaluate(`document.querySelector("#tc-dataset").value`), "all");
    assert.equal(await browser.evaluate(`document.querySelector("#tc-ref").value`), "core/python");
    assert.deepEqual(browser.errors, []);
  });

  test("a run with only one native corpus keeps both modes reachable and defaults to All corpora", async () => {
    await browser.view(390, "light");
    await openVariant("nativeonly");
    assert.match(await browser.evaluate(`document.querySelector("#panel").textContent`), /no Python measurements/);
    await browser.evaluate(`document.querySelector('[data-paths="native"]').click()`);
    await heroDrawn();
    assert.deepEqual(await browser.evaluate(`[...document.querySelector("#tc-dataset").options].map(o => o.value)`), ["all", "native-benchmark"]);
    assert.equal(await browser.evaluate(`document.querySelector("#tc-dataset").value`), "all");
    assert.match(await browser.evaluate(`document.querySelector("#t-scatter-title").parentElement.parentElement.textContent`), /in 1 corpus/);
  });

  for (const [mode, dataset, reference, peerPath] of [
    ["native", "native-benchmark", "Rust", "cpp"],
    ["python", "complex-models", "Python", "python"],
  ]) {
    for (const [width, scheme] of [[1440, "light"], [1440, "dark"], [390, "light"], [390, "dark"]]) {
      test(`verified uncertainty in ${mode} mode at ${width} px, ${scheme}`, async () => {
        await browser.view(width, scheme);
        await openVariant("verified", `?paths=${mode}&corpus=${dataset}`);
        await browser.until("document.querySelector('#t-uncertainty .uncertainty-result.good')", "verified inference");
        const rows = () => browser.evaluate(`[...document.querySelectorAll('#t-uncertainty tbody tr')].map(tr => ({
          engine: tr.cells[0].textContent, tasks: tr.cells[1].textContent, interval: tr.cells[2].textContent,
          p: tr.cells[4].textContent, conclusion: tr.cells[5].textContent,
        }))`);
        const visible = await rows();
        assert.equal(visible.length, 2);
        for (const row of visible) {
          assert.match(row.tasks, /8 source groups/);
          assert.doesNotMatch(row.interval, /unavailable/);
          assert.ok(Number(row.p) > 0 && Number(row.p) < 0.05);
        }
        assert.deepEqual(visible.map(r => r.conclusion).sort(), ["Other engine faster", "sbmlsim-core faster"]);
        if (width < 600) {
          const fits = await browser.evaluate(`[...document.querySelectorAll('#t-uncertainty tbody td')].every(cell => {
            const rect = cell.getBoundingClientRect();
            return rect.width > 0 && rect.left >= 0 && rect.right <= innerWidth;
          })`);
          assert.ok(fits, "all inference values are visible without sideways scrolling");
        }
        const heading = await browser.evaluate("document.querySelector('#t-uncertainty-heading').textContent");
        assert.ok(heading.includes(reference), heading);
        await browser.evaluate(`(() => { const s = document.querySelector('#tc-ref'); s.value = 'roadrunner/${peerPath}'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
        await browser.until(`document.querySelector('#tc-ref').value === 'roadrunner/${peerPath}'`, "new plot reference");
        assert.deepEqual(await rows(), visible);
        await browser.evaluate(`document.querySelector('[data-series="copasi/${peerPath}"]').click()`);
        await browser.until("document.querySelectorAll('#t-uncertainty tbody tr').length === 1", "one visible inference row");
        assert.deepEqual(await rows(), visible.filter(row => !/copasi/i.test(row.engine)));
        assert.ok(await browser.evaluate("document.documentElement.scrollWidth <= innerWidth"));
      });
    }
  }

  test("historical timing summaries show missing source identity without a conclusion", async () => {
    await browser.view(390, "dark");
    await openVariant("historical", "?paths=python&corpus=complex-models");
    await browser.until("document.querySelector('#t-uncertainty tbody tr')", "historical inference");
    const text = await browser.evaluate("document.querySelector('#t-uncertainty tbody').textContent");
    assert.match(text, /Source identity missing/);
    assert.match(text, /95% CI: unavailable/);
    assert.doesNotMatch(text, /sbmlsim-core faster|Other engine faster/);
  });

  test("the reference is chosen, every distribution is relative to it and the line at 1× is it", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "dark");
    await openVariant("sized", "?corpus=native-benchmark");
    await heroDrawn();
    await browser.evaluate(`(() => { const s = document.querySelector("#tc-ref"); s.value = "roadrunner/cpp"; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
    await browser.until("location.search.includes('ref=roadrunner%2Fcpp')", "the reference in the URL");
    await heroDrawn();
    const found = await browser.evaluate(`({ title: document.querySelector("#t-dist-title").textContent,
      bands: [...document.querySelectorAll('#t-dist [data-element^="tlabel/"]')].map((g) => g.dataset.element),
      axis: document.querySelector("#t-dist svg").textContent.includes("time ÷ time of roadrunner (C++)"),
      reference: document.querySelector("#t-stats").textContent.replace(/\\s+/g, " ").includes("roadrunner (C++) reference") })`);
    assert.equal(found.title, "Simulate time relative to roadrunner (C++)");
    assert.deepEqual(found.bands, ["tlabel/core/rust"]);
    assert.ok(found.axis, "the axis names the reference");
    assert.ok(found.reference, "the table marks the reference");
    // the same URL opened again shows the same view
    const search = await browser.evaluate("location.search");
    await openVariant("sized", search);
    await heroDrawn();
    assert.equal(await browser.evaluate(`document.querySelector("#tc-ref").value`), "roadrunner/cpp");
    assert.deepEqual(browser.errors, []);
  });

  test("a phase is chosen, the one an engine does not separate is named and not drawn", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("sized", "?corpus=native-benchmark");
    await heroDrawn();
    await browser.evaluate(`document.querySelector('.tc [data-phase="compile"]').click()`);
    await browser.until("location.search.includes('phase=compile')", "the phase in the URL");
    await browser.until('document.querySelector("#t-stats-heading")?.textContent.startsWith("Compile")', "compile phase");
    const found = await browser.evaluate(`({ title: document.querySelector("#t-dist-title").textContent,
      note: document.querySelector("#t-hero-na").textContent,
      bands: [...document.querySelectorAll('#t-dist [data-element^="tlabel/"]')].map((g) => g.dataset.element),
      others: [...document.querySelectorAll(".phase-card h3")].map((h) => h.textContent) })`);
    assert.equal(found.title, "Compile time relative to sbmlsim-core (Rust)");
    assert.match(found.note, /Not separable for roadrunner \(C\+\+\): the LLJIT of roadrunner compiles the model inside its first load/);
    assert.deepEqual(found.bands, []);
    assert.deepEqual(found.others, ["Simulate", "Load + simulate", "Compile + load + simulate", "Load"]);
    // a title of another phase shows it above
    await browser.evaluate(`document.querySelector('.phase-card [data-phase="load_simulate"]').click()`);
    await browser.until("location.search.includes('phase=load_simulate')", "the other phase");
    assert.deepEqual(browser.errors, []);
  });

  for (const [width, scheme] of [
    [1440, "light"],
    [390, "dark"],
  ]) {
    test(`a model is read out, selected in every plot and hidden engines leave every plot at ${width} px, ${scheme}`, async () => {
      browser.errors.length = 0;
      await browser.view(width, scheme);
      await openVariant("sized", "?corpus=native-benchmark");
      await heroDrawn();
      // the pointer on a point of the scatter plot reads out its model, engine and path, time and ratio
      const point = `(() => {
        const figure = document.querySelector("#t-scatter");
        const mark = figure.querySelector('[data-legend="roadrunner/cpp"] .charton-mark-point *');
        const r = mark.getBoundingClientRect();
        return { figure, x: r.left + r.width / 2, y: r.top + r.height / 2 };
      })()`;
      const readout = await browser.evaluate(`new Promise((done) => {
        const { figure, x, y } = ${point};
        figure.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: x, clientY: y }));
        setTimeout(() => {
          const tip = figure.querySelector(".timing-tooltip");
          done({ shown: tip && !tip.hidden, text: tip?.textContent ?? "", model: tip?.firstChild?.textContent,
            inside: tip ? tip.getBoundingClientRect().right <= figure.getBoundingClientRect().right + 1 : false });
        }, 200);
      })`);
      assert.ok(readout.shown, "the read-out is shown");
      assert.match(readout.text, /engine and path: roadrunner \(C\+\+\)Simulate: .*s÷ sbmlsim-core \(Rust\): .*×species \+ parameters: \d+result: /);
      assert.ok(readout.inside, "the read-out stays inside the figure");
      // a click selects the model in every plot and opens its times
      await browser.evaluate(`(() => { const { figure, x, y } = ${point}; figure.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); })()`);
      await browser.until(`location.search.includes("sel=${encodeURIComponent(readout.model)}")`, "the selection in the URL");
      await browser.until(`document.querySelector("#t-scatter").dataset.marks > 0 && !document.querySelector("#t-selected").hidden`, "the selected model");
      const selected = await browser.evaluate(`({ text: document.querySelector("#t-selected").textContent,
        rows: document.querySelectorAll("#t-selected tbody tr").length })`);
      assert.match(selected.text, new RegExp(`Selected model ${readout.model}`));
      assert.equal(selected.rows, 2);
      // Escape clears the selection and its rings
      await browser.evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))`);
      await browser.until(`!location.search.includes("sel=") && document.querySelector("#t-selected").hidden && document.querySelector("#t-scatter").dataset.marks === "0"`, "the selection cleared");
      // a chip hides an engine and path in every plot and keeps it in the URL
      await browser.evaluate(`document.querySelector('[data-series="roadrunner/cpp"]').click()`);
      await browser.until("location.search.includes('hide=roadrunner%2Fcpp')", "the hidden engine in the URL");
      await heroDrawn();
      const hidden = await browser.evaluate(`({ pressed: document.querySelector('[data-series="roadrunner/cpp"]').getAttribute("aria-pressed"),
        bands: [...document.querySelectorAll('[data-element="tlabel/roadrunner/cpp"]')].length,
        legend: [...document.querySelectorAll(".scatter-legend li")].some((li) => li.textContent.includes("roadrunner (C++)")) })`);
      assert.deepEqual(hidden, { pressed: "false", bands: 0, legend: false });
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  test("every corpus together is kept in the URL and a single corpus is one choice away", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("sized");
    await heroDrawn();
    const choose = (value) => browser.evaluate(`(() => { const s = document.querySelector("#tc-dataset"); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
    const view = () =>
      browser.evaluate(`({ dataset: document.querySelector("#tc-dataset").value, search: location.search,
        sub: document.querySelector("#t-scatter-title").parentElement.parentElement.querySelector(".fig-sub").textContent,
        heading: document.querySelector("#t-stats-heading").textContent, corpora: document.querySelectorAll("#t-corpora tbody tr").length,
        column: [...document.querySelectorAll("#table thead th")].some((th) => th.textContent.startsWith("Corpus")) })`);
    const all = await view();
    assert.equal(all.dataset, "all");
    assert.match(all.sub, /^\d+ models in 5 corpora, a model of several once per corpus/);
    assert.match(all.heading, /all 5 corpora/);
    assert.equal(all.corpora, 5);
    assert.ok(all.column, "the table of the measurements names the corpus of every row");
    await choose("biomodels");
    await browser.until("location.search.includes('corpus=biomodels')", "a single corpus in the URL");
    await heroDrawn();
    const one = await view();
    assert.equal(one.dataset, "biomodels");
    assert.equal(one.corpora, 0, "a single corpus has no table per corpus");
    assert.ok(!one.column);
    assert.match(one.heading, /BioModels/);
    await choose("all");
    await browser.until("location.search.includes('corpus=all')", "every corpus in the URL");
    await heroDrawn();
    // the link opens every corpus together again, also where the default would not
    await openVariant("sized", "?corpus=all&paths=python");
    await heroDrawn();
    assert.equal((await view()).dataset, "all");
    // the agreement of every corpus together lists every corpus
    await browser.evaluate(`document.querySelector("#tab-agreement").click()`);
    await browser.until(`document.querySelector("#tab-agreement").getAttribute("aria-selected") === "true" && document.querySelector("#f-corpus").value === ""`, "the agreement of every corpus");
    assert.ok(await browser.evaluate("location.search.includes('corpus=all')"));
    assert.deepEqual(browser.errors, []);
  });

  for (const [width, scheme] of [
    [1440, "dark"],
    [390, "light"],
  ]) {
    test(`a model of every corpus together is a task, ringed in every plot and carried to its corpus at ${width} px, ${scheme}`, async () => {
      browser.errors.length = 0;
      await browser.view(width, scheme);
      await openVariant("sized");
      await heroDrawn();
      const point = `(() => {
        const figure = document.querySelector("#t-scatter");
        const mark = figure.querySelector('[data-legend="roadrunner/python"] .charton-mark-point *');
        const r = mark.getBoundingClientRect();
        return { figure, x: r.left + r.width / 2, y: r.top + r.height / 2 };
      })()`;
      const readout = await browser.evaluate(`new Promise((done) => {
        const { figure, x, y } = ${point};
        figure.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: x, clientY: y }));
        setTimeout(() => {
          const tip = figure.querySelector(".timing-tooltip");
          done({ text: tip?.textContent ?? "", model: tip?.firstChild?.textContent });
        }, 200);
      })`);
      // the read-out names the corpus of the model
      const corpus = readout.text.match(/^.+?corpus: (.+?)engine and path:/)?.[1];
      assert.ok(corpus, readout.text);
      await browser.evaluate(`(() => { const { figure, x, y } = ${point}; figure.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); })()`);
      await browser.until(`/[?&]sel=[^&]+%3A/.test(location.search) && !document.querySelector("#t-selected").hidden`, "the task in the URL");
      const sel = decodeURIComponent(await browser.evaluate(`new URLSearchParams(location.search).get("sel")`));
      const [dataset, model] = [sel.slice(0, sel.indexOf(":")), sel.slice(sel.indexOf(":") + 1)];
      assert.equal(model, readout.model);
      const selected = await browser.evaluate(`({ text: document.querySelector("#t-selected").textContent.replace(/\\s+/g, " "),
        marks: Number(document.querySelector("#t-scatter").dataset.marks), label: document.querySelector('#tc-dataset option[value="' + ${JSON.stringify(dataset)} + '"]').textContent })`);
      assert.match(selected.text, new RegExp(`Selected model ${model} in ${selected.label}`));
      assert.equal(selected.label, corpus);
      assert.ok(selected.marks >= 1, "the model is ringed in the scatter plot");
      // its corpus alone keeps it selected, by its model
      await browser.evaluate(`(() => { const s = document.querySelector("#tc-dataset"); s.value = ${JSON.stringify(dataset)}; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      await browser.until(`location.search.includes("corpus=${dataset}") && new URLSearchParams(location.search).get("sel") === ${JSON.stringify(model)}`, "the model in its corpus");
      await heroDrawn();
      await browser.until(`document.querySelector("#t-scatter").dataset.marks > 0 && !document.querySelector("#t-selected").hidden`, "the ring in its corpus");
      // and every corpus together again by its task
      await browser.evaluate(`(() => { const s = document.querySelector("#tc-dataset"); s.value = "all"; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      await browser.until(`new URLSearchParams(location.search).get("sel") === ${JSON.stringify(sel)}`, "the task again");
      await heroDrawn();
      // a bin highlights its models of every corpus in every plot
      await browser.evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))`);
      const bin = await browser.evaluate(`new Promise((done) => {
        const figure = document.querySelector("#t-dist");
        const area = figure.querySelector('[data-element$="/area"]');
        const r = area.getBoundingClientRect();
        for (let k = 1; k < 200; k += 1) {
          const x = r.left + (r.width * k) / 200, y = r.bottom - 3;
          figure.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: x, clientY: y }));
        }
        // the read-out waits for a frame: find a bin, then click it
        const tryAt = (k) => {
          if (k >= 200) return done(null);
          const x = r.left + (r.width * k) / 200, y = r.bottom - 3;
          figure.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: x, clientY: y }));
          requestAnimationFrame(() => requestAnimationFrame(() => {
            const tip = figure.querySelector(".timing-tooltip");
            if (tip && !tip.hidden && tip.textContent.includes("models: ")) {
              figure.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y }));
              done({ text: tip.textContent, models: Number(tip.textContent.match(/models: (\\d+)/)[1]) });
            } else tryAt(k + 1);
          }));
        };
        tryAt(1);
      })`);
      assert.ok(bin, "a bin of a histogram");
      assert.match(bin.text, /corpora: /);
      await browser.until(`/^\\d+ models? highlighted/.test(document.querySelector("#t-selected").textContent.trim())`, "the models of the bin");
      const brushed = await browser.evaluate(`({ count: Number(document.querySelector("#t-selected strong").textContent.replace(/\\D/g, "")),
        dist: Number(document.querySelector("#t-dist").dataset.marks), scatter: Number(document.querySelector("#t-scatter").dataset.marks) })`);
      assert.equal(brushed.count, bin.models);
      assert.ok(brushed.dist >= bin.models && brushed.scatter >= 1, JSON.stringify(brushed));
      await browser.evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))`);
      await browser.until(`document.querySelector("#t-dist").dataset.marks === "0"`, "the highlight cleared");
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  test("the scatter plot names the slope of every trend and switches its scale", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("sized", "?corpus=native-benchmark");
    await heroDrawn();
    const legend = await browser.evaluate(`[...document.querySelectorAll("#t-scatter + .scatter-legend li")].map((li) => li.textContent)`);
    assert.equal(legend.length, 2);
    assert.ok(legend.every((text) => /slope -?\d+\.\d\d|no trend/.test(text)), legend.join("; "));
    await browser.evaluate(`document.querySelector('[data-timing="overhead"]').click()`);
    await browser.until("location.search.includes('timing=overhead')", "the scale in the URL");
    await heroDrawn();
    const overhead = await browser.evaluate(`({ legend: [...document.querySelectorAll("#t-scatter + .scatter-legend li")].map((li) => li.textContent),
      axis: document.querySelector("#t-scatter svg").textContent.includes("Python ÷ native") })`);
    assert.ok(overhead.legend.every((text) => text.includes("(Python)")), overhead.legend.join("; "));
    assert.ok(overhead.axis);
    assert.deepEqual(browser.errors, []);
  });

  test("a run which records no size of its models draws the distributions and says why there is no scatter plot", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("historical");
    await heroDrawn();
    assert.equal(await browser.evaluate("'drawn' in document.querySelector('#t-dist').dataset"), true);
    assert.match(await browser.evaluate(`document.querySelector("#t-scatter").textContent`), /No measurement of the choice has a time of this phase and a size of its model/);
    assert.deepEqual(browser.errors, []);
  });

  test("a link of the agreement made before the timings opens the agreement", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await browser.open(`${base}?status=fail`);
    await browser.until("document.querySelectorAll('#table tbody tr').length > 0", "the table");
    assert.equal(await browser.evaluate(`document.querySelector("#tab-agreement").getAttribute("aria-selected")`), "true");
    assert.equal(await browser.evaluate(`document.querySelector("#filters").hidden`), false);
    assert.deepEqual(browser.errors, []);
  });

  /** Opens the dashboard of a variant and waits until it settled, with or without results. */
  async function openVariant(variant, search = "") {
    await browser.page("Page.navigate", { url: `${base.replace("/dashboard/", `/${variant}/dashboard/`)}${search}` });
    await browser.until(
      `location.pathname.startsWith("/${variant}/") && document.readyState === "complete" && "loaded" in document.body.dataset`,
      `the dashboard of ${variant}`,
    );
  }

  const panelText = () => browser.evaluate(`document.querySelector("#panel").textContent.trim()`);

  /** The run controls without a run: no run to choose and no empty versions to open. */
  async function assertNoRun() {
    const run = await browser.evaluate(`({ text: document.querySelector("#run").textContent, disabled: document.querySelector("#run").disabled,
      versions: document.querySelector("#versions").hidden })`);
    assert.deepEqual(run, { text: "No run", disabled: true, versions: true });
  }

  test("without published results every view keeps saying so", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("empty");
    assert.equal(await panelText(), "No results yet.");
    await assertNoRun();
    // the tabs, the theme of the system and the history of the browser render nothing to read
    for (const tab of ["agreement", "history", "timings"]) {
      await browser.evaluate(`document.querySelector("#tab-${tab}").click()`);
      await browser.until(`location.search ${tab === "timings" ? "=== ''" : `.includes("tab=${tab}")`}`, `the tab ${tab}`);
      assert.equal(await panelText(), "No results yet.");
      assert.equal(await browser.evaluate(`document.querySelector("#tab-${tab}").getAttribute("aria-selected")`), "true");
    }
    // the link which skips to the results is an entry of the history, whose back is a popstate
    await browser.evaluate(`document.querySelector('a[href="#main"]').click()`);
    await browser.until(`location.hash === "#main"`, "the skip link");
    await browser.view(1440, "dark");
    await browser.evaluate("history.back()");
    await browser.until(`location.hash === "" && location.pathname.startsWith("/empty/")`, "the back of the skip link");
    await new Promise((done) => setTimeout(done, 100));
    assert.equal(await panelText(), "No results yet.");
    assert.deepEqual(browser.errors, []);
  });

  test("a run of the index which is not published is named", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("unpublished");
    await browser.until(`document.querySelector("#panel").textContent.includes("could not be read")`, "the message");
    const text = await panelText();
    assert.match(text, new RegExp(`the run ${LATEST} is in the index, but its /unpublished/results/runs/${LATEST}/run.json is not published`));
    assert.doesNotMatch(text, /null|undefined|property/);
    await browser.evaluate(`document.querySelector("#tab-agreement").click()`);
    await browser.until(`location.search.includes("tab=agreement")`, "the tab");
    assert.equal(await panelText(), text, "a tab keeps the message");
    assert.ok(browser.errors.length === 1 && browser.errors[0].includes("is not published"), browser.errors.join("\n"));
  });

  test("a run of another shape names the fields the dashboard misses", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await openVariant("unreadable");
    await browser.until(`document.querySelector("#panel").textContent.includes("could not be read")`, "the message");
    const text = await panelText();
    assert.match(text, /is not of the shape the dashboard reads: datasets is missing; notes\.timings is missing; notes\.run is missing$/);
    await assertNoRun();
    await browser.evaluate(`document.querySelector("#tab-history").click()`);
    await browser.until(`location.search.includes("tab=history")`, "the tab");
    assert.equal(await panelText(), text, "a tab keeps the message");
    assert.equal(browser.errors.length, 1, browser.errors.join("\n"));
  });

  for (const width of [1440, 390]) {
    test(`a run of the benchmark offers the releases and the development heads at ${width} px`, async () => {
      browser.errors.length = 0;
      await browser.view(width, "light");
      // the default view is the latest run of the corpora, without the choice
      await openVariant("channels");
      await browser.until("document.querySelector('#tc-ref') !== null", "the comparison of the run times");
      assert.equal(await browser.evaluate("document.querySelector('#channels').hidden"), true);
      assert.equal(await browser.evaluate(`document.querySelector("#run-heading").textContent`), "Runs of the corpora");
      // the link of the benchmark opens the releases, the headline
      await openVariant("channels", "?run=benchmark&tab=timings");
      await browser.until(`document.querySelector("#run").value === "${RELEASE_RUN}"`, "the run of the releases");
      const shown = () =>
        browser.evaluate(`(() => ({
          hidden: document.querySelector("#channels").hidden,
          buttons: [...document.querySelectorAll("#channels [data-channel-run]")].map((b) => [b.textContent, b.dataset.channelRun, b.getAttribute("aria-pressed")]),
          meta: document.querySelector("#run-meta").textContent,
          label: document.querySelector("#run").selectedOptions[0].textContent,
          scroll: document.documentElement.scrollWidth,
        }))()`);
      let view = await shown();
      assert.equal(view.hidden, false);
      assert.deepEqual(view.buttons, [
        ["Releases", RELEASE_RUN, "true"],
        ["Development heads", DEVELOP_RUN, "false"],
      ]);
      assert.match(view.meta, /On the releases of the engines/);
      assert.equal(await browser.evaluate(`document.querySelector("#run-heading").textContent`), "Speed benchmarks of the benchmark machine");
      assert.ok(view.scroll <= width, `the page scrolls sideways: ${view.scroll} > ${width}`);
      // the choice opens the latest run on the development heads, in the URL
      await browser.evaluate(`document.querySelector('[data-channel-run="${DEVELOP_RUN}"]').click()`);
      await browser.until(`location.search.includes("run=${DEVELOP_RUN}")`, "the run of the development heads");
      view = await shown();
      assert.deepEqual(
        view.buttons.map((b) => b[2]),
        ["false", "true"],
      );
      assert.match(view.meta, /On the heads of the development branches of the engines/);
      assert.match(view.label, /benchmark, development heads$/);
      // the tab stays the timings, the view without a tab in the URL
      assert.doesNotMatch(await browser.evaluate("location.search"), /tab=/);
      assert.equal(await browser.evaluate(`document.querySelector("#tab-timings").getAttribute("aria-selected")`), "true");
      // the link of the development heads opens it as well
      await openVariant("channels", "?run=benchmark-develop");
      await browser.until(`document.querySelector("#run").value === "${DEVELOP_RUN}"`, "the run of the link");
      assert.equal(await browser.evaluate(`document.querySelector("#notes").textContent.includes("not published")`), false);
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  test("a link to a run which is not published shows the latest run with a note", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await browser.open(`${base}?run=2020-01-01-gone`);
    await browser.until("'drawn' in (document.querySelector('#t-dist')?.dataset ?? {})", "the comparison");
    const note = await browser.evaluate(`document.querySelector("#t-notes").textContent`);
    assert.match(note, /The run 2020-01-01-gone of the link is not published; the latest run is shown\./);
    assert.equal(await browser.evaluate("document.querySelector('#run').value"), LATEST);
    assert.doesNotMatch(await browser.evaluate("location.search"), /run=/);
    assert.deepEqual(browser.errors, []);
  });
});
