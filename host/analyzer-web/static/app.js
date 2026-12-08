/* One ACQUIRE, one analysis. The view tabs only change how that capture is drawn. */

const RATES = { 6: 16e6, 1: 40e6, 0: 80e6 };

async function api(path, opts) {
  const r = await fetch(path, opts);
  const text = await r.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch (e) {
    throw new Error(text.slice(0, 180) || r.statusText);
  }
  if (!r.ok && body && body.error) throw new Error(body.error);
  if (!r.ok) throw new Error(text.slice(0, 180) || r.statusText);
  return body;
}

function mhz(hz) {
  const n = Number(hz) / 1e6;
  const sign = n > 0 ? "+" : "";
  return sign + n.toFixed(3);
}

function clearCanvas(c) {
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#0c1015";
  ctx.fillRect(0, 0, c.width, c.height);
  return ctx;
}

function plotSpectrum(ctx, spec) {
  const xs = spec.frequencies_bb_hz;
  const ys = spec.magnitude_dbfs;
  if (!xs || !xs.length || !ys || ys.length !== xs.length) return;
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const padL = 64, padR = 16, padT = 28, padB = 40;
  let xmin = xs[0], xmax = xs[0], ymin = ys[0], ymax = ys[0];
  for (let i = 1; i < xs.length; i++) {
    if (xs[i] < xmin) xmin = xs[i];
    if (xs[i] > xmax) xmax = xs[i];
    if (ys[i] < ymin) ymin = ys[i];
    if (ys[i] > ymax) ymax = ys[i];
  }
  if (spec.y_min != null) ymin = spec.y_min;
  if (spec.y_max != null) ymax = spec.y_max;
  const dx = xmax - xmin || 1, dy = ymax - ymin || 1;
  const xOf = (f) => padL + ((f - xmin) / dx) * (w - padL - padR);
  const yOf = (v) => h - padB - ((v - ymin) / dy) * (h - padT - padB);

  ctx.strokeStyle = "#2a3544";
  ctx.beginPath();
  ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB);
  ctx.stroke();
  ctx.fillStyle = "#8a9bb0";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "left";
  ctx.fillText("dB rel", 8, 14);
  ctx.fillText("baseband MHz", w / 2 - 36, h - 8);
  ctx.textAlign = "right";
  for (let g = 0; g <= 4; g++) {
    const v = ymax - (dy * g) / 4;
    const y = yOf(v);
    ctx.fillStyle = "#8a9bb0";
    ctx.fillText(v.toFixed(1), padL - 6, y + 3);
    if (spec.grid !== false && g > 0 && g < 4) {
      ctx.strokeStyle = "#1c2530";
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    }
  }
  ctx.textAlign = "left";
  [-spec.sample_rate_hz / 2, 0, spec.sample_rate_hz / 2].forEach((f) => {
    if (f < xmin || f > xmax) return;
    const x = xOf(f);
    ctx.strokeStyle = "#1c2530";
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillStyle = "#8a9bb0";
    ctx.fillText((f / 1e6).toFixed(3), x - 16, h - padB + 14);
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

  if (spec.hide_peak) return;
  (spec.overlays || []).forEach((ov) => {
    if (ov.kind !== "peak") return;
    if (ov.bb_start_hz < xmin || ov.bb_start_hz > xmax) return;
    const x = xOf(ov.bb_start_hz);
    ctx.strokeStyle = "#f05d5d";
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillStyle = "#f05d5d";
    ctx.fillText(mhz(ov.bb_start_hz) + " MHz", Math.min(x + 6, w - padR - 72), padT + 16);
  });
  return { ymin, ymax };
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
  ctx.fillStyle = "#8a9bb0";
  ctx.font = "12px sans-serif";
  ctx.fillText("I", w - pad - 4, h / 2 - 8);
  ctx.fillText("Q", w / 2 + 8, pad + 12);
  ctx.fillStyle = "#c4d4ff";
  xs.forEach((x, i) => {
    const px = w / 2 + (x / lim) * ((w - 2 * pad) / 2);
    const py = h / 2 - (ys[i] / lim) * ((h - 2 * pad) / 2);
    ctx.fillRect(px, py, 1.5, 1.5);
  });
}

function plotIq(ctx, ii, qq) {
  const w = ctx.canvas.width, h = ctx.canvas.height;
  const padL = 52, padR = 16, padT = 28, padB = 36;
  const n = Math.min(ii.length, qq.length);
  if (n < 2) return;
  let ymin = ii[0], ymax = ii[0];
  for (let i = 0; i < n; i++) {
    if (ii[i] < ymin) ymin = ii[i];
    if (qq[i] < ymin) ymin = qq[i];
    if (ii[i] > ymax) ymax = ii[i];
    if (qq[i] > ymax) ymax = qq[i];
  }
  if (ymin > 0) ymin = 0;
  if (ymax < 0) ymax = 0;
  const dy = ymax - ymin || 1;
  const xOf = (i) => padL + (i / (n - 1)) * (w - padL - padR);
  const yOf = (v) => h - padB - ((v - ymin) / dy) * (h - padT - padB);
  ctx.strokeStyle = "#2a3544";
  ctx.beginPath();
  ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB);
  ctx.stroke();
  const zero = yOf(0);
  ctx.strokeStyle = "#1c2530";
  ctx.beginPath(); ctx.moveTo(padL, zero); ctx.lineTo(w - padR, zero); ctx.stroke();
  ctx.fillStyle = "#8a9bb0";
  ctx.font = "11px sans-serif";
  ctx.fillText("counts", 8, 14);
  ctx.fillText("sample", w / 2 - 18, h - 8);
  const draw = (series, color) => {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.15;
    for (let i = 0; i < n; i++) {
      const x = xOf(i), y = yOf(series[i]);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
  };
  draw(qq, "#f05d5d");
  draw(ii, "#3d9cf0");
  ctx.fillStyle = "#3d9cf0";
  ctx.fillText("I", padL + 8, padT + 14);
  ctx.fillStyle = "#f05d5d";
  ctx.fillText("Q", padL + 24, padT + 14);
}

const IO_LINES = {
  rxDevice: "rxIo",
  txDevice: "txIo",
  lbTx: "lbTxIo",
  lbRx: "lbRxIo",
};
const deviceChecks = new Map();
let expectedFw = "";
let mixDown = null;

function selectedTune() {
  const mhz = Number(document.getElementById("rxChannel").value) || 2412;
  return { mhz, channel: 1 + (mhz - 2412) / 5 };
}

function paintMix() {
  const tune = selectedTune();
  const shown = lastAcquire && lastAcquire.downconversion;
  document.getElementById("tuneRead").textContent =
    `Wi-Fi CH${tune.channel} · ${tune.mhz} MHz label. Absolute RF UNKNOWN.`;
  const bar = document.getElementById("chMix");
  if (shown && Number(shown.command_label_mhz) !== tune.mhz) {
    bar.textContent = `TUNE CH${tune.channel} · capture CH${shown.wifi_channel}`;
  } else {
    bar.textContent = `CH${tune.channel} · ${tune.mhz} MHz label`;
  }
  const same = !shown || Number(shown.command_label_mhz) === tune.mhz;
  document.getElementById("mixDown").textContent = same
    ? `Selected tune is Wi-Fi CH${tune.channel}, ${tune.mhz} MHz label. View center is baseband. Absolute RF UNKNOWN.`
    : `Selected tune is Wi-Fi CH${tune.channel}, ${tune.mhz} MHz label. The capture on screen used ${shown.command_label_mhz} MHz. Press ACQUIRE. Absolute RF UNKNOWN.`;
}

function fillDeviceSelect(sel, devices, prefer) {
  const current = sel.value;
  sel.innerHTML = '<option value="">choose</option>';
  devices.forEach((d) => {
    const opt = document.createElement("option");
    opt.value = d.port;
    opt.textContent = "ESP " + d.usb_serial;
    opt.dataset.name = d.name;
    opt.dataset.usb = d.usb_serial;
    sel.appendChild(opt);
  });
  const keep = current && [...sel.options].some((opt) => opt.value === current);
  if (keep) sel.value = current;
  else if (prefer) {
    const hit = [...sel.options].find((opt) => opt.dataset.name === prefer);
    if (hit) sel.value = hit.value;
  }
}

function selectedUsb(sel) {
  const opt = sel.selectedOptions[0];
  return opt && opt.dataset.usb ? opt.dataset.usb : "—";
}

function ioTargets(port) {
  return Object.entries(IO_LINES)
    .filter(([sel]) => document.getElementById(sel).value === port)
    .map(([, line]) => line);
}

function noteIo(ids, text, kind) {
  ids.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = text;
    el.className = "io" + (kind ? " " + kind : "");
  });
}

