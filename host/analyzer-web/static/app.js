/* Phase 15 — Live Analyzer UI with trust badges + cross-view SelectionRange */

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
  if (!xs.length) return;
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

function plotTrustGuides(ctx, trust, xmin, xmax) {
  if (!trust) return;
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const pad = 24;
  const dx = xmax - xmin || 1;
  const xOf = (f) => pad + ((f - xmin) / dx) * (w - 2 * pad);
  ctx.save();
  ctx.strokeStyle = "rgba(62, 207, 142, 0.45)";
  ctx.setLineDash([6, 4]);
  [trust.lower_bb_hz, trust.upper_bb_hz].forEach((f) => {
    const x = xOf(f);
    ctx.beginPath();
    ctx.moveTo(x, pad);
    ctx.lineTo(x, h - pad);
    ctx.stroke();
  });
  ctx.restore();
}

function plotScatter(ctx, xs, ys) {
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const lim = Math.max(Math.abs(Math.min(...xs, ...ys)), Math.abs(Math.max(...xs, ...ys)), 1);
  const pad = 28;
  ctx.strokeStyle = "#2a3544";
  ctx.beginPath();
  ctx.moveTo(pad, h / 2); ctx.lineTo(w - pad, h / 2);
  ctx.moveTo(w / 2, pad); ctx.lineTo(w / 2, h - pad);
  ctx.stroke();
  ctx.fillStyle = "#c4d4ff";
  xs.forEach((x, i) => {
    const px = w / 2 + (x / lim) * ((w - 2 * pad) / 2);
    const py = h / 2 - (ys[i] / lim) * ((h - 2 * pad) / 2);
    ctx.fillRect(px, py, 1.5, 1.5);
  });
}

function plotWaterfall(ctx, rows) {
  clearCanvas(ctx.canvas);
  if (!rows.length) return;
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const rw = rows[0].length;
  const cellW = w / rw;
  const cellH = h / rows.length;
  let vmin = Infinity, vmax = -Infinity;
  rows.forEach((r) => r.forEach((v) => { vmin = Math.min(vmin, v); vmax = Math.max(vmax, v); }));
  const dv = vmax - vmin || 1;
  rows.forEach((row, y) => {
    row.forEach((v, x) => {
      const t = (v - vmin) / dv;
      const g = Math.floor(40 + t * 200);
      const b = Math.floor(80 + t * 160);
      ctx.fillStyle = `rgb(20,${g},${b})`;
      ctx.fillRect(x * cellW, y * cellH, cellW + 1, cellH + 1);
    });
  });
}

function setTrustBadge(label) {
  const el = document.getElementById("trustBadge");
  el.className = "trust " + (label || "UNKNOWN");
  el.textContent = label || "UNKNOWN";
}

function liveBody() {
  const lo = document.getElementById("loMhz").value;
  return {
    samples: Number(document.getElementById("samples").value) || 4096,
    rate_code: Number(document.getElementById("rateCode").value) || 0,
    lo_mhz: lo === "" ? null : Number(lo),
  };
}

async function refreshViews() {
  const [spec, iq, cst, sess, water] = await Promise.all([
    api("/api/spectrum"),
    api("/api/iq"),
    api("/api/constellation"),
    api("/api/session"),
    api("/api/waterfall"),
  ]);

  if (sess && !sess.error) {
    const c = sess.capture;
    const pk = sess.spectrum_peak;
    document.getElementById("meta").textContent =
      `${c.source} · Fs=${c.sample_rate_hz} · N=${c.sample_count}` +
      (c.lo_programmed_mhz != null ? ` · LO_cmd=${c.lo_programmed_mhz} MHz (label)` : "") +
      (sess.frozen ? " · FROZEN" : "") +
      ` · peak ${ (pk.bb_hz/1e6).toFixed(3) } MHz BB`;
    setTrustBadge(pk.label || sess.quality?.trust_label);
    const tr = sess.trust_region;
    document.getElementById("trustDetail").innerHTML =
      `<div>RMS ${sess.quality.rms.toFixed(1)} · sat=${sess.quality.saturation}</div>` +
      `<div>Trusted span ±${(tr.upper_bb_hz/1e6).toFixed(0)} MHz BB</div>` +
      `<div>Abs RF: ${pk.absolute.knowledge}</div>` +
      `<div class="s">${(sess.quality.reasons || []).join("; ")}</div>`;
    const s = sess.selection;
    document.getElementById("selReadout").textContent =
      `Selection: capture=${s.capture_id.slice(0,8)}… i=[${s.start_sample},${s.end_sample})`;
  }

  if (spec.frequencies_bb_hz) {
    const ctx = clearCanvas(document.getElementById("cSpectrum"));
    const xs = spec.frequencies_bb_hz;
    plotLine(ctx, xs, spec.magnitude_dbfs, "#3d9cf0");
    plotTrustGuides(ctx, spec.trust_region, Math.min(...xs), Math.max(...xs));
    document.getElementById("specNote").textContent =
      `${spec.axis_note || ""} · peak ${spec.peak_trust_label} (${spec.peak_reason})`;
  }
  if (iq.t_s) {
    const ctx = clearCanvas(document.getElementById("cIq"));
    plotLine(ctx, iq.t_s, iq.i, "#3ecf8e");
    plotLine(ctx, iq.t_s, iq.q, "#f0a03d");
  }
  if (cst.i) {
    const ctx = clearCanvas(document.getElementById("cConst"));
    plotScatter(ctx, cst.i, cst.q);
  }
  if (water.rows) {
    plotWaterfall(document.getElementById("cWater").getContext("2d"), water.rows);
  }
}

async function loadBursts() {
  const data = await api("/api/bursts");
  const ul = document.getElementById("burstList");
  ul.innerHTML = "";
  (data.bursts || []).forEach((b, idx) => {
    const li = document.createElement("li");
    li.innerHTML = `<div>Event ${idx + 1}</div>
      <div class="s">i ${b.i0}–${b.i1} · rms ${(b.rms || 0).toFixed(1)}</div>`;
    li.onclick = async () => {
      [...ul.children].forEach((c) => c.classList.remove("active"));
      li.classList.add("active");
      await api("/api/selection", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ start_sample: b.i0, end_sample: b.i1 }),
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
document.getElementById("btnLive").onclick = async () => {
  const r = await api("/api/live/capture", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(liveBody()),
  });
  if (r.error) { alert(r.error); return; }
  await loadBursts();
  await refreshViews();
};
document.getElementById("btnFreeze").onclick = async () => {
  await api("/api/freeze", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await refreshViews();
};
document.getElementById("btnUnfreeze").onclick = async () => {
  await api("/api/unfreeze", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await refreshViews();
};
document.getElementById("btnExport").onclick = async () => {
  const r = await api("/api/export/iqcap", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (r.error) alert(r.error);
  else alert("Saved " + r.path);
};

(async () => {
  await loadBursts();
  await refreshViews();
})();
