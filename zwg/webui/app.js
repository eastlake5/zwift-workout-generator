"use strict";
// ZWG web UI (prototype). The workout rendering below (zoneOf, stepProfileSvg,
// zoneDistributionHtml, groupSteps, blockBarsHtml, ...) is ported from ZWS's
// web/static/app.js so candidates look exactly like they will in ZWS.

let OPTS = null;          // /api/options
let BATCH = null;         // last /api/generate response
let picked = new Set();   // ids of candidates to download
let expandedId = null;
let lastSeed = null;      // seed of the last batch (shown as the seed placeholder)

// --------------------------------------------------------------------------- i18n (same scheme as ZWS)
// Static text carries data-i18n / data-i18n-placeholder / data-i18n-title keys; text built in JS
// goes through t(). The choice is kept in localStorage ("zwg-lang"); default: window.ZWG_DEFAULT_LANG.
const I18N = {
  en: {
    "form.generate": "Generate",
    "form.reset": "Reset to defaults",
    "form.basic": "Basics",
    "form.count": "Count",
    "form.vratio": "Variation ratio",
    "form.seed": "Seed",
    "form.seed_ph": "blank = time",
    "form.seed_prev": "last {seed}",
    "form.tag": "Tag",
    "form.textevents": "Add coaching text",
    "form.dedup": "Avoid duplicates of workouts in the test folder",
    "form.targets": "Targets (medians)",
    "form.targets_hint": "Blank = no target. Not exact: the batch median is pulled toward the value (spread about ±20% duration, ±25% TSS, ±0.05 IF). The type mix takes priority.",
    "form.target_dur": "Target duration",
    "form.target_tss": "Target TSS",
    "form.target_if": "Target IF",
    "form.targets_slow": "A TSS or IF target builds several candidates per workout and picks one, so generation takes several times longer.",
    "form.warmup": "Warmup",
    "form.warmup_hint": "Weights of the Warmup length levels. All blank = the usual ranges (by total duration). Each level's length depends on the total duration (e.g. for 46–60 min: short 5 min, middle 6–8 min, long 10–12 min). Recovery is not affected.",
    "form.primer_auto": "auto (odds by type)",
    "form.primer_on": "on (all tempo–mixed)",
    "form.primer_off": "off (none)",
    "form.primer_hint": "Even with on, tempo gets one only when its main set has an effort of 90% FTP or more. Never on recovery or endurance.",
    "form.type_pct": "primary_type mix (%)",
    "form.type_pct_hint": "Blank types share the rest in the default proportions. A total above 100 is an error.",
    "form.pct_given": "Total given {total}%",
    "form.pct_over": " (over 100)",
    "form.pct_none": "None given (default mix)",
    "form.axes": "Variation axis mix (%)",
    "form.axes_hint": "Share of the variation slots. Blank axes share the rest equally; 0 = not used; a total above 100 is an error. Each axis only goes to the types listed under it.",
    "status.no_axes": "Every variation axis is at 0% (set the variation ratio to 0, or give an axis a share)",
    "status.generating": "Generating {n} workouts…",
    "status.generating_t": "Generating {n} workouts… ({sec} s)",
    "status.done": "Done: {got}/{req} ({sec} s)",
    "status.failed": "   failed {n}",
    "status.error": "Error: {msg}",
    "note.variation": "Variation ratio not reached: {got}/{want} variation slots. No selected axis fits {types}, so those are standard.",
    "note.axis": "Unused axes (no type in this batch fits them): {axes}",
    "note.short": "Axis \"{axis}\" {pct}%: {got} of about {want} slots. The types it fits ({types}) do not have enough variation slots.",
    "note.short_cap": "Axis \"{axis}\" {pct}%: {got} of about {want} slots. Per-type cap ({caps} of the axis) applies while other axes can use the slots.",
    "note.deadline": "Stopped at the {sec}-second limit of this demo: {got} of {want} workouts. Ask for fewer, or drop the TSS/IF target.",
    "demo.limits": "Demo: up to {n} workouts and {sec} seconds per run.",
    "footer.disclaimer": "ZWG is an unofficial tool. It is not affiliated with, endorsed by, or sponsored by Zwift, Inc. Zwift is a trademark of Zwift, Inc.",
    "status.dl_failed": "Download failed: {msg}",
    "results.candidates": "candidates",
    "results.selected": "/ selected {n}",
    "results.sort_by": "Sort",
    "results.sort_default": "Best fit",
    "results.sort_default_title": "Closeness to the targets (duration, TSS, IF). Without targets: generation order",
    "results.asc": "Ascending ▲",
    "results.desc": "Descending ▼",
    "results.type_filter": "Filter by type",
    "results.all_types": "All types",
    "results.sel_all": "Select shown",
    "results.sel_none": "Clear selection",
    "results.download": "Download",
    "results.download_zip": "Download (.zip, {n})",
    "results.download_zwo": "Download (.zwo)",
    "results.col_pick": "Pick",
    "results.col_profile": "Profile",
    "results.col_name": "Name",
    "results.col_metrics": "Min / TSS / IF",
    "results.col_type": "Type",
    "results.empty_start": "Set the options and press “Generate”.",
    "results.empty_filter": "No candidates match.",
    "results.batch_variation": "variations {n}",
    "results.batch_targets": "target→median: {parts}",
    "results.batch_dur": "duration {t}→{m} min",
    "card.open": "Show details",
    "card.close": "Close",
    "card.pick": "Pick",
    "card.download": "Download .zwo",
    "detail.sections": "Sections",
    "detail.profile": "Power profile",
    "detail.overview": "Overview",
    "detail.zones": "Zone distribution",
    "detail.duration": "Duration",
    "unit.min": "min",
  },
  ja: {
    "form.generate": "生成",
    "form.reset": "既定値に戻す",
    "form.basic": "基本",
    "form.count": "件数",
    "form.vratio": "バリエーション比率",
    "form.seed": "シード",
    "form.seed_ph": "空欄=時刻",
    "form.seed_prev": "前回 {seed}",
    "form.tag": "タグ",
    "form.textevents": "コーチング文を入れる",
    "form.dedup": "テストフォルダ内の既存WOと重複させない",
    "form.targets": "目標値（中央値の目安）",
    "form.targets_hint": "空欄は指定なし。厳密ではなく、生成されるWO群の中央値がこの値に近づくように寄せます（ばらつき: 時間±20%・TSS±25%・IF±0.05 程度）。型の比率が優先です。",
    "form.target_dur": "目標時間",
    "form.target_tss": "目標TSS",
    "form.target_if": "目標IF",
    "form.targets_slow": "TSS・IF を指定すると候補を複数作って選ぶため、生成時間が数倍になります。",
    "form.warmup": "ウォームアップ",
    "form.warmup_hint": "Warmup の長さの段階の重み。全部空欄なら従来どおり（総時間に応じた範囲）。各段階の長さは総時間で変わります（例: 46–60分なら short 5分・middle 6–8分・long 10–12分）。recovery は対象外。",
    "form.primer_auto": "auto（型ごとの確率）",
    "form.primer_on": "on（tempo〜mixed すべて）",
    "form.primer_off": "off（付けない）",
    "form.primer_hint": "on でも tempo は 90%FTP 以上の努力を含むものだけ。recovery・endurance には付きません。",
    "form.type_pct": "primary_type 比率 (%)",
    "form.type_pct_hint": "空欄の型は、残りを標準比率で按分します。合計100超はエラー。",
    "form.pct_given": "指定合計 {total}%",
    "form.pct_over": "（100を超えています）",
    "form.pct_none": "指定なし（標準比率）",
    "form.axes": "バリエーション軸 比率 (%)",
    "form.axes_hint": "バリエーション枠の中の比率。空欄の軸は残りを均等に按分。0 で使わない。合計100超はエラー。各軸は下に書いた型にのみ入ります。",
    "status.no_axes": "バリエーション軸がすべて0%です（バリエーション比率を0にするか、軸を指定してください）",
    "status.generating": "{n}件を生成中…",
    "status.generating_t": "{n}件を生成中…（{sec}秒）",
    "status.done": "完了: {got}/{req}件（{sec}秒）",
    "status.failed": "　生成失敗 {n}件",
    "status.error": "エラー: {msg}",
    "note.variation": "バリエーション比率に届きません: バリエーション枠 {got}/{want}件。{types} に使える軸が選ばれていないため、その分は標準形です。",
    "note.axis": "使われない軸（このバッチの型に合わない）: {axes}",
    "note.short": "軸「{axis}」{pct}%: 約{want}件のところ {got}件。対応する型（{types}）のバリエーション枠が足りません。",
    "note.short_cap": "軸「{axis}」{pct}%: 約{want}件のところ {got}件。型ごとの上限（{caps}）があり、他の軸が枠を使える間はこの上限が効きます。",
    "note.deadline": "デモの時間制限（{sec}秒）に達したため、{want}件中 {got}件で打ち切りました。件数を減らすか、TSS・IF の目標を外してください。",
    "demo.limits": "デモ版: 1回あたり最大{n}件・{sec}秒まで。",
    "footer.disclaimer": "ZWG は非公式ツールです。Zwift, Inc. とは関係がなく、同社による承認や支援も受けていません。Zwift は Zwift, Inc. の商標です。",
    "status.dl_failed": "ダウンロード失敗: {msg}",
    "results.candidates": "候補",
    "results.selected": "/ 選択 {n}",
    "results.sort_by": "並べ替え",
    "results.sort_default": "適合順",
    "results.sort_default_title": "目標値（時間・TSS・IF）への近さ。目標値なしなら生成順",
    "results.asc": "昇順 ▲",
    "results.desc": "降順 ▼",
    "results.type_filter": "型で絞り込み",
    "results.all_types": "すべての型",
    "results.sel_all": "表示中を全選択",
    "results.sel_none": "全解除",
    "results.download": "ダウンロード",
    "results.download_zip": "ダウンロード (.zip, {n}件)",
    "results.download_zwo": "ダウンロード (.zwo)",
    "results.col_pick": "採用",
    "results.col_profile": "プロファイル",
    "results.col_name": "名前",
    "results.col_metrics": "分 / TSS / IF",
    "results.col_type": "タイプ",
    "results.empty_start": "条件を指定して「生成」を押してください。",
    "results.empty_filter": "該当する候補がありません。",
    "results.batch_variation": "バリエーション {n}件",
    "results.batch_targets": "目標→中央値: {parts}",
    "results.batch_dur": "時間 {t}→{m}分",
    "card.open": "詳細を表示",
    "card.close": "閉じる",
    "card.pick": "採用",
    "card.download": ".zwo をダウンロード",
    "detail.sections": "セクション",
    "detail.profile": "パワープロファイル",
    "detail.overview": "概要",
    "detail.zones": "ゾーン分布",
    "detail.duration": "時間",
    "unit.min": "分",
  },
};

