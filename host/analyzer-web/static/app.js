/* Phase 16 — Trigger / Burst Explorer / Timeline + Phase-15 views */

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
  if (!xs || !xs.length) return;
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
  const w = ctx.canvas.width, h = ctx.canvas.height, pad = 24;
  const dx = xmax - xmin || 1;
  const xOf = (f) => pad + ((f - xmin) / dx) * (w - 2 * pad);
  ctx.save();
  ctx.strokeStyle = "rgba(62, 207, 142, 0.45)";
  ctx.setLineDash([6, 4]);
  [trust.lower_bb_hz, trust.upper_bb_hz].forEach((f) => {
    const x = xOf(f);
    ctx.beginPath(); ctx.moveTo(x, pad); ctx.lineTo(x, h - pad); ctx.stroke();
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
  const cellW = w / rw, cellH = h / rows.length;
  let vmin = Infinity, vmax = -Infinity;
  rows.forEach((r) => r.forEach((v) => { vmin = Math.min(vmin, v); vmax = Math.max(vmax, v); }));
  const dv = vmax - vmin || 1;
  rows.forEach((row, y) => {
    row.forEach((v, x) => {
      const t = (v - vmin) / dv;
      ctx.fillStyle = `rgb(20,${Math.floor(40 + t * 200)},${Math.floor(80 + t * 160)})`;
      ctx.fillRect(x * cellW, y * cellH, cellW + 1, cellH + 1);
    });
  });
}

function plotTimeline(tl) {
  const c = document.getElementById("cTimeline");
  const ctx = clearCanvas(c);
  const n = tl.n_samples || 1;
  const pad = 10;
  const y = c.height / 2;
  ctx.strokeStyle = "#2a3544";
  ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(c.width - pad, y); ctx.stroke();
  (tl.events || []).forEach((e, idx) => {
    const x0 = pad + (e.start_sample / n) * (c.width - 2 * pad);
    const x1 = pad + (e.end_sample / n) * (c.width - 2 * pad);
    const xt = pad + ((e.trigger_sample || e.start_sample) / n) * (c.width - 2 * pad);
    ctx.fillStyle = "rgba(61,156,240,0.35)";
    ctx.fillRect(x0, y - 12, Math.max(2, x1 - x0), 24);
    ctx.fillStyle = "#f0a03d";
    ctx.fillRect(xt - 1, y - 16, 2, 32);
    ctx.fillStyle = "#e7eef7";
    ctx.font = "10px sans-serif";
    ctx.fillText("E" + (idx + 1), x0 + 2, y - 14);
  });
}

function setBadge(id, label, cls) {
  const el = document.getElementById(id);
  el.className = "trust " + (cls || label || "UNKNOWN");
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

function trigCfg() {
  const type = document.getElementById("trigType").value;
  const cfg = {
    type,
    threshold: Number(document.getElementById("trigThr").value),
    pre_fraction: Number(document.getElementById("preFrac").value),
    post_fraction: Number(document.getElementById("postFrac").value),
    band_start_bb_hz: Number(document.getElementById("bandLo").value) * 1e6,
    band_stop_bb_hz: Number(document.getElementById("bandHi").value) * 1e6,
    threshold_dbfs: -15,
    min_rms: Number(document.getElementById("trigThr").value),
  };
  return cfg;
}

async function refreshViews() {
  const [spec, iq, cst, sess, water, tl] = await Promise.all([
    api("/api/spectrum"),
    api("/api/iq"),
    api("/api/constellation"),
    api("/api/session"),
    api("/api/waterfall"),
    api("/api/timeline"),
  ]);

  if (sess) {
    setBadge("trigState", (sess.trigger && sess.trigger.state) || "DISARMED");
    if (!sess.error) {
      const c = sess.capture;
      const pk = sess.spectrum_peak;
      document.getElementById("meta").textContent =
        `${c.source} · Fs=${c.sample_rate_hz} · N=${c.sample_count}` +
        (sess.frozen ? " · FROZEN" : "") +
        ` · events=${(sess.events || []).length}` +
        ` · peak ${(pk.bb_hz / 1e6).toFixed(3)} MHz BB`;
      setBadge("trustBadge", pk.label || sess.quality?.trust_label);
      const tr = sess.trust_region;
      document.getElementById("trustDetail").innerHTML =
        `<div>RMS ${sess.quality.rms.toFixed(1)} · sat=${sess.quality.saturation}</div>` +
        `<div>Trusted ±${(tr.upper_bb_hz / 1e6).toFixed(0)} MHz · Abs RF ${pk.absolute.knowledge}</div>` +
        `<div>Trigger ${(sess.trigger && sess.trigger.state) || "?"}</div>`;
      const s = sess.selection;
      document.getElementById("selReadout").textContent =
        `Selection: ${s.capture_id.slice(0, 8)}… i=[${s.start_sample},${s.end_sample})`;
    } else {
      setBadge("trustBadge", "UNKNOWN");
    }
  }

  if (spec.frequencies_bb_hz) {
    const ctx = clearCanvas(document.getElementById("cSpectrum"));
    plotLine(ctx, spec.frequencies_bb_hz, spec.magnitude_dbfs, "#3d9cf0");
    plotTrustGuides(ctx, spec.trust_region, Math.min(...spec.frequencies_bb_hz), Math.max(...spec.frequencies_bb_hz));
    document.getElementById("specNote").textContent =
      `${spec.axis_note || ""} · ${spec.peak_trust_label} (${spec.peak_reason})`;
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
  if (water.rows) plotWaterfall(document.getElementById("cWater").getContext("2d"), water.rows);
  if (tl) plotTimeline(tl);
}

async function loadBursts() {
  const data = await api("/api/bursts");
  const ul = document.getElementById("burstList");
  ul.innerHTML = "";
  (data.bursts || []).forEach((b, idx) => {
    const li = document.createElement("li");
    li.innerHTML = `<div>E${idx + 1} · ${b.trigger_type || "?"} · ${b.event_type || ""}</div>
      <div class="s">i ${b.i0}–${b.i1} trig=${b.trigger_sample} · rms ${(b.rms || 0).toFixed(1)} · ${b.trust_label || ""}</div>`;
    li.onclick = async () => {
      [...ul.children].forEach((c) => c.classList.remove("active"));
      li.classList.add("active");
      await api("/api/event/select", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: b.id }),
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
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(liveBody()),
  });
  if (r.error) return alert(r.error);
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
  const r = await api("/api/export/iqcap", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  alert(r.error || ("Saved " + r.path));
};
document.getElementById("btnCfg").onclick = async () => {
  const r = await api("/api/trigger/configure", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(trigCfg()),
  });
  if (r.error) alert(r.error);
  await refreshViews();
};
document.getElementById("btnRun").onclick = async () => {
  await api("/api/trigger/configure", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(trigCfg()),
  });
  const r = await api("/api/trigger/run", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(trigCfg()),
  });
  if (r.error) alert(r.error);
  await loadBursts();
  await refreshViews();
};
document.getElementById("btnArm").onclick = async () => {
  await api("/api/trigger/configure", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(trigCfg()),
  });
  const r = await api("/api/trigger/arm", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
  });
  if (r.error) alert(r.error);
  const poll = setInterval(async () => {
    await refreshViews();
    await loadBursts();
    const s = await api("/api/trigger/status");
    if (["COMPLETE", "TIMEOUT", "ERROR", "ABORTED", "DISARMED"].includes(s.state)) clearInterval(poll);
  }, 500);
};
document.getElementById("btnDisarm").onclick = async () => {
  await api("/api/trigger/disarm", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await refreshViews();
};
document.getElementById("btnAbort").onclick = async () => {
  await api("/api/trigger/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await refreshViews();
};

(async () => {
  await loadBursts();
  await refreshViews();
})();
