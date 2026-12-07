/* RX and TX product view. Research files stay in the closed section. */

async function api(path, opts) {
  const r = await fetch(path, opts);
  const text = await r.text();
  try {
    return JSON.parse(text);
  } catch (e) {
    throw new Error(text.slice(0, 180) || r.statusText);
  }
}

function setBusy(text) {
  const el = document.getElementById("busy");
  if (!text) {
    el.hidden = true;
    el.textContent = "";
    return;
  }
  el.hidden = false;
  el.textContent = text;
}

function clearCanvas(c) {
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#0c1015";
  ctx.fillRect(0, 0, c.width, c.height);
  return ctx;
}

function mhz(hz) {
  return (hz / 1e6).toFixed(3);
}

function plotSpectrum(ctx, spec) {
  const xs = spec.frequencies_bb_hz;
  const ys = spec.magnitude_dbfs;
  if (!xs || !xs.length) return;
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const padL = 52, padR = 16, padT = 28, padB = 40;
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const ymin = Math.min(...ys), ymax = Math.max(...ys);
  const dx = xmax - xmin || 1, dy = ymax - ymin || 1;
  const xOf = (f) => padL + ((f - xmin) / dx) * (w - padL - padR);
  const yOf = (v) => h - padB - ((v - ymin) / dy) * (h - padT - padB);

  // axes
  ctx.strokeStyle = "#2a3544";
  ctx.beginPath();
  ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB);
  ctx.stroke();
  ctx.fillStyle = "#8a9bb0";
  ctx.font = "11px sans-serif";
  ctx.fillText("relative dB", 6, padT + 8);
  ctx.fillText("baseband MHz", w / 2 - 36, h - 8);
  // tick labels
  [-fsHalf(spec), 0, fsHalf(spec)].forEach((f) => {
    if (f < xmin || f > xmax) return;
    const x = xOf(f);
    ctx.strokeStyle = "#1c2530";
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillStyle = "#8a9bb0";
    ctx.fillText(mhz(f), x - 14, h - padB + 14);
  });

  // overlays
  const colors = {
    trust: "rgba(62, 207, 142, 0.55)",
    nominal_channel: "rgba(240, 160, 61, 0.45)",
    ofdm_subcarriers: "rgba(240, 160, 61, 0.25)",
    occupied: "rgba(196, 212, 255, 0.35)",
    peak: "#f05d5d",
    capture: "rgba(100,120,140,0.25)",
  };
  (spec.overlays || []).forEach((ov) => {
    if (ov.kind === "capture") return; // full span = plot width
    if (ov.kind === "nominal_channel" || ov.kind === "ofdm_subcarriers") return;
    const col = colors[ov.kind] || "rgba(255,255,255,0.2)";
    if (ov.kind === "peak") return;
    const x0 = xOf(ov.bb_start_hz), x1 = xOf(ov.bb_stop_hz);
    ctx.fillStyle = col.replace("0.55", "0.08").replace("0.45", "0.08").replace("0.35", "0.1").replace("0.25", "0.08");
    if (ov.kind === "trust" || ov.kind === "nominal_channel" || ov.kind === "ofdm_subcarriers" || ov.kind === "occupied") {
      ctx.fillRect(Math.min(x0, x1), padT, Math.abs(x1 - x0), h - padT - padB);
    }
    ctx.strokeStyle = col;
    ctx.setLineDash(ov.kind === "trust" ? [6, 4] : ov.kind === "nominal_channel" ? [2, 4] : []);
    ctx.beginPath(); ctx.moveTo(x0, padT); ctx.lineTo(x0, h - padB); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x1, padT); ctx.lineTo(x1, h - padB); ctx.stroke();
    ctx.setLineDash([]);
  });

  ctx.beginPath();
  xs.forEach((x, i) => {
    const px = xOf(x), py = yOf(ys[i]);
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  });
  ctx.lineTo(xOf(xs[xs.length - 1]), h - padB);
  ctx.lineTo(xOf(xs[0]), h - padB);
  ctx.closePath();
  ctx.fillStyle = "rgba(61, 156, 240, 0.38)";
  ctx.fill();

  ctx.strokeStyle = "#3d9cf0";
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  xs.forEach((x, i) => {
    const px = xOf(x), py = yOf(ys[i]);
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  });
  ctx.stroke();

  (spec.overlays || []).forEach((ov) => {
    if (ov.kind !== "peak") return;
    const x = xOf(ov.bb_start_hz);
    ctx.strokeStyle = "#f05d5d";
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillStyle = "#f05d5d";
    ctx.fillText(mhz(ov.bb_start_hz) + " MHz", Math.min(x + 6, w - padR - 64), padT + 16);
  });
}