function paintFirmware() {
  const listed = [...document.getElementById("rxDevice").options].some((opt) => opt.value);
  Object.entries(IO_LINES).forEach(([sel, line]) => {
    const port = document.getElementById(sel).value;
    const row = deviceChecks.get(port);
    if (!port) noteIo([line], listed ? "USB —" : "no USB device", listed ? "" : "bad");
    else if (!row) noteIo([line], "FW not read", "");
    else if (!row.replied) noteIo([line], "USB · no reply", "bad");
    else if (row.match) noteIo([line], `USB · FW ${row.firmware}`, "ok");
    else noteIo([line], `USB · FW ${row.firmware} · expected ${row.expected_firmware}`, "bad");
  });
  const ch = document.getElementById("chFw");
  const hit = deviceChecks.get(document.getElementById("rxDevice").value);
  if (!hit) {
    ch.textContent = expectedFw ? `FW expected ${expectedFw}` : "FW —";
    ch.className = "";
  } else if (!hit.replied) {
    ch.textContent = "FW no reply";
    ch.className = "bad";
  } else {
    ch.textContent = `FW ${hit.firmware}`;
    ch.className = hit.match ? "ok" : "bad";
  }
}

async function probeDevice(port) {
  noteIo(ioTargets(port), "opening · the board restarts", "wait");
  try {
    const row = await api("/api/device/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port }),
    });
    deviceChecks.set(port, row);
  } catch (e) {
    const sel = Object.keys(IO_LINES)
      .map((id) => document.getElementById(id))
      .find((el) => el && el.value === port);
    const usb = sel && sel.selectedOptions[0] ? sel.selectedOptions[0].dataset.usb : port;
    deviceChecks.set(port, {
      usb_serial: usb || port,
      replied: false,
      match: false,
      firmware: null,
      expected_firmware: expectedFw,
    });
  }
  paintFirmware();
}

function setRun(name) {
  const el = document.getElementById("runState");
  el.textContent = name;
  el.className = "state " + name;
}

function rateHz() {
  return RATES[document.getElementById("rxRate").value] || 16e6;
}

function sweepMode() {
  const el = document.querySelector('input[name="sweep"]:checked');
  return el ? el.value : "single";
}