const _storedLang = localStorage.getItem("zwg-lang");
let LANG = _storedLang === "en" || _storedLang === "ja" ? _storedLang : (window.ZWG_DEFAULT_LANG === "ja" ? "ja" : "en");
let lastStatus = null;    // {key, vars, kind}: re-rendered on a language switch

function t(key, vars) {
  let s = (I18N[LANG] && I18N[LANG][key]) ?? I18N.en[key] ?? key;
  if (vars) for (const k in vars) s = s.split(`{${k}}`).join(vars[k]);
  return s;
}

function applyStaticI18n() {
  document.documentElement.lang = LANG;
  document.querySelectorAll("[data-i18n]").forEach(el => { el.innerHTML = t(el.dataset.i18n); });
  document.querySelectorAll("[data-i18n-placeholder]").forEach(el => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  document.querySelectorAll("[data-i18n-title]").forEach(el => { el.title = t(el.dataset.i18nTitle); });
  document.querySelectorAll(".lang-btn").forEach(b => b.classList.toggle("active", b.dataset.lang === LANG));
}

// Text built in JS (not covered by the data-i18n sweep) is rebuilt after a switch.
function refreshDynamicI18n() {
  if (lastSeed != null) $("f-seed").placeholder = t("form.seed_prev", {seed: lastSeed});
  if (lastStatus) setStatus(lastStatus.key, lastStatus.vars, lastStatus.kind);
  renderPlanNotes();
  if (OPTS) renderDemo();
  setSortDir(sortDir);
  updatePctTotal();
  renderTypeFilter();
  if (BATCH) renderBatchInfo();
  renderResults();
}

// --------------------------------------------------------------------------- ZWS rendering (ported)
let ZONE_BOUNDS = [[1, 0.60], [2, 0.75], [3, 0.89], [4, 1.04], [5, 1.18], [6, null]];
const ZONE_BOUNDARY_TOLERANCE = 0.005;
let ZONE_COLOR = {1: "#9aa0a6", 2: "#4c8bf5", 3: "#34a853", 4: "#fbbc04", 5: "#ff9800", 6: "#ea4335"};
const MAX_DISPLAY_FRAC = 1.6;
const CHART_H = 60;
const CADENCE_Y = CHART_H + 4;
const CADENCE_H = 5;
const VIEWBOX_H = CADENCE_Y + CADENCE_H;
const TYPE_INK = {recovery: "#98989b", endurance: "#7e9cb8", tempo: "#627d98", threshold: "#416180",
  vo2: "#2c455d", anaerobic: "#1d2d3d", mixed: "#5d5d60", ftp_test: "#1d1f20"};
let svgGradientSeq = 0;

function zoneOf(p) {
  if (p < ZONE_BOUNDS[0][1] + ZONE_BOUNDARY_TOLERANCE) return 1;
  for (let i = 1; i < ZONE_BOUNDS.length; i++) {
    const upper = ZONE_BOUNDS[i][1];
    if (upper === null || p < upper + ZONE_BOUNDARY_TOLERANCE) return ZONE_BOUNDS[i][0];
  }
  return 6;
}
function heightFrac(p) { return Math.min(p, MAX_DISPLAY_FRAC) / MAX_DISPLAY_FRAC; }
function fmtPower(low, high) {
  const l = Math.round(low * 100), h = Math.round(high * 100);
  return l === h ? `${l}%FTP` : `${l}→${h}%FTP`;
}
function fmtDuration(sec) {
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  if (LANG === "en") return m === 0 ? `${s}s` : s === 0 ? `${m}min` : `${m}min ${s}s`;
  if (m === 0) return `${s}秒`;
  return s === 0 ? `${m}分` : `${m}分 ${s}秒`;
}
function fmtDurationLong(totalMin) {
  const h = Math.floor(totalMin / 60), m = Math.round(totalMin % 60);
  if (LANG === "en") return totalMin >= 60 ? `${h}h${m}m` : `${totalMin}min`;
  if (totalMin >= 60) return `${h}時間${m}分`;
  return `${totalMin}分`;
}
function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function stepProfileSvg(steps, opts) {
  opts = opts || {};
  const cssClass = opts.cssClass || "profile-mini";
  const total = steps.reduce((s, st) => s + (st.duration_sec || 0), 0);
  if (!total) return `<svg class="${cssClass}" viewBox="0 0 100 ${VIEWBOX_H}"></svg>`;
  const defs = [], shapes = [];
  let cumX = 0;
  if (opts.reference) {
    const refY = CHART_H - heightFrac(1.0) * CHART_H;
    shapes.push(`<line x1="0" y1="${refY}" x2="100" y2="${refY}" stroke="#b0b6bd" stroke-width="0.5" stroke-dasharray="1.4,1.4"/>`);
  }
  for (const s of steps) {
    const dur = s.duration_sec || 0;
    if (dur <= 0) continue;
    const x = (cumX / total) * 100, w = (dur / total) * 100;
    cumX += dur;
    const rx = Math.min(w * 0.25, 1.2);
    if (s.kind === "freeride" || s.kind === "maxeffort") {
      const h = CHART_H * (s.kind === "maxeffort" ? 0.85 : 0.5);
      const label = s.kind === "maxeffort" ? "Max effort" : "Free ride";
      const patId = `hatch${svgGradientSeq++}`;
      defs.push(`<pattern id="${patId}" width="4" height="4" patternTransform="rotate(45)" patternUnits="userSpaceOnUse"><rect width="4" height="4" fill="#ccc"/><line x1="0" y1="0" x2="0" y2="4" stroke="#999" stroke-width="2"/></pattern>`);
      shapes.push(`<rect x="${x}" y="${CHART_H - h}" width="${w}" height="${h}" rx="${rx}" fill="url(#${patId})"><title>${label} - ${fmtDuration(dur)}</title></rect>`);
      continue;
    }
    if (s.power_low == null) continue;
    const yLow = CHART_H - heightFrac(s.power_low) * CHART_H;
    const yHigh = CHART_H - heightFrac(s.power_high) * CHART_H;
    if (s.power_low === s.power_high) {
      shapes.push(`<rect x="${x}" y="${yLow}" width="${w}" height="${CHART_H - yLow}" rx="${rx}" fill="${ZONE_COLOR[zoneOf(s.power_low)]}"><title>${s.kind} - ${fmtDuration(dur)} @ ${fmtPower(s.power_low, s.power_high)}</title></rect>`);
    } else {
      const gradId = `grad${svgGradientSeq++}`;
      defs.push(`<linearGradient id="${gradId}" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="${ZONE_COLOR[zoneOf(s.power_low)]}"/><stop offset="100%" stop-color="${ZONE_COLOR[zoneOf(s.power_high)]}"/></linearGradient>`);
      shapes.push(`<polygon points="${x},${CHART_H} ${x},${yLow} ${x + w},${yHigh} ${x + w},${CHART_H}" fill="url(#${gradId})"><title>${s.kind} - ${fmtDuration(dur)} @ ${fmtPower(s.power_low, s.power_high)}</title></polygon>`);
    }
  }
  cumX = 0;
  for (const s of steps) {
    const dur = s.duration_sec || 0;
    if (dur <= 0) continue;
    const x = (cumX / total) * 100, w = (dur / total) * 100;
    cumX += dur;
    if (s.cadence_low == null && s.cadence_high == null) continue;
    const lo = s.cadence_low ?? s.cadence_high, hi = s.cadence_high ?? s.cadence_low;
    const color = hi >= 100 ? "#1a73e8" : lo <= 70 ? "#e37400" : "#aaa";
    shapes.push(`<rect x="${x}" y="${CADENCE_Y}" width="${w}" height="${CADENCE_H}" fill="${color}"><title>${lo === hi ? lo : lo + "–" + hi}rpm</title></rect>`);
  }
  return `<svg class="${cssClass}" viewBox="0 0 100 ${VIEWBOX_H}" preserveAspectRatio="none"><defs>${defs.join("")}</defs>${shapes.join("")}</svg>`;
}

function zoneDistributionHtml(zonePcts, poweredDurationSec) {
  const cols = [];
  for (let z = 1; z <= 6; z++) {
    const pct = zonePcts[String(z)] || 0;
    const mins = Math.round((poweredDurationSec || 0) * (pct / 100) / 60);
    const h = Math.max(pct, pct > 0 ? 4 : 0);
    cols.push(`<div class="bar-col"><div class="bar-track"><span class="bar-pct" style="bottom:calc(${h}% + 2px)">${pct > 0 ? Math.round(pct) + "%" : ""}</span><div class="bar" style="height:${h}%; background:${ZONE_COLOR[z]}"></div></div><span class="bar-label">Z${z}<br>${mins}${t("unit.min")}</span></div>`);
  }
  return `<div class="zone-bars">${cols.join("")}</div>`;
}

function groupSteps(steps) {
  const key = s => `${s.kind}|${s.duration_sec}|${s.power_low}|${s.power_high}|${s.cadence_low}|${s.cadence_high}`;
  const groups = [];
  let i = 0;
  while (i < steps.length) {
    if (i + 1 < steps.length) {
      const k0 = key(steps[i]), k1 = key(steps[i + 1]);
      let reps = 1, j = i + 2;
      while (j + 1 < steps.length && key(steps[j]) === k0 && key(steps[j + 1]) === k1) { reps++; j += 2; }
      if (reps >= 2) { groups.push({repeat: reps, items: [steps[i], steps[i + 1]]}); i = j; continue; }
    }
    const k0 = key(steps[i]);
    let reps = 1, j = i + 1;
    while (j < steps.length && key(steps[j]) === k0) { reps++; j++; }
    if (reps >= 2) { groups.push({repeat: reps, items: [steps[i]]}); i = j; continue; }
    groups.push({repeat: 1, items: [steps[i]]});
    i++;
  }
  return groups;
}
function stepSummaryText(s) {
  if (s.kind === "freeride") return `${fmtDuration(s.duration_sec)} Free ride`;
  const pw = s.power_low != null ? fmtPower(s.power_low, s.power_high) : "-";
  const cad = s.cadence_low != null ? ` @ ${s.cadence_low === s.cadence_high ? s.cadence_low : s.cadence_low + "–" + s.cadence_high}rpm` : "";
  return `${fmtDuration(s.duration_sec)} @ ${pw}${cad}`;
}
function blockBarBackground(items) {
  const colorOf = s => (s.kind === "freeride" || s.kind === "maxeffort" || s.power_low == null) ? "#999" : ZONE_COLOR[zoneOf(s.power_low)];
  if (items.length === 1) {
    const s = items[0];
    if (s.power_low != null && s.power_low !== s.power_high) {
      return `linear-gradient(to right, ${ZONE_COLOR[zoneOf(s.power_low)]}, ${ZONE_COLOR[zoneOf(s.power_high)]})`;
    }
    return colorOf(s);
  }
  return `linear-gradient(to right, ${items.map(colorOf).join(", ")})`;
}
function blockBarsHtml(steps) {
  const rows = groupSteps(steps).map(g => {
    const prefix = g.repeat > 1 ? `${g.repeat}x ` : "";
    return `<div class="block-bar" style="background:${blockBarBackground(g.items)}">${prefix}${g.items.map(stepSummaryText).join(", ")}</div>`;
  });
  return `<div class="block-bars">${rows.join("")}</div>`;
}

// --------------------------------------------------------------------------- options form
const $ = id => document.getElementById(id);

function buildForm() {
  $("type-rows").innerHTML = OPTS.types.map(t => `
    <div class="prow">
      <label for="tp-${t.key}">${t.key}</label>
      <input type="number" id="tp-${t.key}" min="0" max="100" step="1" placeholder="${t.default_pct}">
      <span class="eff" id="eff-${t.key}"></span>
    </div>`).join("");
  $("axis-rows").innerHTML = OPTS.axes.map(a => `
    <div class="prow">
      <label for="aw-${a.key}" title="${a.key}">${escapeHtml(a.label[0].toUpperCase() + a.label.slice(1))} <span class="types">${a.types.join(", ")}</span></label>
      <input type="number" id="aw-${a.key}" min="0" max="100" step="1" placeholder="${a.default_pct}">
      <span class="eff" id="aeff-${a.key}"></span>
    </div>`).join("");
  $("wu-rows").innerHTML = OPTS.warmup_levels.map(k => `
    <div class="prow">
      <label for="wu-${k}">${k}</label>
      <input type="number" id="wu-${k}" min="0" step="0.5" placeholder="—">
    </div>`).join("");
  for (const t of OPTS.types) $(`tp-${t.key}`).addEventListener("input", updatePctTotal);
  for (const a of OPTS.axes) $(`aw-${a.key}`).addEventListener("input", updatePctTotal);
  $("test-dir").textContent = OPTS.test_dir;
  renderDemo();
  resetForm();
}

function resetForm() {
  const d = OPTS.defaults;
  $("f-count").value = d.count;
  $("f-count").max = d.max_count;
  $("f-vratio").value = Math.round(d.variation_ratio * 100);
  $("f-seed").value = "";
  $("f-tag").value = d.tag;
  $("f-textevents").checked = d.textevents;
  $("f-dedup").checked = d.dedup_test_dir;
  for (const id of ["f-dur", "f-tss", "f-if"]) $(id).value = "";
  for (const k of OPTS.warmup_levels) $(`wu-${k}`).value = "";
  $("f-primer").value = d.primer;
  for (const t of OPTS.types) $(`tp-${t.key}`).value = "";
  resetAxes();
  updatePctTotal();
  setSortField("");      // like ZWS's 検索条件クリア, the reset also returns 並べ替え to its default
  setSortDir("asc");
  if (BATCH) { expandedId = null; renderResults(); }
}
function resetAxes() { for (const a of OPTS.axes) $(`aw-${a.key}`).value = ""; }

// Same rule as cli.resolve_pct (types and axes): unspecified keys share the rest in the default proportions.
function resolvePct(items, prefix) {
  const given = {};
  for (const it of items) {
    const v = $(`${prefix}-${it.key}`).value.trim();
    if (v !== "") given[it.key] = parseFloat(v);
  }
  const total = Object.values(given).reduce((a, b) => a + b, 0);
  const rest = items.filter(it => !(it.key in given));
  const base = rest.reduce((a, it) => a + it.default_pct, 0);
  const eff = {};
  for (const it of items) {
    eff[it.key] = it.key in given ? given[it.key] : (base ? Math.max(0, 100 - total) * it.default_pct / base : 0);
  }
  if (!rest.length && total > 0 && total < 100) for (const k in eff) eff[k] = eff[k] * 100 / total;
  const bad = total > 100 || Object.values(given).some(v => isNaN(v) || v < 0 || v > 100);
  return {given, total, eff, bad};
}

function showPct(items, prefix, effPrefix, totalId) {
  const r = resolvePct(items, prefix);
  for (const it of items) $(`${effPrefix}-${it.key}`).textContent = `${r.eff[it.key].toFixed(1)}%`;
  const el = $(totalId);
  el.textContent = Object.keys(r.given).length
    ? t("form.pct_given", {total: +r.total.toFixed(2)}) + (r.total > 100 ? t("form.pct_over") : "") : t("form.pct_none");
  el.classList.toggle("err", r.bad);
  return r.bad;
}

function updatePctTotal() {
  const badT = showPct(OPTS.types, "tp", "eff", "pct-total");
  const badA = showPct(OPTS.axes, "aw", "aeff", "axis-total");
  $("gen-btn").disabled = badT || badA;
}

function collectRequest() {
  const {given} = resolvePct(OPTS.types, "tp");
  const axes = resolvePct(OPTS.axes, "aw");
  const ww = {};
  for (const k of OPTS.warmup_levels) {
    const v = parseFloat($(`wu-${k}`).value);
    if (!isNaN(v) && v > 0) ww[k] = v;
  }
  const seed = $("f-seed").value.trim();
  const num = id => { const v = $(id).value.trim(); return v === "" ? null : parseFloat(v); };
  return {
    duration_min: num("f-dur"),
    tss: num("f-tss"),
    if_target: num("f-if"),
    count: parseInt($("f-count").value, 10),
    variation_ratio: parseFloat($("f-vratio").value) / 100,
    type_pct: given,
    axis_pct: axes.given,
    warmup_weights: ww,
    primer: $("f-primer").value,
    seed: seed === "" ? null : parseInt(seed, 10),
    tag: $("f-tag").value,
    textevents: $("f-textevents").checked,
    dedup_test_dir: $("f-dedup").checked,
  };
}

// Demo mode (ZWG_DEMO_MODE=1 on the server): show the per-run limits under the form title.
function renderDemo() {
  const el = $("demo-limits");
  const d = OPTS && OPTS.demo;
  el.hidden = !d;
  if (d) el.textContent = t("demo.limits", {n: d.max_count, sec: Math.round(d.deadline_sec)});
}

// Where the plan could not follow the request (cli.plan_notes).
function renderPlanNotes() {
  const el = $("plan-notes");
  const notes = (BATCH && BATCH.plan_notes) || [];
  el.replaceChildren(...notes.map(n => {
    const d = document.createElement("div");
    const label = k => (OPTS.axes.find(a => a.key === k) || {label: k}).label;
    const key = n.kind === "short" && n.cap.length ? "short_cap" : n.kind;
    d.textContent = t("note." + key, {got: n.got, want: n.want, pct: n.pct, sec: n.sec, axis: n.axis ? label(n.axis) : "",
                                axes: (n.axes || []).map(label).join(", "), types: (n.types || []).join(", "),
                                caps: (n.cap || []).map(([ty, p]) => `${ty} ${p}%`).join(", ")});
    return d;
  }));
  el.hidden = !notes.length;
}

function setStatus(key, vars, kind) {
  lastStatus = {key, vars, kind};
  const el = $("gen-status");
  el.textContent = t(key, vars) + (vars && vars.failed ? t("status.failed", {n: vars.failed}) : "");
  el.className = "status top" + (kind ? " " + kind : "");
}

async function runGenerate(ev) {
  ev.preventDefault();
  const req = collectRequest();
  if (req.variation_ratio > 0 && !Object.values(resolvePct(OPTS.axes, "aw").eff).some(v => v > 0)) {
    setStatus("status.no_axes", null, "err");
    return;
  }
  $("gen-btn").disabled = true;
  const t0 = Date.now();
  setStatus("status.generating", {n: req.count}, "busy");
  const timer = setInterval(() => setStatus("status.generating_t", {n: req.count, sec: Math.round((Date.now() - t0) / 1000)}, "busy"), 1000);
  try {
    const res = await fetch("/api/generate", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(req)});
    const body = await res.json();
    if (!res.ok) {
      const d = body.detail;
      throw new Error(Array.isArray(d) ? d.map(x => `${x.loc.slice(-1)[0]}: ${x.msg}`).join("; ") : d);
    }
    BATCH = body;
    picked = new Set();
    expandedId = null;
    lastSeed = body.seed;
    $("f-seed").placeholder = t("form.seed_prev", {seed: body.seed});
    setStatus("status.done", {got: body.generated, req: body.requested, sec: body.elapsed_sec, failed: body.failed},
              body.failed ? "err" : "");
    renderPlanNotes();
    renderBatchInfo();
    renderTypeFilter();
    renderResults();
  } catch (e) {
    setStatus("status.error", {msg: e.message}, "err");
  } finally {
    clearInterval(timer);
    updatePctTotal();
  }
}