function fsHalf(spec) {
  return (spec.sample_rate_hz || 0) / 2;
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
  ctx.fillStyle = "#8a9bb0";
  ctx.font = "11px sans-serif";
  ctx.fillText("I →", w - 40, h / 2 - 6);
  ctx.fillText("Q ↑", w / 2 + 6, pad + 10);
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

function setBadge(id, label) {
  const el = document.getElementById(id);
  const name = label || "UNKNOWN";
  el.className = "trust " + name;
  el.textContent = "BB " + name;
}

function setArm(label) {
  const el = document.getElementById("trigState");
  const name = label || "DISARMED";
  el.className = "arm " + name;
  el.textContent = name;
}

function selectedPort() {
  return document.getElementById("device").value;
}

function requireDevice() {
  if (selectedPort()) return true;
  alert("Choose a device. The ACM index is not an identity.");
  return false;
}

function liveBody() {
  const lo = document.getElementById("loMhz").value;
  const rate = document.getElementById("rateCode").value;
  return {
    port: selectedPort(),
    samples: Number(document.getElementById("samples").value) || 16380,
    rate_code: rate === "" ? 6 : Number(rate),
    lo_mhz: lo === "" ? null : Number(lo),
  };
}

function trigCfg() {
  const type = document.getElementById("trigType").value;
  return {
    type,
    threshold: Number(document.getElementById("trigThr").value),
    pre_fraction: Number(document.getElementById("preFrac").value),
    post_fraction: Number(document.getElementById("postFrac").value),
    band_start_bb_hz: Number(document.getElementById("bandLo").value) * 1e6,
    band_stop_bb_hz: Number(document.getElementById("bandHi").value) * 1e6,
    threshold_dbfs: -15,
    min_rms: Number(document.getElementById("trigThr").value),
  };
}

function fmtMetric(m) {
  if (!m) return "—";
  if (m.value == null) return `${m.status}`;
  const v = typeof m.value === "number" ? (Math.abs(m.value) >= 1000 ? m.value.toExponential(3) : m.value.toFixed(3)) : m.value;
  return `${v} ${m.unit || ""} [${m.status}]`;
}

async function refreshViews() {
  const [spec, iq, cst, sess, water, tl, pipe, bw] = await Promise.all([
    api("/api/spectrum"),
    api("/api/iq"),
    api("/api/raw_iq"),
    api("/api/session"),
    api("/api/waterfall"),
    api("/api/timeline"),
    api("/api/pipeline"),
    api("/api/bandwidths"),
  ]);

  if (sess && sess.trigger) setArm(sess.trigger.state || "DISARMED");
  if (sess && !sess.error) {
    const c = sess.capture;
    const pk = sess.spectrum_peak;
    const ax = sess.frequency_axis || {};
    const lo = ax.lo_programmed_mhz != null ? ax.lo_programmed_mhz : c.lo_programmed_mhz;
    document.getElementById("meta").textContent =
      `${c.source} · Fs=${(c.sample_rate_hz/1e6).toFixed(0)} MS/s · N=${c.sample_count}` +
      (lo != null ? ` · RF label ${lo} MHz` : " · RF label —") +
      (sess.frozen ? " · FROZEN" : "") +
      ` · events=${(sess.events || []).length}` +
      ` · peak ${mhz(pk.bb_hz)} MHz BB`;
    setBadge("trustBadge", pk.label || sess.quality?.trust_label);
    document.getElementById("absRf").textContent = "Absolute RF: UNKNOWN";
    const tr = sess.trust_region;
    document.getElementById("trustDetail").innerHTML =
      `<div>RMS ${sess.quality.rms.toFixed(1)} · sat=${sess.quality.saturation}</div>` +
      `<div>Trusted ±${(tr.upper_bb_hz / 1e6).toFixed(0)} MHz · Abs RF ${pk.absolute.knowledge}</div>` +
      `<div>Trigger ${(sess.trigger && sess.trigger.state) || "?"}</div>` +
      `<div>RF abs: UNKNOWN · BB peak ${mhz(pk.bb_hz)} MHz</div>`;
    document.getElementById("selReadout").textContent =
      `Selection: ${sess.selection.capture_id.slice(0, 8)}… i=[${sess.selection.start_sample},${sess.selection.end_sample})`;
  } else {
    setBadge("trustBadge", "UNKNOWN");
    document.getElementById("absRf").textContent = "Absolute RF: UNKNOWN";
  }

  if (pipe && !pipe.error) {
    document.getElementById("pipelineBox").innerHTML =
      `<div><strong>${pipe.highest_state}</strong></div>` +
      `<div>captured=${pipe.captured} energy_est=${pipe.signal_present ? "yes" : "no"}</div>` +
      `<div>burst_cand=${pipe.burst_candidate} events=${pipe.n_events}</div>` +
      `<div>PHY/Protocol: not evaluated (17A)</div>` +
      (pipe.notes || []).map((n) => `<div class="s">${n}</div>`).join("");
  }

  if (bw && !bw.error) {
    const dig = bw.digital_capture_bandwidth || {};
    const tr = bw.trusted_measurement_bandwidth || {};
    const oc = bw.signal_occupied_bandwidth || {};
    document.getElementById("bwBox").innerHTML =
      `<div>Capture ±${((dig.half_bandwidth_hz||0)/1e6).toFixed(1)} MHz</div>` +
      `<div>Trust ±${((tr.half_bandwidth_hz||0)/1e6).toFixed(1)} MHz</div>` +
      `<div>Occupied, relative ~${oc.estimate_hz != null ? (oc.estimate_hz/1e6).toFixed(2)+" MHz" : "—"} [${oc.status||""}]</div>`;
  }

  if (spec.frequencies_bb_hz) {
    const ctx = clearCanvas(document.getElementById("cSpectrum"));
    plotSpectrum(ctx, spec);
    const ax = spec.frequency_axis || {};
    const res = spec.frequency_resolution_hz;
    document.getElementById("specMeta").textContent =
      `RF label: ${ax.lo_programmed_mhz != null ? ax.lo_programmed_mhz + " MHz (command)" : "—"} · ` +
      `absolute RF UNKNOWN · digital dBFS, not dBm · Fs=${(spec.sample_rate_hz/1e6).toFixed(0)} MS/s · ` +
      `BB ${mhz(ax.bb_lower_hz||(-spec.sample_rate_hz/2))}…${mhz(ax.bb_upper_hz||(spec.sample_rate_hz/2))} MHz · ` +
      `FFT ${spec.fft_size} · Δf=${res ? (res/1e3).toFixed(2)+" kHz" : "—"} · window=${spec.window} · ` +
      `peak ${mhz(spec.peak_bb_hz)} MHz @ ${spec.peak_dbfs.toFixed(1)} dBFS`;
    document.getElementById("specNote").textContent =
      `${spec.axis_note || ""} · ${spec.peak_trust_label} (${spec.peak_reason}) · overlays=reference only`;
  }
  if (iq.t_s) {
    const ctx = clearCanvas(document.getElementById("cIq"));
    plotLine(ctx, iq.t_s, iq.i, "#3ecf8e");
    plotLine(ctx, iq.t_s, iq.q, "#f0a03d");
  }
  if (cst.i) {
    const ctx = clearCanvas(document.getElementById("cConst"));
    plotScatter(ctx, cst.i, cst.q);
    document.getElementById("rawIqTitle").textContent =
      (cst.title || "Raw IQ Scatter") + " — " + (cst.subtitle || "time-domain scatter");
    const m = cst.metrics || {};
    document.getElementById("rawIqMetrics").textContent =
      `I RMS ${m.i_rms?.toFixed?.(2) ?? "—"}  Q RMS ${m.q_rms?.toFixed?.(2) ?? "—"}\n` +
      `Total RMS ${m.total_rms?.toFixed?.(2) ?? "—"}  Peak ${m.peak?.toFixed?.(2) ?? "—"}  Crest ${m.crest_factor?.toFixed?.(2) ?? "—"}\n` +
      `DC I ${m.dc_offset_i?.toFixed?.(2) ?? "—"}  Q ${m.dc_offset_q?.toFixed?.(2) ?? "—"}\n` +
      `Clip ${m.clipping_count} (${((m.clipping_ratio||0)*100).toFixed(2)}%)  N=${m.sample_count}  Fs=${m.sample_rate_hz}\n` +
      `Duration ${m.capture_duration_s != null ? (m.capture_duration_s*1e3).toFixed(3)+" ms" : "—"}`;
  }
  if (water.rows) plotWaterfall(document.getElementById("cWater").getContext("2d"), water.rows);
  if (tl) plotTimeline(tl);
}

async function loadBursts() {
  const data = await api("/api/bursts");
  const ul = document.getElementById("burstList");
  ul.innerHTML = "";
  if (!(data.bursts || []).length) {
    const li = document.createElement("li");
    li.innerHTML = `<div>No Event objects</div><div class="s">Capture may still have signal energy — see Pipeline</div>`;
    ul.appendChild(li);
  }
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

document.querySelectorAll(".modebtn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".modebtn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".mode").forEach((m) => m.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("mode-" + btn.dataset.mode).classList.add("active");
  });
});

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("panel-" + btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("btnLoadIqcap").onclick = async () => {
  const path = document.getElementById("iqcapPath").value.trim();
  if (!path) return alert("Enter an IQCAP path.");
  const r = await api("/api/load", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  if (r.error) return alert(r.error);
  await loadBursts();
  await refreshViews();
};
document.getElementById("btnLive").onclick = async () => {
  if (!requireDevice()) return;
  setBusy("Capturing. A new session reboots the board first.");
  try {
    const r = await api("/api/live/capture", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(liveBody()),
    });
    if (r.error) {
      paintClaim("txResult", r.error, true);
      return;
    }
    await loadBursts();
    await refreshViews();
  } catch (e) {
    paintClaim("txResult", String(e), true);
  } finally {
    setBusy("");
  }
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
  if (!requireDevice()) return;
  await api("/api/live/cfg", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(liveBody()),
  });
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

function plotConstPoints(canvasId, pts, alphabet) {
  const c = document.getElementById(canvasId);
  if (!c || !pts || !pts.length) return;
  const ctx = clearCanvas(c);
  const xs = pts.map((p) => p.re), ys = pts.map((p) => p.im);
  plotScatter(ctx, xs, ys);
  if (alphabet && alphabet.length) {
    ctx.fillStyle = "#f05d5d";
    const lim = Math.max(Math.abs(Math.min(...xs, ...ys)), Math.abs(Math.max(...xs, ...ys)), 1);
    const pad = 28, w = c.width, h = c.height;
    alphabet.forEach((a) => {
      const px = w / 2 + (a.re / lim) * ((w - 2 * pad) / 2);
      const py = h / 2 - (a.im / lim) * ((h - 2 * pad) / 2);
      ctx.fillRect(px - 2, py - 2, 4, 4);
    });
  }
}

async function loadCharacterization() {
  const box = document.getElementById("charBox");
  try {
    const s = await api("/api/char/summary");
    if (s.error) { box.textContent = s.error; return; }
    const fit = s.frequency_linearity || {};
    const rtl = s.rtl || {};
    box.textContent =
      `CW points: ${(s.cw_sweep||[]).length}  dual_any=${(s.gates||{}).dual_any}  qam=${(s.gates||{}).qam_ran}\n` +
      `Linearity ESTIMATED: slope=${fit.slope?.toFixed?.(4)} intercept=${fit.intercept_hz?.toFixed?.(0)} Hz R²=${fit.r_squared?.toFixed?.(5)}\n` +
      `mean err=${fit.mean_error_hz?.toFixed?.(0)} Hz  max|err|=${fit.max_abs_error_hz?.toFixed?.(0)} Hz\n` +
      `RTL open=${rtl.probe?.open_ok} antenna=LIMITED calibrated=NO\n` +
      `Abs RF=UNKNOWN  Abs dBm=none  CAP16 burst only\n` +
      `Gap @16MS/s Nyquist: ${JSON.stringify(s.cw_gap_not_tested_at_16Msps||[])}`;
    // relative response plot
    const rows = (s.cw_sweep || []).filter((r) => r.rms < 170 && !r.near_dc_special);
    if (rows.length) {
      const ref = rows.find((r) => Math.abs(r.requested_frequency_hz - 2e6) < 1) || rows[0];
      const xs = rows.map((r) => r.requested_frequency_hz);
      // use SNR estimate as relative level proxy when peak_dbfs ~0
      const ys = rows.map((r) => (r.snr_estimate_db ?? 0) - (ref.snr_estimate_db ?? 0));
      const ctx = clearCanvas(document.getElementById("cResp"));
      plotLine(ctx, xs, ys, "#3ecf8e");
    }
    const q = await api("/api/char/qam16");
    if (!q.error) {
      plotConstPoints("cSym", q.symbol_scatter || [], null);
      plotConstPoints("cQam", q.equalized || [], q.alphabet || []);
      document.getElementById("qamMeta").textContent =
        "Equalized 16-QAM from known waveform (ESTIMATED) — not WLAN OFDM constellation";
    }
  } catch (e) {
    box.textContent = String(e);
  }
}

function fillDeviceSelect(sel, devices) {
  const current = sel.value;
  sel.innerHTML = "";
  const blank = document.createElement("option");
  blank.value = "";
  blank.textContent = "choose";
  sel.appendChild(blank);
  devices.forEach((d) => {
    const opt = document.createElement("option");
    opt.value = d.port;
    opt.textContent = `${d.name} · ${d.usb_serial}`;
    opt.title = d.port;
    sel.appendChild(opt);
  });
  if ([...sel.options].some((opt) => opt.value === current)) sel.value = current;
}

async function loadDevices() {
  const data = await api("/api/devices");
  const devices = data.devices || [];
  fillDeviceSelect(document.getElementById("device"), devices);
  fillDeviceSelect(document.getElementById("lbTx"), devices);
  fillDeviceSelect(document.getElementById("lbRx"), devices);
}

function txPortBody() {
  return { port: selectedPort() };
}

function paintClaim(id, text, bad) {
  const el = document.getElementById(id);
  el.textContent = text;
  el.className = bad ? "claim bad" : "claim";
}

function paintTx(row) {
  if (!row) return;
  const ident = row.identity || {};
  const f = row.fields || {};
  const status = [
    `device ${ident.name || "—"} · ${ident.usb_serial || "—"}`,
    `firmware ${ident.firmware || "not reported"}`,
    `state ${f.state || "—"}    radio_owner ${f.radio_owner || "—"}`,
    `configured ${f.configured ?? "—"}    channel label ${f.channel ?? "—"}    rate_msps ${f.rate_msps ?? "—"}`,
    `n ${f.n ?? "—"}    loaded ${f.loaded ?? "—"}    running ${f.running ?? "—"}`,
    "nco_clear forced",
    "freq_abs UNKNOWN",
    "power_dbm UNKNOWN",
  ].join("\n");
  if (f.state || f.radio_owner) paintClaim("txStatus", status, false);
  const line = row.last || row.error || (row.lines || []).join("\n") || "—";
  paintClaim("txResult", line, String(line).startsWith("ERR") || row.ok === false || Boolean(row.error && !row.last));
}

async function refreshEvidence() {
  const ev = await api("/api/evidence");
  const id = ev.identity || {};
  const tx = ev.last_tx || {};
  const cap = ev.last_capture || {};
  const lim = ev.limits || {};
  paintClaim("evidenceBox", [
    `device          ${id.name || "—"}`,
    `usb serial      ${id.usb_serial || "—"}`,
    `firmware        ${id.firmware || "not reported"}`,
    `image SHA       ${id.image_sha256 || "not reported by the device"}`,
    `MAC             ${id.mac || "not reported by serial status"}`,
    `IP              ${id.ip || "not reported"}`,
    `mDNS            ${id.mdns || "not reported"}`,
    `transport       ${id.port || "—"}`,
    `capture         ${cap.capture_id || "—"}`,
    `capture time    ${cap.timestamp_utc || "—"}`,
    `samples         ${cap.sample_count ?? "—"}`,
    `sample rate Hz  ${cap.sample_rate_hz ?? "—"}`,
    `RF label MHz    ${cap.rf_label_mhz ?? "—"}`,
    `capture CRC     ${cap.payload_crc32 || "—"}`,
    `last TX         ${tx.last || "—"}`,
    ...((ev.loopbacks || []).map((row) =>
      `loopback        ${row.direction || "—"}  ${row.verdict || "—"}  peak ${row.measurement?.peak_bb_hz ?? "—"} Hz  bin ${row.measurement?.peak_bin ?? "—"}  crc ${row.rx?.crc32 || "—"}`)),
    `baseband        ${lim.baseband || "—"}`,
    `absolute RF     ${lim.absolute_rf || "UNKNOWN"}`,
    `power           ${lim.power_dbm || "UNKNOWN"}`,
    `EIRP            ${lim.eirp || "UNKNOWN"}`,
    `PHY             ${lim.phy || "NOT_PROVEN"}`,
  ].join("\n"), false);
  paintEvidenceSpectra(ev.loopbacks || []);
}

async function txSend(path, extra, method) {
  if (!requireDevice()) return null;
  setBusy("Working. A new session reboots the board and can take half a minute.");
  const opts = method === "GET" ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...txPortBody(), ...extra }),
  };
  try {
    const row = await api(path, opts);
    paintTx(row);
    await refreshEvidence();
    return row;
  } catch (e) {
    paintClaim("txResult", String(e), true);
    return null;
  } finally {
    setBusy("");
  }
}