function updateChannel() {
  const fs = rateHz();
  const points = Number(document.getElementById("rxPoints").value) || 16380;
  const center = Number(document.getElementById("viewCenter").value) || 0;
  const span = Number(document.getElementById("viewSpan").value) || fs / 1e6;
  const half = span / 2;
  document.getElementById("chDevice").textContent = "RX " + selectedUsb(document.getElementById("rxDevice"));
  paintFirmware();
  document.getElementById("chRate").textContent = (fs / 1e6) + " MS/s";
  document.getElementById("chPoints").textContent = points + " samples";
  document.getElementById("chView").textContent = `View ${center.toFixed(3)} MHz · Span ${span.toFixed(3)} MHz`;
  document.getElementById("chSweep").textContent = sweepMode() === "continuous" ? "CONTINUOUS" : "SINGLE";
  document.getElementById("viewLimits").textContent =
    `Start ${mhz((center - half) * 1e6)} MHz · Stop ${mhz((center + half) * 1e6)} MHz. Baseband window of this capture. Not an RF carrier.`;
  const ms = points / fs * 1e3;
  const averageNote = traceMode() === "average" && averageCount() > 1
    ? ` Single Average takes ${averageCount()} captures.`
    : "";
  document.getElementById("acqTime").textContent =
    `Time ${ms.toFixed(3)} ms per CAP16 window.${averageNote} Continuous keeps acquiring until STOP.`;
  paintMix();
}

let lastAcquire = null;
let continuous = false;
let currentView = "spectrum";
let traceCleared = false;

function traceMode() {
  return document.getElementById("traceMode").value || "normal";
}

function averageCount() {
  return Number(document.getElementById("traceAverages").value) || 8;
}

function syncTraceControls() {
  document.getElementById("traceAverages").disabled = traceMode() !== "average";
}

function traceLabel(trace) {
  if (traceCleared && (!trace || trace.cleared)) return "CLEARED";
  if (!trace) return "NORMAL";
  if (trace.mode === "average") return `AVERAGE ${trace.count} / ${trace.target}`;
  if (trace.mode === "max_hold") return `MAX HOLD ${trace.count}`;
  if (trace.mode === "min_hold") return `MIN HOLD ${trace.count}`;
  return "NORMAL";
}

function paintTrace(row) {
  const trace = row && row.trace;
  const label = traceLabel(traceCleared ? null : trace);
  document.getElementById("chTrace").textContent = label;
  const hint = document.getElementById("traceStatus");
  if (traceCleared) {
    hint.textContent = "Trace cleared. The next capture starts a new trace. Constellation and I/Q stay the last capture.";
    return;
  }
  const reset = trace && trace.axis_reset ? " Trace reset because the FFT axis changed." : "";
  const vbw = document.getElementById("vbw").value || "off";
  hint.textContent =
    `${label}. VBW ${vbw}. Average is the mean of linear FFT power, then dB. VBW only smooths the drawing. Constellation and I/Q stay the last capture.${reset}`;
}

const VIEW_CANVAS = {
  spectrum: "cSpectrum",
  constellation: "cConst",
  iq: "cIq",
  "i-spectrum": "cISpec",
  "q-spectrum": "cQSpec",
};

function hidePlots() {
  Object.values(VIEW_CANVAS).forEach((id) => {
    document.getElementById(id).hidden = true;
  });
  document.getElementById("viewSummary").hidden = true;
}

function showPlot(name) {
  hidePlots();
  document.getElementById("noCapture").hidden = true;
  if (name === "summary") {
    document.getElementById("viewSummary").hidden = false;
    return null;
  }
  const canvas = document.getElementById(VIEW_CANVAS[name]);
  canvas.hidden = false;
  return canvas;
}

const VBW_BINS = { off: 1, low: 3, medium: 7, high: 15 };

function smoothDb(values, level) {
  const width = VBW_BINS[level] || 1;
  if (width <= 1) return values.slice();
  const half = Math.floor(width / 2);
  const out = new Array(values.length);
  for (let i = 0; i < values.length; i += 1) {
    const start = Math.max(0, i - half);
    const stop = Math.min(values.length, i + half + 1);
    let sum = 0;
    for (let k = start; k < stop; k += 1) sum += values[k];
    out[i] = sum / (stop - start);
  }
  return out;
}

function displayedSpectrum(spec) {
  const level = document.getElementById("vbw").value || "off";
  const db = smoothDb(spec.magnitude_dbfs, level);
  let bestI = -1;
  let best = -Infinity;
  db.forEach((mag, index) => {
    if (Math.abs(spec.frequencies_bb_hz[index]) < 200000) return;
    if (mag > best) {
      best = mag;
      bestI = index;
    }
  });
  const peakHz = bestI >= 0 ? spec.frequencies_bb_hz[bestI] : spec.peak_bb_hz;
  const nfft = spec.fft_size || db.length;
  return {
    ...spec,
    magnitude_dbfs: db,
    peak_bb_hz: peakHz,
    peak_dbfs: bestI >= 0 ? best : spec.peak_dbfs,
    peak_bin: bestI >= 0 ? (bestI + Math.floor(nfft / 2)) % nfft : spec.peak_bin,
    overlays: [{ kind: "peak", bb_start_hz: peakHz, bb_stop_hz: peakHz }],
    vbw: level,
    vbw_bins: VBW_BINS[level] || 1,
  };
}

function viewedSpectrum(row) {
  const spec = row.spectrum;
  const center = (Number(document.getElementById("viewCenter").value) || 0) * 1e6;
  let span = (Number(document.getElementById("viewSpan").value) || 0) * 1e6;
  const fs = spec.sample_rate_hz;
  if (span > fs) span = fs;
  if (span < spec.frequency_resolution_hz * 4) span = spec.frequency_resolution_hz * 4;
  const lo = center - span / 2;
  const hi = center + span / 2;
  const xs = [];
  const ys = [];
  spec.frequencies_bb_hz.forEach((f, i) => {
    if (f >= lo && f <= hi) {
      xs.push(f);
      ys.push(spec.magnitude_dbfs[i]);
    }
  });
  const view = {
    ...spec,
    frequencies_bb_hz: xs,
    magnitude_dbfs: ys,
    grid: document.getElementById("showGrid").checked,
    hide_peak: !document.getElementById("showPeak").checked,
  };
  if (document.getElementById("ampScale").value === "peak" && spec.peak_dbfs != null) {
    view.y_max = spec.peak_dbfs + 3;
    view.y_min = spec.peak_dbfs - 60;
  }
  return view;
}