// --------------------------------------------------------------------------- results
function renderBatchInfo() {
  const counts = {};
  for (const w of BATCH.items) counts[w.primary_type] = (counts[w.primary_type] || 0) + 1;
  const order = OPTS.types.map(t => t.key);
  const mix = order.filter(k => counts[k]).map(k => `${k} ${counts[k]}`).join(" · ");
  const nvar = BATCH.items.filter(w => w.track === "variation").length;
  let info = `seed ${BATCH.seed}　|　${mix}　|　${t("results.batch_variation", {n: nvar})}`;
  const tg = BATCH.targets, am = BATCH.achieved_median;
  const parts = [];
  if (tg.duration_min != null) parts.push(t("results.batch_dur", {t: tg.duration_min, m: Math.round(am.duration_min)}));
  if (tg.tss != null) parts.push(`TSS ${tg.tss}→${Math.round(am.tss)}`);
  if (tg.if != null) parts.push(`IF ${tg.if}→${am.if.toFixed(2)}`);
  if (parts.length) info += `　|　${t("results.batch_targets", {parts: parts.join(", ")})}`;
  $("batch-info").textContent = info;
}

function renderTypeFilter() {
  const sel = $("type-filter");
  const cur = sel.value;
  const present = new Set(BATCH ? BATCH.items.map(w => w.primary_type) : []);
  sel.innerHTML = `<option value="">${t("results.all_types")}</option>` +
    OPTS.types.filter(x => present.has(x.key)).map(x => `<option value="${x.key}">${x.key}</option>`).join("");
  if (present.has(cur)) sel.value = cur;
}