async function iq10FileB64() {
  const input = document.getElementById("txFile");
  const file = input.files && input.files[0];
  if (!file) throw new Error("choose an IQ10 file");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 4096) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 4096));
  }
  return btoa(binary);
}

document.getElementById("btnTxStatus").onclick = () => txSend("/api/tx/status?port=" + encodeURIComponent(selectedPort()), {}, "GET");
document.getElementById("btnTxConfig").onclick = () => txSend("/api/tx/config", {
  channel: Number(document.getElementById("txChannel").value),
  rate_msps: Number(document.getElementById("txRate").value),
});
document.getElementById("btnTxLoad").onclick = async () => {
  if (document.getElementById("txWave").value === "file") {
    try {
      const iq10_b64 = await iq10FileB64();
      await txSend("/api/tx/load", { waveform: "file", iq10_b64 });
    } catch (e) {
      paintClaim("txResult", String(e), true);
    }
    return;
  }
  await txSend("/api/tx/load", {
    waveform: "tone",
    samples: Number(document.getElementById("txSamples").value),
    amplitude: Number(document.getElementById("txAmp").value),
  });
};
document.getElementById("btnTxRelease").onclick = () => txSend("/api/tx/release", {});
document.getElementById("btnTxStart").onclick = () => txSend("/api/tx/start", {});
document.getElementById("btnTxStop").onclick = () => txSend("/api/tx/stop", {});

