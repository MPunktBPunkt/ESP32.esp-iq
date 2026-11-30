/* Phase 14 V0 — cross-view linking via SelectionRange */

async function api(path, opts) {
  const r = await fetch(path, opts);
  return r.json();
}

function clearCanvas(c) {
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#0c1015";
  ctx.fillRect(0, 0, c.width, c.height);
  return ctx;
}

function plotLine(ctx, xs, ys, color, pad = 24) {
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const ymin = Math.min(...ys), ymax = Math.max(...ys);
  const dx = xmax - xmin || 1, dy = ymax - ymin || 1;
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  xs.forEach((x, i) => {
    const px = pad + ((x - xmin) / dx) * (w - 2 * pad);
    const py = h - pad - ((ys[i] - ymin) / dy) * (h - 2 * pad);
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  });
  ctx.stroke();
}

function plotScatter(ctx, xs, ys, color) {
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const lim = Math.max(
    Math.abs(Math.min(...xs, ...ys)),
    Math.abs(Math.max(...xs, ...ys)),
    1
  );
  const pad = 28;
  ctx.strokeStyle = "#2a3544";
  ctx.beginPath();
  ctx.moveTo(pad, h / 2); ctx.lineTo(w - pad, h / 2);
  ctx.moveTo(w / 2, pad); ctx.lineTo(w / 2, h - pad);
  ctx.stroke();
  ctx.fillStyle = color;
  xs.forEach((x, i) => {
    const px = w / 2 + (x / lim) * ((w - 2 * pad) / 2);
    const py = h / 2 - (ys[i] / lim) * ((h - 2 * pad) / 2);
    ctx.fillRect(px, py, 1.5, 1.5);
  });
}

async function refreshViews() {
  const [spec, iq, cst, meas] = await Promise.all([
    api("/api/spectrum"),
    api("/api/iq"),
    api("/api/constellation"),
    api("/api/measurement"),
  ]);

  const meta = document.getElementById("meta");
  if (meas && !meas.error) {
    meta.textContent = `${meas.source.path} · ${meas.sample_rate_hz} Hz · N=${meas.capture_length_samples}`;
    const s = meas.selection;
    document.getElementById("selReadout").textContent =
      `Selection: i=[${s.i0}, ${s.i1})  t=[${s.t0_s.toFixed(6)}, ${s.t1_s.toFixed(6)}) s`;
  }

  if (spec.freqs_bb_hz) {
    const ctx = clearCanvas(document.getElementById("cSpectrum"));
    plotLine(ctx, spec.freqs_bb_hz, spec.dbfs, "#3d9cf0");
    document.getElementById("specNote").textContent = spec.axis_note || "";
  }
  if (iq.t_s) {
    const ctx = clearCanvas(document.getElementById("cIq"));
    plotLine(ctx, iq.t_s, iq.i, "#3ecf8e");
    plotLine(ctx, iq.t_s, iq.q, "#f0a03d");
  }
  if (cst.i) {
    const ctx = clearCanvas(document.getElementById("cConst"));
    plotScatter(ctx, cst.i, cst.q, "#c4d4ff");
  }
}

async function loadBursts() {
  const data = await api("/api/bursts");
  const ul = document.getElementById("burstList");
  ul.innerHTML = "";
  (data.bursts || []).forEach((b, idx) => {
    const li = document.createElement("li");
    li.innerHTML = `<div class="t">Burst ${idx + 1}</div>
      <div class="s">${(b.duration_s * 1e6).toFixed(1)} µs · rms ${b.rms.toFixed(1)} · i ${b.i0}–${b.i1}</div>`;
    li.onclick = async () => {
      [...ul.children].forEach((c) => c.classList.remove("active"));
      li.classList.add("active");
      await api("/api/selection", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ i0: b.i0, i1: b.i1 }),
      });
      await refreshViews();
    };
    ul.appendChild(li);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("panel-" + btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("btnReload").onclick = async () => {
  await api("/api/load");
  await loadBursts();
  await refreshViews();
};

(async () => {
  await loadBursts();
  await refreshViews();
})();