function visibleItems() {
  if (!BATCH) return [];
  const f = $("type-filter").value;
  return sortItems(BATCH.items.filter(w => !f || w.primary_type === f));
}

// --------------------------------------------------------------------------- sort (same rules as ZWS)
// ZWS selection.sort_field_rows / rank: MIN / TSS / IF sort by the plain value; 適合順 sorts by
// closeness to the targets (relative distance, summed over the given ones). ZWS uses target
// duration + TSS; ZWG also has an IF target, so it joins the sum the same way. With no target
// every distance is 0 and the stable sort keeps the generation order. Missing values sort last
// in either direction; 降順 reverses the key (for 適合順: farthest first, as in ZWS).
let sortField = "";
let sortDir = "asc";
const SORT_KEYS = {duration_min: "duration_sec", tss: "tss", if: "if_frac"};

function sortItems(items) {
  const rev = sortDir === "desc";
  let key;
  if (sortField) {
    const k = SORT_KEYS[sortField];
    key = w => (w[k] == null ? [1, 0] : [0, rev ? -w[k] : w[k]]);
  } else {
    const tg = (BATCH && BATCH.targets) || {};
    key = w => {
      let s = 0;
      if (tg.duration_min) s += Math.abs(w.duration_sec - tg.duration_min * 60) / (tg.duration_min * 60);
      if (tg.tss) {
        if (w.tss == null) return [1, 0];
        s += Math.abs(w.tss - tg.tss) / tg.tss;
      }
      if (tg.if) {
        if (w.if_frac == null) return [1, 0];
        s += Math.abs(w.if_frac - tg.if) / tg.if;
      }
      return [0, rev ? -s : s];
    };
  }
  return items.map((w, i) => [key(w), i, w])
    .sort((a, b) => a[0][0] - b[0][0] || a[0][1] - b[0][1] || a[1] - b[1])
    .map(x => x[2]);
}