function msps(hz) {
  if (hz == null || !Number.isFinite(Number(hz))) return "—";
  const n = Number(hz) / 1e6;
  return (Number.isInteger(n) ? String(n) : n.toFixed(3)) + " MS/s";
}

function measureText(row) {
  const tx = row.tx || {};
  const rx = row.rx || {};
  const m = row.measurement || {};
  const lim = row.limits || {};
  const crc = rx.valid && rx.crc32 ? `OK ${rx.crc32}` : "FAIL";
  const fft = m.fft_size
    ? `${m.fft_size} ${m.window || "hann"}, resolution ${m.frequency_resolution_hz} Hz`
    : "—";
  return [
    `direction: ${row.direction || "—"}`,
    `verdict: ${row.verdict || "FAIL"}`,
    "",
    "TX",
    `device: ${tx.device || "—"}`,
    `rate: ${msps(tx.fs_hz)}`,
    `waveform: ${tx.waveform || "IQ10 tone"}`,
    `samples: ${tx.sample_count ?? "—"}`,
    `amplitude: ${tx.amplitude_counts ?? "—"}`,
    "",
    "RX",
    `device: ${rx.device || "—"}`,
    "capture: CAP16",
    `samples: ${rx.sample_count ?? "—"}`,
    `Fs: ${msps(rx.fs_hz)}`,
    `CRC: ${crc}`,
    "",
    "MEASUREMENT",
    `peak: ${m.peak_bb_hz == null ? "—" : m.peak_bb_hz + " Hz"}`,
    `peak bin: ${m.peak_bin ?? "—"}`,
    `FFT: ${fft}`,
    `absolute RF: ${lim.absolute_rf || "UNKNOWN"}`,
    `power: ${lim.power_dbm || "UNKNOWN"}`,
    `EIRP: ${lim.eirp || "UNKNOWN"}`,
    `PHY: ${lim.phy || "NOT_PROVEN"}`,
  ].join("\n");
}