function componentPlot(spec) {
  return {
    spectrum: {
      frequencies_bb_hz: spec.frequencies_bb_hz,
      magnitude_dbfs: spec.magnitude_dbfs,
      sample_rate_hz: spec.sample_rate_hz,
      frequency_resolution_hz: spec.frequency_resolution_hz,
      fft_size: spec.fft_size,
      peak_dbfs: spec.peak_relative_db,
      overlays: [{ kind: "peak", bb_start_hz: spec.peak_bb_hz, bb_stop_hz: spec.peak_bb_hz }],
    },
  };
}

function paintSummary(analysis) {
  document.getElementById("summaryNote").textContent =
    "No EVM, MER, phase error, or power figure is calculated. Each line is why that figure is absent.";
  const table = document.getElementById("summaryTable");
  table.replaceChildren();
  (analysis.vsa || []).forEach((metric) => {
    const tr = document.createElement("tr");
    const name = document.createElement("td");
    const status = document.createElement("td");
    name.textContent = metric.name;
    status.textContent = metric.status;
    status.title = metric.because || "";
    tr.append(name, status);
    table.append(tr);
  });
}

function paintAcquire(row) {
  const host = document.getElementById("mode-spectrum");
  if (!row || row.state !== "COMPLETE" || !row.analysis) {
    hidePlots();
    document.getElementById("noCapture").hidden = false;
    host.dataset.captureId = "";
    host.dataset.view = currentView;
    document.getElementById("chCrc").textContent = "CRC —";
    document.getElementById("peakRead").textContent = "Peak —";
    document.getElementById("yScale").textContent = "Y —";
    document.getElementById("specAxis").textContent = "Frequency axis is baseband. Absolute RF is UNKNOWN.";
    return;
  }
  const analysis = row.analysis;
  const rx = row.rx || {};
  const m = row.measurement || {};
  host.dataset.captureId = analysis.capture_id || "";
  host.dataset.view = currentView;
  document.getElementById("chCrc").textContent = rx.crc === "OK" ? "CRC OK" : "CRC —";
  document.getElementById("chPoints").textContent = (rx.sample_count || analysis.sample_count || "—") + " samples";
  document.getElementById("chRate").textContent = rx.fs_hz ? (rx.fs_hz / 1e6) + " MS/s" : "—";
  document.getElementById("chDevice").textContent = "RX " + (rx.usb_serial || selectedUsb(document.getElementById("rxDevice")));
  if (row.downconversion) {
    mixDown = row.downconversion;
    paintMix();
  }
  paintTrace(row);
  const capturePeak = row.capture_peak || analysis.peak || {};
  const tracePeak = `${m.peak_bb_hz} Hz · bin ${m.peak_bin}`;
  const captureLine = `Capture peak ${capturePeak.peak_bb_hz} Hz · bin ${capturePeak.peak_bin} · ${rx.sample_count} samples · ${rx.fs_hz / 1e6} MS/s · CRC ${rx.crc} · ${analysis.capture_id}`;
  document.getElementById("peakRead").textContent = `Trace peak ${tracePeak} · ${captureLine}`;
  const same = `Capture ${analysis.capture_id}. Same samples. No new capture.`;
  if (currentView === "constellation") {
    const canvas = showPlot("constellation");
    const iq = analysis.constellation || {};
    plotScatter(clearCanvas(canvas), iq.i || [], iq.q || []);
    document.getElementById("yScale").textContent = "I/Q counts";
    document.getElementById("peakRead").textContent = captureLine;
    document.getElementById("specAxis").textContent =
      `I/Q Scatter / Constellation. ${same} The spectrum trace does not change this view. No modulation is identified. Absolute RF UNKNOWN.`;
    return;
  }
  if (currentView === "iq") {
    const canvas = showPlot("iq");
    const iq = analysis.iq || {};
    plotIq(clearCanvas(canvas), iq.i || [], iq.q || []);
    const stats = analysis.iq_statistics || {};
    document.getElementById("yScale").textContent = "counts";
    document.getElementById("peakRead").textContent = captureLine;
    document.getElementById("specAxis").textContent =
      `I and Q versus sample. ${same} The spectrum trace does not change this view. I mean ${Number(stats.i_mean).toFixed(2)}, Q mean ${Number(stats.q_mean).toFixed(2)}, clips ${stats.clip_count}. Sample statistics, not dBm.`;
    return;
  }
  if (currentView === "summary") {
    showPlot("summary");
    paintSummary(analysis);
    document.getElementById("yScale").textContent = "not measured";
    document.getElementById("specAxis").textContent =
      `${same} Result summary has no measured EVM, MER, or power.`;
    return;
  }
  const component = currentView === "i-spectrum" ? analysis.i_spectrum : currentView === "q-spectrum" ? analysis.q_spectrum : null;
  if (component && component.status !== "AVAILABLE_NOW") {
    const canvas = showPlot(currentView);
    const ctx = clearCanvas(canvas);
    ctx.fillStyle = "#8a9bb0";
    ctx.font = "16px sans-serif";
    ctx.fillText(component.status || "NOT_AVAILABLE", 48, 80);
    document.getElementById("yScale").textContent = "Y —";
    document.getElementById("specAxis").textContent = component.note || "This spectrum is not available for the capture.";
    return;
  }
  const shown = component ? null : displayedSpectrum(row.spectrum);
  const source = component ? componentPlot(component) : { spectrum: shown };
  const spec = viewedSpectrum(source);
  const canvas = showPlot(currentView === "spectrum" ? "spectrum" : currentView);
  const ctx = clearCanvas(canvas);
  const n = spec.frequencies_bb_hz.length;
  if (!n) {
    document.getElementById("yScale").textContent = "Y —";
    document.getElementById("specAxis").textContent = "This view center and span sit outside the capture. Absolute RF is UNKNOWN.";
    return;
  }
  const scale = plotSpectrum(ctx, spec) || {};
  const lo = spec.frequencies_bb_hz[0];
  const hi = spec.frequencies_bb_hz[n - 1];
  document.getElementById("yScale").textContent =
    scale.ymax == null ? "Y —" : `Y ${scale.ymax.toFixed(1)} … ${scale.ymin.toFixed(1)} dB rel`;
  const kind = currentView === "i-spectrum" ? "I Spectrum" : currentView === "q-spectrum" ? "Q Spectrum" : "Spectrum";
  if (shown) {
    document.getElementById("peakRead").textContent =
      `Trace peak ${shown.peak_bb_hz} Hz · bin ${shown.peak_bin} · VBW ${shown.vbw} · ${captureLine}`;
  }
  if (component && component.peak_bb_hz != null) {
    document.getElementById("peakRead").textContent =
      `${kind} peak ${component.peak_bb_hz} Hz · bin ${component.peak_bin} · ${captureLine}`;
  }
  document.getElementById("specAxis").textContent =
    `${kind} ${mhz(lo)} … ${mhz(hi)} MHz baseband · ${n} bins shown · ${spec.fft_size || m.fft_size} FFT · Δf ${spec.frequency_resolution_hz || m.frequency_resolution_hz} Hz. ${traceLabel(row.trace)}. ${shown ? `VBW ${shown.vbw} (${shown.vbw_bins} bin). ` : ""}${same} Y is relative dB of the visible curve, not dBm. Absolute RF UNKNOWN.`;
}

