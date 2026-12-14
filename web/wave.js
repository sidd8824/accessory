// A particle shell with a folded latitude grid. The live microphone changes
// its surface displacement. Animate the cached resting shell in CSS.
const drawWave = (() => {
  let lastFrame = 0;
  return (level = 0, phase = 0) => {
    const canvas = document.getElementById("wave");
    if (!canvas?.clientWidth) return;
    const live = !!phase;
    if (live && performance.now() - lastFrame < 80) return;
    lastFrame = performance.now();
    const ctx = canvas.getContext("2d");
    const res = Math.min(1350, Math.round(canvas.clientWidth * Math.min(devicePixelRatio * 1.35, 2.5)));
    if (canvas.width !== res) canvas.width = canvas.height = res;
    const ratio = res / 560;
    ctx.setTransform(ratio, 0, 0, ratio, res / 2, res / 2);
    ctx.clearRect(-280, -280, 560, 560);
    ctx.globalCompositeOperation = "lighter";
    let seed = 193;
    const rnd = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    const { sin, cos, PI, pow } = Math;
    function glow(x, y, r, color) {
      const fill = ctx.createRadialGradient(x, y, 0, x, y, r);
      fill.addColorStop(0, color);
      fill.addColorStop(1, "rgba(0,25,23,0)");
      ctx.fillStyle = fill;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    glow(0, 0, 232, "rgba(0,110,98,.20)");
    glow(-72, -64, 134, "rgba(0,173,118,.14)");
    glow(57, 74, 138, "rgba(0,84,151,.23)");
    const t = phase * 0.28,
      energy = level * 18;
    function point(a, b) {
      const d = sin(2 * a + b * 2.2 + t) * 0.32 + cos(3 * a - b * 3.6 - t) * 0.46 + sin(a + 4 * b + t) * 0.22;
      const r = 145 + (22 + energy) * d * cos(b) + 6 * sin(4 * a + 5 * b + t) * cos(b);
      const x = cos(a) * cos(b) * r,
        z = sin(a) * cos(b) * r;
      const y = sin(b) * r + (25 + energy) * sin((2.6 * x) / 110 + b * 3 + t + z * 0.015) * cos(b) ** 2;
      return [x * 0.916 + y * 0.4, y * 0.916 - x * 0.4, z, d];
    }
    const grad = ctx.createLinearGradient(-65, -140, 64, 140);
    grad.addColorStop(0, "#49ffa6");
    grad.addColorStop(0.37, "#69ffcb");
    grad.addColorStop(0.67, "#16e6e2");
    grad.addColorStop(1, "#278bff");
    ctx.strokeStyle = ctx.fillStyle = grad;
    const step = live ? 2 : 1;
    for (let i = 0; i <= 175; i += step) {
      const b = (i / 175 - 0.5) * PI;
      ctx.beginPath();
      for (let j = 0; j <= 340; j += step) {
        const [x, y, z, d] = point((j / 340) * 2 * PI, b);
        if (j === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
        const k = 0.34 + rnd() * 0.78;
        ctx.globalAlpha = (0.11 + 0.74 * rnd() ** 3) * (z < 0 ? 0.4 : 1);
        ctx.fillRect(x, y, k, k);
      }
      ctx.globalAlpha = (0.055 + 0.18 * (0.5 + 0.5 * cos(b * 10 + 0.2)) ** 3) * step;
      ctx.lineWidth = 0.61;
      ctx.stroke();
    }
    for (let i = 0; i < 14300; i += step) {
      const a = rnd() * PI * 2,
        b = Math.asin(2 * rnd() - 1);
      let [x, y, z, d] = point(a, b);
      const s = rnd(),
        drift = (rnd() - 0.3) * (0.14 + 1.0 * pow(s, 5));
      x *= 1 + drift;
      y *= 1 + drift;
      ctx.globalAlpha = (0.05 + rnd() ** 4 * 0.84) * (1 - s * 0.36) * (z > 0 ? 1 : 0.56);
      const size = 0.36 + rnd() ** 4 * 1.16;
      ctx.fillRect(x, y, size, size);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  };
})();
window.addEventListener("resize", () => drawWave());
