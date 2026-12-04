// The palette of the engines: every colour of a theme has a contrast of at least 3:1 against the
// backgrounds of its theme (the surface of a figure, a table and a card, and the page), the
// contrast WCAG 1.4.11 asks of a graphic, and the five engines stay apart for a reader with
// deuteranopia, protanopia or tritanopia.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { ENGINE_COLORS, engineColor } from "../../docs/dashboard/data.js";

const CSS = readFileSync(new URL("../../docs/dashboard/dashboard.css", import.meta.url), "utf8");

/** The value of a custom property in the first block of the stylesheet a selector opens. */
function token(selector, name) {
  const start = CSS.indexOf(selector);
  assert.ok(start >= 0, `the stylesheet has ${selector}`);
  const block = CSS.slice(start, CSS.indexOf("}", start));
  const found = block.match(new RegExp(`${name}:\\s*(#[0-9a-fA-F]{6})`));
  assert.ok(found, `${selector} sets ${name}`);
  return found[1].toLowerCase();
}

/** The backgrounds of a theme, read from the tokens of the stylesheet. */
const BACKGROUNDS = {
  light: [token(":root {", "--surface"), token(":root {", "--page")],
  dark: [token(':root[data-theme="dark"]', "--surface"), token(':root[data-theme="dark"]', "--page")],
};

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const linear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);

/** The relative luminance of WCAG 2. */
function luminance(hex) {
  const [r, g, b] = rgb(hex).map(linear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The contrast ratio of WCAG 2 of two colours. */
function contrast(a, b) {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

/** The simulations of a colour vision deficiency of severity 1, on linear RGB (Machado et al. 2009). */
const VISION = {
  normal: [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1],
  ],
  protanopia: [
    [0.152286, 1.052583, -0.204868],
    [0.114503, 0.786281, 0.099216],
    [-0.003882, -0.048116, 1.051998],
  ],
  deuteranopia: [
    [0.367322, 0.860646, -0.227968],
    [0.280085, 0.672501, 0.047413],
    [-0.01182, 0.04294, 0.968881],
  ],
  tritanopia: [
    [1.255528, -0.076749, -0.178779],
    [-0.078411, 0.930809, 0.147602],
    [0.004733, 0.691367, 0.3039],
  ],
};

/** The CIELAB of a colour as a reader with a vision sees it (D65). */
function lab(hex, vision) {
  const c = rgb(hex).map(linear);
  const seen = VISION[vision].map((row) => Math.min(1, Math.max(0, row[0] * c[0] + row[1] * c[1] + row[2] * c[2])));
  const xyz = [
    [0.4124, 0.3576, 0.1805],
    [0.2126, 0.7152, 0.0722],
    [0.0193, 0.1192, 0.9505],
  ].map((row) => row[0] * seen[0] + row[1] * seen[1] + row[2] * seen[2]);
  const f = xyz
    .map((v, i) => v / [0.95047, 1, 1.08883][i])
    .map((t) => (t > (6 / 29) ** 3 ? Math.cbrt(t) : t / (3 * (6 / 29) ** 2) + 4 / 29));
  return [116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])];
}

/** The colour difference CIEDE2000 of two CIELAB colours. */
function deltaE2000([L1, a1, b1], [L2, a2, b2]) {
  const rad = (d) => (d * Math.PI) / 180;
  const deg = (r) => (r * 180) / Math.PI;
  const C1 = Math.hypot(a1, b1);
  const C2 = Math.hypot(a2, b2);
  const Cm = (C1 + C2) / 2;
  const G = 0.5 * (1 - Math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)));
  const a1p = (1 + G) * a1;
  const a2p = (1 + G) * a2;
  const C1p = Math.hypot(a1p, b1);
  const C2p = Math.hypot(a2p, b2);
  const h1p = (deg(Math.atan2(b1, a1p)) + 360) % 360;
  const h2p = (deg(Math.atan2(b2, a2p)) + 360) % 360;
  let dh = h2p - h1p;
  if (C1p * C2p === 0) dh = 0;
  else if (dh > 180) dh -= 360;
  else if (dh < -180) dh += 360;
  const dL = L2 - L1;
  const dC = C2p - C1p;
  const dH = 2 * Math.sqrt(C1p * C2p) * Math.sin(rad(dh / 2));
  const Lm = (L1 + L2) / 2;
  const Cmp = (C1p + C2p) / 2;
  let hm = h1p + h2p;
  if (C1p * C2p !== 0) {
    if (Math.abs(h1p - h2p) <= 180) hm = (h1p + h2p) / 2;
    else hm = h1p + h2p < 360 ? (h1p + h2p + 360) / 2 : (h1p + h2p - 360) / 2;
  }
  const T =
    1 - 0.17 * Math.cos(rad(hm - 30)) + 0.24 * Math.cos(rad(2 * hm)) + 0.32 * Math.cos(rad(3 * hm + 6)) - 0.2 * Math.cos(rad(4 * hm - 63));
  const dTheta = 30 * Math.exp(-(((hm - 275) / 25) ** 2));
  const RC = 2 * Math.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7));
  const SL = 1 + (0.015 * (Lm - 50) ** 2) / Math.sqrt(20 + (Lm - 50) ** 2);
  const SC = 1 + 0.045 * Cmp;
  const SH = 1 + 0.015 * Cmp * T;
  const RT = -Math.sin(rad(2 * dTheta)) * RC;
  return Math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH));
}