function setView(name) {
  if (!name || name === "symbols") return;
  currentView = name;
  document.querySelectorAll(".viewtab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === name);
  });
  const more = name === "i-spectrum" || name === "q-spectrum" || name === "summary";
  document.getElementById("btnMore").classList.toggle("active", more);
  document.getElementById("moreMenu").hidden = true;
  document.getElementById("btnMore").setAttribute("aria-expanded", "false");
  paintAcquire(lastAcquire);
}

async function acquireOnce() {
  const port = document.getElementById("rxDevice").value;
  if (!port) throw new Error("choose an RX device");
  const points = Math.max(256, Math.min(16380, Number(document.getElementById("rxPoints").value) || 16380));
  document.getElementById("rxPoints").value = String(points);
  const row = await api("/api/spectrum/acquire", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      port,
      samples: points,
      rate_code: Number(document.getElementById("rxRate").value),
      trace_mode: traceMode(),
      averages: averageCount(),
      label_mhz: selectedTune().mhz,
    }),
  });
  traceCleared = false;
  lastAcquire = row;
  paintAcquire(row);
  return row;
}

document.getElementById("btnAcquire").onclick = async () => {
  const btn = document.getElementById("btnAcquire");
  if (continuous) {
    continuous = false;
    btn.textContent = "ACQUIRE";
    btn.classList.remove("stop");
    return;
  }
  if (sweepMode() === "continuous") {
    continuous = true;
    document.getElementById("rxChannel").disabled = true;
    btn.textContent = "STOP";
    btn.classList.add("stop");
    setRun("ACQUIRING");
    while (continuous) {
      try {
        await acquireOnce();
      } catch (e) {
        continuous = false;
        setRun("ERROR");
        document.getElementById("specAxis").textContent = String(e);
        break;
      }
    }
    btn.textContent = "ACQUIRE";
    btn.classList.remove("stop");
    document.getElementById("rxChannel").disabled = false;
    if (document.getElementById("runState").textContent !== "ERROR") setRun("READY");
    return;
  }
  btn.disabled = true;
  document.getElementById("rxChannel").disabled = true;
  setRun("ACQUIRING");
  try {
    if (traceMode() === "average" && averageCount() > 1) {
      const goal = averageCount();
      await api("/api/trace/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      for (let step = 0; step < goal; step += 1) {
        btn.textContent = `ACQUIRE ${step + 1}/${goal}`;
        await acquireOnce();
      }
    } else {
      await acquireOnce();
    }
    setRun("COMPLETE");
  } catch (e) {
    setRun("ERROR");
    document.getElementById("specAxis").textContent = String(e);
  } finally {
    btn.textContent = "ACQUIRE";
    btn.disabled = false;
    document.getElementById("rxChannel").disabled = false;
  }
};

