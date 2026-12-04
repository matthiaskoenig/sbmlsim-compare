// The dashboard in headless Chrome on the committed fixture of published results, at the width
// of a desktop (1440 px) and of a phone (390 px), light and dark: no horizontal scroll of the
// page, labels of at least 11 px on a phone, controls which do not move while the data loads,
// the filters in the URL, the detail of a model with its figure, whose legend toggles a line.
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
  // nothing published yet, the state before the first scheduled run
  empty: () => null,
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
    rmSync(this.profile, { recursive: true, force: true });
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
      test(`the results at ${width} px, ${scheme}`, async () => {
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
        await browser.open(base);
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
    await browser.open(base);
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
    assert.ok(rows.length > 0 && rows.every((text) => text.includes("BIOMD") && text.includes("copasi")));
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
    await browser.open(base);
    await browser.until("document.querySelectorAll('#overview tbody tr').length > 1", "the overview");
    const headings = await browser.evaluate(`[...document.querySelectorAll("#overview tr.kind-row")].map((r) => r.textContent)`);
    assert.deepEqual(headings, ["Corpus runs", "Native benchmark"]);
  });

  test("many other results of a row of the overview wrap within its table at 1440 px", async () => {
    // the copasi row of a full run has ten kinds of results, which ran out of the table
    await browser.view(1440, "light");
    await browser.open(base);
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
  for (const [width, scheme] of [
    [1440, "light"],
    [390, "dark"],
  ]) {
    test(`the timing plots at ${width} px, ${scheme}, draw every engine and path over the size of the models`, async () => {
      browser.errors.length = 0;
      await browser.view(width, scheme);
      await openVariant("sized", "?tab=timings&corpus=sbml-testsuite");
      await browser.until("document.querySelectorAll('.timing-figure[data-drawn]').length === 2", "the timing plots");
      const found = await browser.evaluate(`(() => {
        const figures = [...document.querySelectorAll(".timing-figure")];
        return { scroll: document.documentElement.scrollWidth, inner: innerWidth,
          titles: figures.map((f) => f.querySelector(".charton-title, .sbmlsim-title, text")?.textContent),
          legend: [...figures[0].querySelectorAll(".sbmlsim-legend-entry")].map((e) => e.dataset.legend),
          buttons: figures.every((f) => [...f.querySelectorAll(".sbmlsim-legend-entry")].every((e) => e.getAttribute("role") === "button")),
          fits: figures.every((f) => f.querySelector("svg").getBoundingClientRect().width <= f.clientWidth),
          heights: figures.map((f) => Math.round(f.querySelector("svg").getBoundingClientRect().height)),
          notes: document.querySelectorAll(".timing-notes li").length };
      })()`);
      assert.ok(found.scroll <= width && found.inner === width, `the page scrolls sideways: ${found.scroll} > ${width}`);
      assert.deepEqual(found.legend, ["core/python", "roadrunner/python", "copasi/python", "amici/python"]);
      assert.ok(found.buttons, "every legend entry is a button of the keyboard");
      assert.ok(found.fits, "a figure fits its box");
      // the smoke sets of the fixture are a few models, whose plots are lower
      assert.ok(found.heights.every((h) => h >= 300), `the plots are tall: ${found.heights}`);
      assert.equal(found.notes, 2);
      assert.equal(await browser.evaluate("document.querySelectorAll('.timing-intro').length"), 1);
      // the pointer on a point of the engine core reads out its model, simulator, time and result
      const readout = await browser.evaluate(`new Promise((done) => {
        const figure = document.querySelector(".timing-figure");
        const mark = figure.querySelector('[data-legend="core/python"] use');
        const r = mark.getBoundingClientRect();
        mark.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
        setTimeout(() => {
          const tip = figure.querySelector(".timing-tooltip");
          done({ shown: tip && !tip.hidden, text: tip?.textContent ?? "", inside: tip ? tip.getBoundingClientRect().right <= figure.getBoundingClientRect().right + 1 : false });
        }, 200);
      })`);
      assert.ok(readout.shown, "the read-out is shown");
      assert.match(readout.text, /simulator: core.*simulate: .*s.*species \+ parameters: \d+.*result: /);
      assert.ok(readout.inside, "the read-out stays inside the figure");
      // a legend entry hides its engine in both plots of the corpus
      await browser.evaluate(`document.querySelector('.timing-figure .sbmlsim-legend-entry[data-legend="copasi/python"]').dispatchEvent(new MouseEvent("click", { bubbles: true }))`);
      await browser.until(
        `[...document.querySelectorAll(".timing-figure")].every((f) => f.querySelector('.sbmlsim-legend-entry[data-legend="copasi/python"]').getAttribute("aria-pressed") === "false")`,
        "the engine hidden in both plots",
      );
      // a click on a point opens its model
      const model = await browser.evaluate(`(() => {
        const figure = document.querySelector(".timing-figure");
        const mark = figure.querySelector('[data-legend="core/python"] use');
        const r = mark.getBoundingClientRect();
        mark.dispatchEvent(new MouseEvent("click", { bubbles: true, button: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
        return figure.querySelector(".timing-tooltip").firstChild.textContent;
      })()`);
      await browser.until(`location.search.includes("model=sbml-testsuite")`, "the model of the point");
      assert.match(await browser.evaluate("location.search"), new RegExp(`model=sbml-testsuite%3A${model}`));
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  for (const [width, scheme] of [
    [1440, "dark"],
    [390, "light"],
  ]) {
    test(`the timing plots at ${width} px, ${scheme}, switch to the times relative to sbmlsim-core`, async () => {
      browser.errors.length = 0;
      await browser.view(width, scheme);
      await openVariant("sized", "?tab=timings&corpus=sbml-testsuite");
      await browser.until("document.querySelectorAll('.timing-figure[data-drawn]').length === 2", "the timing plots");
      assert.equal(await browser.evaluate(`document.querySelector('[data-timing="seconds"]').getAttribute("aria-pressed")`), "true");
      await browser.evaluate(`document.querySelector('[data-timing="relative"]').click()`);
      await browser.until(`location.search.includes("timing=relative")`, "the scale in the URL");
      await browser.until("document.querySelectorAll('.timing-figure[data-drawn]').length === 2", "the relative plots");
      const found = await browser.evaluate(`(() => {
        const figures = [...document.querySelectorAll(".timing-figure")];
        return { scroll: document.documentElement.scrollWidth, inner: innerWidth,
          pressed: document.querySelector('[data-timing="relative"]').getAttribute("aria-pressed"),
          reference: figures.every((f) => f.querySelector("svg").textContent.includes("sbmlsim-core (Python) = 1")),
          label: figures.every((f) => f.querySelector("svg").textContent.includes("time relative to sbmlsim-core")),
          notes: document.querySelector(".timing-notes").textContent,
          columns: [...document.querySelectorAll("#table thead th")].map((th) => th.textContent) };
      })()`);
      assert.ok(found.scroll <= width && found.inner === width, `the page scrolls sideways: ${found.scroll} > ${width}`);
      assert.equal(found.pressed, "true");
      assert.ok(found.reference, "every plot has its line at 1");
      assert.ok(found.label, "every plot names its axis");
      assert.match(found.notes, /Geometric mean relative to sbmlsim-core \(Python\): core 1×/);
      // the table keeps the seconds and adds the ratio after them
      assert.ok(found.columns.includes("simulate") && found.columns.includes("simulate ÷ core"), found.columns.join(", "));
      // the read-out of a point of the engine core is its ratio and both times
      const readout = await browser.evaluate(`new Promise((done) => {
        const figure = document.querySelector(".timing-figure");
        const mark = figure.querySelector('[data-legend="core/python"] use');
        const r = mark.getBoundingClientRect();
        mark.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
        setTimeout(() => done(figure.querySelector(".timing-tooltip")?.textContent ?? ""), 200);
      })`);
      assert.match(readout, /relative to sbmlsim-core \(Python\): 1×.*simulate: .*s.*sbmlsim-core \(Python\): .*s/);
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      await browser.evaluate(`document.querySelector('[data-timing="seconds"]').click()`);
      await browser.until(`!location.search.includes("timing=")`, "the seconds, the default");
      assert.deepEqual(browser.errors, []);
    });
  }

  for (const [width, scheme] of [
    [1440, "light"],
    [390, "dark"],
  ]) {
    test(`the timing plots at ${width} px, ${scheme}, show the overhead of the Python bindings`, async () => {
      browser.errors.length = 0;
      await browser.view(width, scheme);
      await openVariant("sized", "?tab=timings&corpus=native-benchmark");
      await browser.until("document.querySelectorAll('.timing-figure[data-drawn]').length >= 1", "the timing plots");
      await browser.evaluate(`document.querySelector('[data-timing="overhead"]').click()`);
      await browser.until(`location.search.includes("timing=overhead")`, "the scale in the URL");
      await browser.until("document.querySelectorAll('.timing-figure[data-drawn]').length >= 1", "the overhead plots");
      const found = await browser.evaluate(`(() => {
        const figures = [...document.querySelectorAll(".timing-figure")];
        return { scroll: document.documentElement.scrollWidth, inner: innerWidth,
          rule: figures.every((f) => f.querySelector("svg").textContent.includes("no overhead = 1")),
          // every scale of the control is shown whole, also on a phone
          cut: [...document.querySelectorAll(".segment")].filter((b) => b.scrollWidth > b.clientWidth + 1 || b.getBoundingClientRect().right > document.querySelector(".segmented").getBoundingClientRect().right + 1).map((b) => b.textContent),
          notes: document.querySelector(".timing-notes").textContent,
          columns: [...document.querySelectorAll("#table thead th")].map((th) => th.textContent) };
      })()`);
      assert.ok(found.scroll <= width && found.inner === width, `the page scrolls sideways: ${found.scroll} > ${width}`);
      assert.ok(found.rule, "every plot has its line at 1");
      assert.deepEqual(found.cut, [], "a scale of the control is cut off");
      assert.match(found.notes, /Geometric mean of Python ÷ native over the models, and the median of Python − native: core \d/);
      assert.ok(found.columns.includes("simulate Python ÷ native"), found.columns.join(", "));
      if (width < 600) assert.deepEqual(await browser.evaluate(SMALL_TEXT(11)), []);
      assert.deepEqual(browser.errors, []);
    });
  }

  test("a run which records no size of its models says so in place of the timing plots", async () => {
    browser.errors.length = 0;
    await browser.view(1440, "light");
    await browser.open(`${base}?tab=timings&corpus=biomodels`);
    await browser.until("document.querySelectorAll('#table tbody tr').length > 1", "the table");
    const text = await browser.evaluate(`document.querySelector(".timing-plots").textContent`);
    assert.match(text, /This run records no size of its models/);
    // nothing describes plots which are not drawn
    assert.equal(await browser.evaluate("document.querySelectorAll('.timing-intro').length"), 0);
    assert.equal(await browser.evaluate("document.querySelectorAll('.timing-figure').length"), 0);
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
    for (const tab of ["timings", "history", "agreement"]) {
      await browser.evaluate(`document.querySelector("#tab-${tab}").click()`);
      await browser.until(`location.search ${tab === "agreement" ? "=== ''" : `.includes("tab=${tab}")`}`, `the tab ${tab}`);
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
    await browser.evaluate(`document.querySelector("#tab-timings").click()`);
    await browser.until(`location.search.includes("tab=timings")`, "the tab");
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
      await browser.until("document.querySelectorAll('#table tbody tr').length > 1", "the table");
      assert.equal(await browser.evaluate("document.querySelector('#channels').hidden"), true);
      assert.equal(await browser.evaluate(`document.querySelector("#run-heading").textContent`), "Scheduled runs of the corpora");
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
      assert.match(await browser.evaluate("location.search"), /tab=timings/);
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
    await browser.until("document.querySelectorAll('#table tbody tr').length > 1", "the table");
    const note = await browser.evaluate(`document.querySelector("#notes").textContent`);
    assert.match(note, /The run 2020-01-01-gone of the link is not published; the latest run is shown\./);
    assert.equal(await browser.evaluate("document.querySelector('#run').value"), LATEST);
    assert.doesNotMatch(await browser.evaluate("location.search"), /run=/);
    assert.deepEqual(browser.errors, []);
  });
});
