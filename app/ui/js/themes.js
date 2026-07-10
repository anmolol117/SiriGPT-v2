// Theme engine: presets + "from a photo" (dominant-palette extraction → glass overlay, contrast-checked text).
const Themes = (() => {
  const root = document.documentElement;
  const VARS = ["--bg", "--panel", "--surface", "--ink", "--ink-2", "--line", "--bubble", "--active", "--siri"];

  const PRESETS = {
    system: null, // follow macOS light/dark (clear overrides)
    midnight: { "--bg": "#0c1016", "--panel": "#131a24", "--surface": "#1a2330", "--ink": "#e9eff7",
      "--ink-2": "#8593a5", "--line": "rgba(255,255,255,.09)", "--bubble": "#243141", "--active": "rgba(90,130,255,.22)",
      "--siri": "linear-gradient(120deg,#3b82f6,#8b5cf6,#ec4899)" },
    sand: { "--bg": "#f3ede2", "--panel": "#eae1d1", "--surface": "#fffaf1", "--ink": "#3a3226",
      "--ink-2": "#9a8c76", "--line": "rgba(0,0,0,.10)", "--bubble": "#e7dcc7", "--active": "rgba(200,140,60,.20)",
      "--siri": "linear-gradient(120deg,#d98a3d,#e0a04a,#c25e3a)" },
    forest: { "--bg": "#0f1613", "--panel": "#152019", "--surface": "#1b271f", "--ink": "#e6f0e8",
      "--ink-2": "#8aa596", "--line": "rgba(255,255,255,.09)", "--bubble": "#243329", "--active": "rgba(80,200,140,.20)",
      "--siri": "linear-gradient(120deg,#34d399,#22d3ee,#a3e635)" },
  };

  function clearVars() {
    document.body.classList.remove("glass");
    root.style.removeProperty("--bg-image");
    VARS.forEach((v) => root.style.removeProperty(v));
  }

  function apply(id) {
    clearVars();
    const p = PRESETS[id];
    if (p) for (const [k, v] of Object.entries(p)) root.style.setProperty(k, v);
    localStorage.setItem("theme", JSON.stringify({ preset: id }));
  }

  // --- image → palette ---
  function palette(img) {
    const n = 40, c = Object.assign(document.createElement("canvas"), { width: n, height: n });
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0, n, n);
    const d = ctx.getImageData(0, 0, n, n).data, buckets = {};
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] < 128) continue;
      const key = (d[i] >> 4) + "," + (d[i + 1] >> 4) + "," + (d[i + 2] >> 4);
      const b = (buckets[key] ||= { r: 0, g: 0, b: 0, n: 0 });
      b.r += d[i]; b.g += d[i + 1]; b.b += d[i + 2]; b.n++;
    }
    return Object.values(buckets).sort((a, z) => z.n - a.n)
      .map((b) => [b.r / b.n | 0, b.g / b.n | 0, b.b / b.n | 0]);
  }

  const lum = ([r, g, b]) => (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  const sat = ([r, g, b]) => (Math.max(r, g, b) - Math.min(r, g, b)) / 255;
  const mix = (c, t, w) => c.map((v, i) => Math.round(v + (t[i] - v) * w));
  const css = ([r, g, b], a = 1) => a === 1 ? `rgb(${r},${g},${b})` : `rgba(${r},${g},${b},${a})`;

  function applyImage(dataURL) {
    const img = new Image();
    img.onload = () => {
      const cols = palette(img);
      const base = cols[0] || [30, 30, 40];
      const accent = cols.slice(0, 8).sort((a, z) => sat(z) - sat(a))[0] || base;
      const dark = lum(base) < 0.5;
      const white = [255, 255, 255], black = [20, 20, 24];
      const ink = dark ? white : black;              // contrast: light text on dark art, dark on light
      clearVars();
      root.style.setProperty("--bg-image", `url("${dataURL}")`);
      root.style.setProperty("--ink", css(ink));
      root.style.setProperty("--ink-2", css(mix(ink, base, 0.45)));
      root.style.setProperty("--siri", `linear-gradient(120deg, ${css(accent)}, ${css(mix(accent, dark ? white : black, 0.35))})`);
      root.style.setProperty("--active", css(accent, 0.22));
      document.body.classList.add("glass");        // translucent panels + blurred photo backdrop
      localStorage.setItem("theme", JSON.stringify({ image: dataURL }));
    };
    img.src = dataURL;
  }

  function init() {
    try {
      const t = JSON.parse(localStorage.getItem("theme") || "null");
      if (t?.image) applyImage(t.image);
      else if (t?.preset) apply(t.preset);
    } catch { /* ignore corrupt state */ }
  }

  return { PRESETS, apply, applyImage, reset: () => apply("system"), init };
})();