["viewCenter", "viewSpan", "showGrid", "showPeak", "ampScale"].forEach((id) => {
  document.getElementById(id).addEventListener("input", () => {
    updateChannel();
    if (lastAcquire) paintAcquire(lastAcquire);
  });
  document.getElementById(id).addEventListener("change", () => {
    updateChannel();
    if (lastAcquire) paintAcquire(lastAcquire);
  });
});
document.getElementById("rxRate").addEventListener("change", () => {
  document.getElementById("viewSpan").value = String(rateHz() / 1e6);
  document.getElementById("viewCenter").value = "0";
  updateChannel();
  if (lastAcquire) paintAcquire(lastAcquire);
});
document.getElementById("rxPoints").addEventListener("input", updateChannel);
document.getElementById("rxDevice").addEventListener("change", updateChannel);
document.querySelectorAll('input[name="sweep"]').forEach((el) => el.addEventListener("change", updateChannel));
document.getElementById("traceMode").addEventListener("change", () => {
  syncTraceControls();
  updateChannel();
});
document.getElementById("traceAverages").addEventListener("change", updateChannel);
document.getElementById("vbw").addEventListener("change", () => {
  if (lastAcquire) paintAcquire(lastAcquire);
});
document.getElementById("rxChannel").addEventListener("change", async () => {
  paintMix();
  updateChannel();
  try {
    await api("/api/trace/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    traceCleared = true;
    paintTrace(null);
    if (lastAcquire) {
      document.getElementById("specAxis").textContent =
        "Trace cleared. The capture on screen is the previous tune. Press ACQUIRE for the selected channel. Absolute RF UNKNOWN.";
    }
  } catch (e) {
    document.getElementById("traceStatus").textContent = String(e);
  }
});
document.getElementById("btnClearTrace").onclick = async () => {
  const btn = document.getElementById("btnClearTrace");
  btn.disabled = true;
  try {
    await api("/api/trace/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    traceCleared = true;
    paintTrace(null);
  } catch (e) {
    document.getElementById("traceStatus").textContent = String(e);
  } finally {
    btn.disabled = false;
  }
};

document.getElementById("btnMore").addEventListener("click", (event) => {
  event.stopPropagation();
  const menu = document.getElementById("moreMenu");
  menu.hidden = !menu.hidden;
  document.getElementById("btnMore").setAttribute("aria-expanded", String(!menu.hidden));
});
document.getElementById("moreMenu").addEventListener("click", (event) => event.stopPropagation());
document.querySelectorAll(".viewtab").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});
document.addEventListener("click", () => {
  const menu = document.getElementById("moreMenu");
  if (!menu.hidden) {
    menu.hidden = true;
    document.getElementById("btnMore").setAttribute("aria-expanded", "false");
  }
});

let transmitting = false;

function syncWifiPolicy(source) {
  const tx = document.getElementById("wifiFreeTx");
  const lb = document.getElementById("wifiFreeLb");
  const on = source.checked;
  tx.checked = on;
  lb.checked = on;
}

document.getElementById("wifiFreeTx").addEventListener("change", () => syncWifiPolicy(document.getElementById("wifiFreeTx")));
document.getElementById("wifiFreeLb").addEventListener("change", () => syncWifiPolicy(document.getElementById("wifiFreeLb")));

function setTx(name, detail) {
  const el = document.getElementById("txState");
  el.textContent = name;
  el.className = "txstate " + name;
  document.getElementById("txDetail").textContent = detail || "";
  if (document.getElementById("mode-generator").classList.contains("active")) setRun(name === "STOPPED" ? "READY" : name);
}

document.getElementById("txWave").addEventListener("change", () => {
  const file = document.getElementById("txWave").value === "file";
  document.getElementById("txFileLabel").hidden = !file;
  document.getElementById("txFreq").disabled = file;
});

async function iq10FileB64() {
  const file = document.getElementById("txFile").files && document.getElementById("txFile").files[0];
  if (!file) throw new Error("choose an IQ10 file");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 4096) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 4096));
  }
  return btoa(binary);
}

document.getElementById("btnTransmit").onclick = async () => {
  const btn = document.getElementById("btnTransmit");
  const port = document.getElementById("txDevice").value;
  if (transmitting) {
    btn.disabled = true;
    try {
      const row = await api("/api/tx/stop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ port }),
      });
      if (String(row.last || "").startsWith("ERR")) throw new Error(row.last);
      const restored = await api("/api/tx/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ port }),
      });
      if (!String(restored.last || "").includes("wifi=up")) {
        throw new Error(restored.last || restored.error || "restore");
      }
      transmitting = false;
      btn.textContent = "TRANSMIT";
      btn.classList.remove("stop");
      setTx("STOPPED", restored.last || "");
    } catch (e) {
      setTx("ERROR", String(e));
    } finally {
      btn.disabled = false;
    }
    return;
  }
  if (!port) { setTx("ERROR", "choose a device"); return; }
  if (!document.getElementById("wifiFreeTx").checked) {
    setTx("ERROR", "IQ playback on this image needs the Wi-Fi release. The station stays up.");
    return;
  }
  btn.disabled = true;
  setTx("READY", "Loading the block.");
  try {
    const cfg = await api("/api/tx/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port, channel: Number(document.getElementById("txChannel").value), rate_msps: 40 }),
    });
    if (cfg.ok === false || String(cfg.last || "").startsWith("ERR")) throw new Error(cfg.last || cfg.error || "config");
    const wave = document.getElementById("txWave").value;
    const loadBody = { port, waveform: wave, samples: Number(document.getElementById("txSamples").value), amplitude: Number(document.getElementById("txAmp").value) };
    if (wave === "tone") loadBody.tone_hz = Math.round(Number(document.getElementById("txFreq").value) * 1e6);
    else loadBody.iq10_b64 = await iq10FileB64();
    const loaded = await api("/api/tx/load", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(loadBody),
    });
    if (loaded.ok === false || String(loaded.last || "").startsWith("ERR")) throw new Error(loaded.last || loaded.error || "load");
    const released = await api("/api/tx/release", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port, wifi_free: true }),
    });
    if (String(released.last || "").startsWith("ERR")) throw new Error(released.last);
    const started = await api("/api/tx/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port }),
    });
    if (!String(started.last || "").startsWith("STARTED")) throw new Error(started.last || started.error || "start");
    transmitting = true;
    btn.textContent = "STOP TRANSMISSION";
    btn.classList.add("stop");
    setTx("TRANSMITTING", `Repeating the loaded block until STOP. ${document.getElementById("txTune").textContent}`);
  } catch (e) {
    transmitting = false;
    btn.textContent = "TRANSMIT";
    btn.classList.remove("stop");
    setTx("ERROR", String(e));
  } finally {
    btn.disabled = false;
  }
};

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
  return [
    `direction: ${tx.usb_serial && rx.usb_serial ? tx.usb_serial + " TX → " + rx.usb_serial + " RX" : (row.direction || "—")}`,
    `verdict: ${row.verdict || "FAIL"}`,
    "",
    "TX",
    `usb: ${tx.usb_serial || "—"}`,
    `rate: ${msps(tx.fs_hz)}`,
    `waveform: ${tx.waveform || "IQ10 tone"}`,
    `samples: ${tx.sample_count ?? "—"}`,
    `amplitude: ${tx.amplitude_counts ?? "—"}`,
    `radio restore: ${tx.radio_restore || "—"}`,
    `station http: ${tx.http_status ?? "—"}`,
    "",
    "RX",
    `usb: ${rx.usb_serial || "—"}`,
    "capture: CAP16",
    `samples: ${rx.sample_count ?? "—"}`,
    `Fs: ${msps(rx.fs_hz)}`,
    `CRC: ${crc}`,
    "",
    "MEASUREMENT",
    `peak: ${m.peak_bb_hz == null ? "—" : m.peak_bb_hz + " Hz"}`,
    `peak bin: ${m.peak_bin ?? "—"}`,
    `FFT: ${m.fft_size ? m.fft_size + " " + (m.window || "hann") + ", " + m.frequency_resolution_hz + " Hz" : "—"}`,
    `absolute RF: ${lim.absolute_rf || "UNKNOWN"}`,
    `power: ${lim.power_dbm || "UNKNOWN"}`,
    `EIRP: ${lim.eirp || "UNKNOWN"}`,
    `PHY: ${lim.phy || "NOT_PROVEN"}`,
  ].join("\n");
}