function setSortField(value) {
  sortField = value;
  document.querySelectorAll("#sort-seg button").forEach(b => b.classList.toggle("active", b.dataset.value === value));
}

function setSortDir(dir) {
  sortDir = dir;
  const btn = $("sort-dir");
  btn.dataset.dir = dir;
  btn.textContent = t(dir === "asc" ? "results.asc" : "results.desc");
}

function updateSelectionUi() {
  $("sel-label").textContent = picked.size ? t("results.selected", {n: picked.size}) : "";
  $("dl-btn").disabled = picked.size === 0;
  $("dl-btn").textContent = picked.size > 1 ? t("results.download_zip", {n: picked.size})
    : picked.size === 1 ? t("results.download_zwo") : t("results.download");
}

function renderResults() {
  const list = visibleItems();
  $("count-num").textContent = list.length;
  const root = $("results");
  root.innerHTML = "";
  if (!list.length) {
    root.innerHTML = `<p class="results-empty">${t(BATCH ? "results.empty_filter" : "results.empty_start")}</p>`;
  }
  for (const w of list) root.appendChild(renderCard(w));
  updateSelectionUi();
}

function renderCard(w) {
  const wrap = document.createElement("div");
  wrap.className = "wcard-wrap";
  const isExpanded = expandedId === w.id;
  const div = document.createElement("div");
  div.className = "wcard" + (isExpanded ? " expanded" : "") + (picked.has(w.id) ? " picked" : "");
  div.tabIndex = 0;
  div.title = t(isExpanded ? "card.close" : "card.open");
  const ink = TYPE_INK[w.primary_type] || "#5d5d60";
  const tagline = [w.track === "variation" ? `variation: ${w.axis_label}` : "standard", w.archetype.replace(/_/g, " "),
    w.primer ? "primer" : null, ...w.tags].filter(Boolean);
  div.innerHTML = `
    <input type="checkbox" class="pick" title="${t("card.pick")}" ${picked.has(w.id) ? "checked" : ""}>
    ${stepProfileSvg(w.steps, {cssClass: "profile-mini"})}
    <div class="main">
      <div class="name">${escapeHtml(w.name)}</div>
      <div class="tagline">${tagline.map(escapeHtml).join(" · ")}</div>
    </div>
    <div class="metrics">
      <div><span class="k">MIN</span><span class="v">${w.duration_min}</span></div>
      <div><span class="k">TSS</span><span class="v">${w.tss.toFixed(0)}</span></div>
      <div><span class="k">IF</span><span class="v">${w.if_frac.toFixed(2)}</span></div>
    </div>
    <div class="type">
      <span class="type-pill" style="color:${ink};border-color:${ink}">${escapeHtml(w.primary_type)}</span>
      <div class="structure">${escapeHtml(w.structure_type)}</div>
    </div>
    <div class="actions"><button class="secondary" data-action="dl" title="${t("card.download")}">⬇</button></div>`;
  const cb = div.querySelector(".pick");
  cb.addEventListener("change", () => {
    if (cb.checked) picked.add(w.id); else picked.delete(w.id);
    div.classList.toggle("picked", cb.checked);
    updateSelectionUi();
  });
  div.querySelector('[data-action="dl"]').addEventListener("click", () => download([w.id]));
  div.addEventListener("click", ev => {
    if (ev.target.closest("button, input")) return;
    expandedId = expandedId === w.id ? null : w.id;
    renderResults();
  });
  div.addEventListener("keydown", ev => {
    if (ev.target !== div) return;
    if (ev.key === "Enter") { expandedId = expandedId === w.id ? null : w.id; renderResults(); }
    if (ev.key === " ") { ev.preventDefault(); cb.checked = !cb.checked; cb.dispatchEvent(new Event("change")); }
  });
  wrap.appendChild(div);
  if (isExpanded) {
    const d = document.createElement("div");
    d.className = "wcard-detail";
    d.innerHTML = detailBodyHtml(w);
    wrap.appendChild(d);
  }
  return wrap;
}