/** The smallest difference between two engines of a theme for each vision. */
function separations(theme) {
  const colors = Object.values(ENGINE_COLORS).map((c) => c[theme]);
  return Object.fromEntries(
    Object.keys(VISION).map((vision) => {
      let smallest = Infinity;
      for (let i = 0; i < colors.length; i++) {
        for (let j = i + 1; j < colors.length; j++) {
          smallest = Math.min(smallest, deltaE2000(lab(colors[i], vision), lab(colors[j], vision)));
        }
      }
      return [vision, smallest];
    }),
  );
}

test("the formulas give the published values", () => {
  assert.equal(contrast("#000000", "#ffffff"), 21);
  assert.equal(contrast("#777777", "#ffffff").toFixed(2), "4.48");
  // the pairs of Sharma, Wu and Dalal (2005), table 1
  assert.equal(deltaE2000([50, 2.6772, -79.7751], [50, 0, -82.7485]).toFixed(4), "2.0425");
  assert.equal(deltaE2000([50, 2.5, 0], [50, 0, -2.5]).toFixed(4), "4.3065");
  assert.equal(deltaE2000([60.2574, -34.0099, 36.2677], [60.4626, -34.1751, 39.4387]).toFixed(4), "1.2644");
});

test("the backgrounds are the tokens of the stylesheet, the dark ones of both dark blocks", () => {
  assert.deepEqual(BACKGROUNDS.light, ["#ffffff", "#f6f7f9"]);
  // the dark theme of the system and the dark theme chosen share their tokens
  const system = ':root:where(:not([data-theme="light"]))';
  assert.deepEqual([token(system, "--surface"), token(system, "--page")], BACKGROUNDS.dark);
});

for (const theme of ["light", "dark"]) {
  test(`every engine has a contrast of at least 3:1 against the ${theme} backgrounds`, () => {
    const low = [];
    for (const engine of [...Object.keys(ENGINE_COLORS), "unknown"]) {
      for (const background of BACKGROUNDS[theme]) {
        const ratio = contrast(engineColor(engine, theme), background);
        if (ratio < 3) low.push(`${engine} ${engineColor(engine, theme)} on ${background}: ${ratio.toFixed(2)}`);
      }
    }
    assert.deepEqual(low, []);
  });

  test(`the engines of the ${theme} theme stay apart for every vision`, () => {
    // CIEDE2000 of 10 is a difference seen at a glance; the palette keeps 12 in light and 15 in dark
    const least = { light: 12, dark: 15 }[theme];
    const found = separations(theme);
    for (const [vision, smallest] of Object.entries(found)) {
      assert.ok(smallest >= least, `${theme}, ${vision}: two engines are ${smallest.toFixed(1)} apart, below ${least}`);
    }
  });
}

test("each engine keeps its hue family in both themes", () => {
  const hue = (hex) => {
    const [, a, b] = lab(hex, "normal");
    return ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360;
  };
  // CIELAB hue angles: blue, orange, green, amber, purple
  const families = {
    core: [270, 310],
    roadrunner: [35, 70],
    copasi: [150, 200],
    amici: [65, 90],
    opencor: [305, 335],
  };
  for (const [engine, [low, high]] of Object.entries(families)) {
    for (const theme of ["light", "dark"]) {
      const h = hue(ENGINE_COLORS[engine][theme]);
      assert.ok(h >= low && h <= high, `${engine} ${theme}: hue ${h.toFixed(0)} outside ${low} to ${high}`);
    }
  }
});