function paintSpectrumCanvas(canvas, spec) {
  const ctx = clearCanvas(canvas);
  const xs = spec && spec.frequencies_bb_hz;
  if (!xs || !xs.length || !spec.magnitude_dbfs || spec.magnitude_dbfs.length !== xs.length) {
    return 0;
  }
  plotSpectrum(ctx, spec);
  return xs.length;
}

function paintLoop(row) {
  const spec = row.spectrum;
  paintClaim("lbResult", [
    `direction       ${row.direction || "—"}`,
    `verdict         ${row.verdict || "FAIL"}`,
    row.error ? `error           ${row.error}` : "",
    "absolute RF     UNKNOWN",
    "power dBm       UNKNOWN",
  ].filter(Boolean).join("\n"), row.verdict !== "PASS");
  const measure = document.getElementById("lbMeasure");
  measure.textContent = measureText(row);
  measure.className = row.verdict === "PASS" ? "claim" : "claim bad";
  const n = paintSpectrumCanvas(document.getElementById("cLoopSpec"), spec);
  const axis = document.getElementById("lbAxis");
  const state = document.getElementById("lbPlotState");
  if (n) {
    const xs = spec.frequencies_bb_hz;
    axis.textContent = `Frequency: ${mhz(Math.min(...xs))} … ${mhz(Math.max(...xs))} MHz baseband. Not absolute RF.`;
    state.textContent = `Filled from ${n} FFT bins of the CAP16 capture. Peak is a bin in that FFT.`;
  } else {
    axis.textContent = "Frequency axis is baseband. Absolute RF is UNKNOWN.";
    state.textContent = "Spectrum not filled. No CAP16 FFT in this result.";
  }
  const iq = row.iq || {};
  const iqCtx = clearCanvas(document.getElementById("cLoopIq"));
  if (iq.i && iq.i.length) plotScatter(iqCtx, iq.i, iq.q || []);
}