function detailBodyHtml(w) {
  const refPct = ((CHART_H - heightFrac(1.0) * CHART_H) / VIEWBOX_H * 100).toFixed(2);
  const overview = [[t("detail.duration"), fmtDurationLong(w.duration_min)], ["TSS", w.tss.toFixed(1)], ["IF", w.if_frac.toFixed(3)]]
    .map(([k, v]) => `<div class="ov-row"><span class="k">${k}</span><span class="v">${v}</span></div>`).join("");
  return `
    <div class="detail-grid">
      <div class="detail-left">
        <div class="field-label">${t("detail.sections")}</div>
        ${blockBarsHtml(w.steps)}
      </div>
      <div class="detail-right">
        <div class="field-label">${t("detail.profile")}</div>
        <div class="profile-wrap">
          ${stepProfileSvg(w.steps, {cssClass: "profile-large", reference: true})}
          <span class="ftp-label" style="top:${refPct}%">100% FTP</span>
        </div>
        <div class="detail-boxes">
          <div class="spec-box"><div class="field-label">${t("detail.overview")}</div>${overview}</div>
          <div class="spec-box"><div class="field-label">${t("detail.zones")}</div>${zoneDistributionHtml(w.zone_pcts, w.powered_duration_sec)}</div>
        </div>
      </div>
    </div>
    <div class="detail-foot">
      <div>
        <p class="description">${escapeHtml(w.description)}</p>
        <div class="subinfo">${escapeHtml(w.filename)}${w.sub_types.length ? "　|　" + w.sub_types.map(escapeHtml).join(", ") : ""}</div>
      </div>
    </div>`;
}