function paintLoop(row) {
  const bad = row.verdict !== "PASS";
  const box = document.getElementById("lbResult");
  const tx = row.tx || {};
  const rx = row.rx || {};
  const via = tx.usb_serial && rx.usb_serial ? `${tx.usb_serial} → ${rx.usb_serial}` : (row.direction || "—");
  box.textContent = `${via}  ${row.verdict || "FAIL"}${row.error ? "  " + row.error : ""}`;
  box.className = bad ? "claim bad" : "claim";
  document.getElementById("lbMeasure").textContent = measureText(row);
  const spec = row.spectrum;
  const canvas = document.getElementById("cLoopSpec");
  const ctx = clearCanvas(canvas);
  const xs = spec && spec.frequencies_bb_hz;
  if (xs && xs.length) {
    plotSpectrum(ctx, spec);
    document.getElementById("lbAxis").textContent =
      `Frequency ${mhz(Math.min(...xs))} … ${mhz(Math.max(...xs))} MHz baseband. Absolute RF UNKNOWN.`;
    document.getElementById("lbPlotState").textContent = `Filled from ${xs.length} FFT bins of the CAP16 capture.`;
  } else {
    document.getElementById("lbAxis").textContent = "Frequency axis is baseband. Absolute RF is UNKNOWN.";
    document.getElementById("lbPlotState").textContent = "Spectrum not filled.";
  }
}

document.getElementById("btnLoop").onclick = async () => {
  const tx = document.getElementById("lbTx").value;
  const rx = document.getElementById("lbRx").value;
  const btn = document.getElementById("btnLoop");
  if (!tx || !rx) { paintLoop({ verdict: "FAIL", error: "choose both devices", limits: {} }); return; }
  if (tx === rx) { paintLoop({ verdict: "FAIL", error: "TX and RX are the same device", limits: {} }); return; }
  if (!document.getElementById("wifiFreeLb").checked) {
    paintLoop({ verdict: "FAIL", error: "IQ playback needs the Wi-Fi release. The station stays up.", limits: {} });
    return;
  }
  btn.disabled = true;
  setRun("ACQUIRING");
  try {
    const row = await api("/api/loopback/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tx_port: tx, rx_port: rx, waveform: "tone", wifi_free: true }),
    });
    paintLoop(row);
    setRun(row.verdict === "PASS" ? "COMPLETE" : "ERROR");
    await refreshEvidence();
  } catch (e) {
    paintLoop({ verdict: "FAIL", error: String(e), limits: {} });
    setRun("ERROR");
  } finally {
    btn.disabled = false;
  }
};