function paintEvidenceSpectra(rows) {
  const host = document.getElementById("evSpectra");
  host.innerHTML = "";
  (rows || []).forEach((row) => {
    const block = document.createElement("div");
    block.className = "spec-layout";
    const left = document.createElement("div");
    const title = document.createElement("h3");
    title.textContent = row.direction || "Loopback";
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 320;
    const note = document.createElement("p");
    note.className = "hint";
    left.append(title, canvas, note);
    const pre = document.createElement("pre");
    pre.className = "claim";
    pre.textContent = measureText(row);
    block.append(left, pre);
    host.append(block);
    const n = paintSpectrumCanvas(canvas, row.spectrum);
    if (n) {
      const xs = row.spectrum.frequencies_bb_hz;
      note.textContent = `Frequency: ${mhz(Math.min(...xs))} … ${mhz(Math.max(...xs))} MHz baseband. Filled from ${n} FFT bins. Absolute RF UNKNOWN.`;
    } else {
      note.textContent = "No measured spectrum in this record.";
    }
  });
}

document.getElementById("btnLoop").onclick = async () => {
  const tx = document.getElementById("lbTx").value;
  const rx = document.getElementById("lbRx").value;
  if (!tx) { paintClaim("lbResult", "no TX device", true); return; }
  if (!rx) { paintClaim("lbResult", "no RX device", true); return; }
  if (tx === rx) { paintClaim("lbResult", "TX and RX are the same device", true); return; }
  setBusy("Loopback. Both boards boot, then the receiver captures. This can take a minute.");
  try {
    const row = await api("/api/loopback/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tx_port: tx, rx_port: rx, waveform: "tone" }),
    });
    paintLoop(row);
    await refreshEvidence();
  } catch (e) {
    paintClaim("lbResult", String(e), true);
  } finally {
    setBusy("");
  }
};
document.getElementById("btnLoopAbort").onclick = async () => {
  setBusy("Stopping the transmitter.");
  try {
    await api("/api/loopback/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  } catch (e) {
    paintClaim("lbResult", String(e), true);
  } finally {
    setBusy("");
  }
};
document.getElementById("btnEvidence").onclick = () => refreshEvidence();
document.getElementById("btnReconnect").onclick = async () => {
  if (!requireDevice()) return;
  const row = await api("/api/session/close", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(txPortBody()),
  });
  paintClaim("txResult", row.error || "Session closed. The next command boots the device.", Boolean(row.error));
  await refreshEvidence();
};

(async () => {
  try {
    await loadDevices();
    const n = document.getElementById("device").options.length - 1;
    document.getElementById("meta").textContent = n ? `${n} devices` : "no device";
    await loadBursts();
    await refreshViews();
    await loadCharacterization();
    await refreshEvidence();
  } catch (e) {
    document.getElementById("meta").textContent = "page error: " + e;
  }
})();