async function download(ids) {
  if (!BATCH || !ids.length) return;
  try {
    const res = await fetch("/api/download", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({batch_id: BATCH.batch_id, ids})});
    if (!res.ok) throw new Error((await res.json()).detail);
    const cd = res.headers.get("Content-Disposition") || "";
    const name = (cd.match(/filename="([^"]+)"/) || [])[1] || "zwg.zip";
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (e) {
    setStatus("status.dl_failed", {msg: e.message}, "err");
  }
}

// --------------------------------------------------------------------------- init
(async function init() {
  applyStaticI18n();
  document.querySelectorAll(".lang-btn").forEach(btn => btn.addEventListener("click", () => {
    if (btn.dataset.lang === LANG) return;
    LANG = btn.dataset.lang;
    localStorage.setItem("zwg-lang", LANG);
    applyStaticI18n();
    refreshDynamicI18n();
  }));
  OPTS = await fetch("/api/options").then(r => r.json());
  ZONE_BOUNDS = OPTS.zone_bounds;
  ZONE_COLOR = OPTS.zone_colors;
  buildForm();
  renderTypeFilter();
  renderResults();
  $("gen-form").addEventListener("submit", runGenerate);
  $("reset-btn").addEventListener("click", resetForm);
  $("type-filter").addEventListener("change", () => { expandedId = null; renderResults(); });
  document.querySelectorAll("#sort-seg button").forEach(btn => btn.addEventListener("click", () => {
    if (btn.dataset.value === sortField) return;
    setSortField(btn.dataset.value);
    expandedId = null;      // as in ZWS, re-sorting collapses the open detail
    if (BATCH) renderResults();
  }));
  $("sort-dir").addEventListener("click", () => {
    setSortDir(sortDir === "asc" ? "desc" : "asc");
    expandedId = null;
    if (BATCH) renderResults();
  });
  $("sel-all").addEventListener("click", () => { for (const w of visibleItems()) picked.add(w.id); renderResults(); });
  $("sel-none").addEventListener("click", () => { picked = new Set(); renderResults(); });
  $("dl-btn").addEventListener("click", () => download([...picked].sort((a, b) => a - b)));
})();