async function refreshEvidence() {
  const ev = await api("/api/evidence");
  const id = ev.identity || {};
  const cap = ev.last_capture || {};
  const lim = ev.limits || {};
  document.getElementById("evidenceBox").textContent = [
    `usb serial      ${id.usb_serial || "—"}`,
    `firmware        ${id.firmware || "not reported"}`,
    `image SHA       ${id.image_sha256 || "not reported by the device"}`,
    `MAC             ${id.mac || "not reported by serial status"}`,
    `IP              ${id.ip || "not reported"}  (banner only, commands use USB)`,
    `mDNS            ${id.mdns || "not reported"}`,
    `transport       ${id.port || "—"}`,
    `capture         ${cap.capture_id || "—"}`,
    `samples         ${cap.sample_count ?? "—"}`,
    `sample rate Hz  ${cap.sample_rate_hz ?? "—"}`,
    `command label   ${cap.rf_label_mhz ?? "—"} MHz`,
    `capture CRC     ${cap.payload_crc32 || "—"}`,
    `absolute RF     ${lim.absolute_rf || "UNKNOWN"}`,
    `power           ${lim.power_dbm || "UNKNOWN"}`,
    `EIRP            ${lim.eirp || "UNKNOWN"}`,
    `PHY             ${lim.phy || "NOT_PROVEN"}`,
  ].join("\n");
  const host = document.getElementById("evSpectra");
  host.innerHTML = "";
  (ev.loopbacks || []).forEach((row) => {
    const title = document.createElement("h3");
    const tx = row.tx || {};
    const rx = row.rx || {};
    title.textContent = tx.usb_serial && rx.usb_serial
      ? `${tx.usb_serial} TX → ${rx.usb_serial} RX`
      : (row.direction || "Loopback");
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 280;
    const pre = document.createElement("pre");
    pre.className = "claim";
    pre.textContent = measureText(row);
    host.append(title, canvas, pre);
    const xs = row.spectrum && row.spectrum.frequencies_bb_hz;
    if (xs && xs.length) plotSpectrum(clearCanvas(canvas), row.spectrum);
  });
}

document.getElementById("btnDiag").onclick = async () => {
  document.getElementById("diag").hidden = false;
  try { await refreshEvidence(); } catch (e) {
    document.getElementById("evidenceBox").textContent = String(e);
  }
};
document.getElementById("btnDiagClose").onclick = () => {
  document.getElementById("diag").hidden = true;
};

document.querySelectorAll(".modebtn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".modebtn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".mode").forEach((m) => m.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("mode-" + btn.dataset.mode).classList.add("active");
    if (btn.dataset.mode === "generator") setRun(transmitting ? "TRANSMITTING" : "READY");
    else if (btn.dataset.mode === "spectrum" && !continuous) setRun(lastAcquire ? "COMPLETE" : "READY");
  });
});

async function loadDevices() {
  const data = await api("/api/devices");
  expectedFw = data.expected_firmware || "";
  if (data.downconversion) {
    mixDown = data.downconversion;
    paintMix();
  }
  const devices = data.devices || [];
  fillDeviceSelect(document.getElementById("rxDevice"), devices, ".88");
  fillDeviceSelect(document.getElementById("txDevice"), devices, ".89");
  fillDeviceSelect(document.getElementById("lbTx"), devices, ".89");
  fillDeviceSelect(document.getElementById("lbRx"), devices, ".88");
  updateChannel();
  return devices;
}

function bindRead(buttonId, selectId) {
  document.getElementById(buttonId).onclick = async () => {
    const btn = document.getElementById(buttonId);
    btn.disabled = true;
    try {
      await loadDevices();
      const port = document.getElementById(selectId).value;
      if (!port) return;
      await probeDevice(port);
    } catch (e) {
      noteIo([IO_LINES[selectId]], String(e.message || e), "bad");
    } finally {
      btn.disabled = false;
    }
  };
}

["rxDevice", "txDevice", "lbTx", "lbRx"].forEach((id) => {
  document.getElementById(id).addEventListener("change", updateChannel);
});
function nominalTxMhz(channel) {
  return 2412 + 5 * (Number(channel) - 1);
}

function paintTxTune(fromFirmware) {
  const channel = Number(document.getElementById("txChannel").value);
  const prefix = fromFirmware ? "Firmware reports" : "Channel label";
  document.getElementById("txTune").textContent =
    `${prefix} CH${channel} · ${nominalTxMhz(channel)} MHz label. RF carrier UNKNOWN.`;
}

function paintTxPlayback() {
  const words = document.getElementById("txSamples").value;
  const amp = document.getElementById("txAmp").value;
  const tone = document.getElementById("txWave").value === "file"
    ? "loaded file"
    : `${document.getElementById("txFreq").value} MHz inside the IQ words`;
  document.getElementById("txPlayback").textContent =
    `Loaded IQ block · ${words} IQ10 words · ${tone} · continuous repeat until STOP · amplitude ${amp} counts.`;
}

bindRead("btnRxRead", "rxDevice");
bindRead("btnLbTxRead", "lbTx");
bindRead("btnLbRxRead", "lbRx");
document.getElementById("btnTxRead").onclick = async () => {
  const btn = document.getElementById("btnTxRead");
  btn.disabled = true;
  try {
    await loadDevices();
    const port = document.getElementById("txDevice").value;
    if (!port) return;
    await probeDevice(port);
    const row = await api("/api/tx/status?port=" + encodeURIComponent(port));
    const channel = Number((row.fields || {}).channel);
    if (channel >= 1 && channel <= 13) {
      document.getElementById("txChannel").value = String(channel);
      paintTxTune(true);
    } else {
      document.getElementById("txTune").textContent = "Firmware reports no channel label. RF carrier UNKNOWN.";
    }
    document.getElementById("txDetail").textContent = row.last || "";
  } catch (e) {
    noteIo(["txIo"], String(e.message || e), "bad");
  } finally {
    btn.disabled = false;
  }
};
document.getElementById("txChannel").addEventListener("change", () => paintTxTune(false));
["txSamples", "txAmp", "txFreq", "txWave"].forEach((id) => {
  document.getElementById(id).addEventListener("input", paintTxPlayback);
  document.getElementById(id).addEventListener("change", paintTxPlayback);
});

async function restoreProduct() {
  const saved = await api("/api/product/analysis");
  if (saved && saved.state === "COMPLETE" && saved.analysis) {
    lastAcquire = saved;
    paintAcquire(saved);
    if (!continuous) setRun("COMPLETE");
  }
}

loadDevices().then(restoreProduct).catch((e) => {
  setRun("ERROR");
  document.getElementById("specAxis").textContent = String(e);
});
