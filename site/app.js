import { EXPLICATIONS } from "./explications.js?v=5";

// ============================================================================
// État global & données chargées depuis ./data/
// ============================================================================
let closePopover = () => {};

const state = {
  data: null,
  promptText: "",
  activePage: "accueil",
  subtabs: {
    bilan: "live",
    audit: "repos",
    plan: "jour1",
  },
  liveBilan: null,
  liveBetFilter: "all",
  liveRefreshing: false,
  horizon: "365j",
  profile: "Profil_B_Optimal_Max_Sharpe",
  capital: 1000,
  activePillar: "P1",
  repoFilter: "all",
  pitfallCat: "all",
  pitfallQuery: "",
  pushScenario: "niv1_value",
  activeInfoTrigger: null,
  hoverDayIndex: null,
};

const PROFILE_LABELS = {
  Profil_B_Optimal_Max_Sharpe: "Profil B — Optimal Max-Sharpe (6 Piliers)",
  Profil_A_Prudent_Jour1: "Profil A — Prudent Jour 1 (sans Turf réel)",
  Profil_B_Stress_Turf_30pct: "Profil B — Stress Turf (−70 % dilution)",
  Profil_C_Croissance_Composee: "Profil C — Croissance Kelly ¼ (+Turf 3 €)",
  Benchmark_P1_Seul: "Benchmark — P1 Value Sports Seul",
  Benchmark_P2_Turf_Seul: "Benchmark — P2 Turf PMU Seul",
};

const PILIER_BAR_LABELS = {
  P1_Value_Sports: "P1 · Value Sports ≤60s",
  P2_Turf_PMU: "P2 · Turf PMU (50 %)",
  P3_Props_US: "P3 · Props NBA/NHL",
  P4_Euria_Milieux: "P4 · Euria Phase A",
  P5_EP2_et_Derives: "P5 · EP+2 & Dérivés",
  P6_Freebets_Defis_BoostsCouverts: "P6 · Promos & Couverts",
};

// ============================================================================
// Utilitaires de formatage (FR) & sécurité DOM
// ============================================================================
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtEur(val, signed = true, dec = 1) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = signed ? (val > 0 ? "+" : val < 0 ? "−" : "") : val < 0 ? "−" : "";
  const abs = Math.abs(val).toLocaleString("fr-FR", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
  return `${sign}${abs} €`;
}

function fmtPct(val, signed = true, dec = 1) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const pct = val * 100;
  const sign = signed ? (pct > 0 ? "+" : pct < 0 ? "−" : "") : pct < 0 ? "−" : "";
  const abs = Math.abs(pct).toLocaleString("fr-FR", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
  return `${sign}${abs} %`;
}

function fmtRawPct(pctVal, signed = true, dec = 1) {
  if (pctVal === null || pctVal === undefined || Number.isNaN(pctVal)) return "—";
  const sign = signed ? (pctVal > 0 ? "+" : pctVal < 0 ? "−" : "") : pctVal < 0 ? "−" : "";
  return `${sign}${Math.abs(pctVal).toLocaleString("fr-FR", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  })} %`;
}

// ============================================================================
// 1. Thème Dynamique (Modern Web Guidance : opposée de l'état rendu + <meta>)
// ============================================================================
function setupThemeToggle() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const btn = document.getElementById("theme-toggle");
  const label = document.getElementById("theme-label");
  if (!meta || !btn || !label) return;

  const mq = window.matchMedia("(prefers-color-scheme: dark)");

  function getRenderedScheme() {
    if (meta.content === "dark") return "dark";
    if (meta.content === "light") return "light";
    return mq.matches ? "dark" : "light";
  }

  function syncUi() {
    const rendered = getRenderedScheme();
    label.textContent = rendered === "dark" ? "Sombre" : "Clair";
    btn.setAttribute("aria-pressed", String(rendered === "dark"));
  }

  btn.addEventListener("click", () => {
    const next = getRenderedScheme() === "dark" ? "light" : "dark";
    const systemDefault = mq.matches ? "dark" : "light";
    try {
      if (next === systemDefault) {
        localStorage.removeItem("edge-ultime-theme");
        meta.content = "light dark";
      } else {
        localStorage.setItem("edge-ultime-theme", next);
        meta.content = next;
      }
    } catch (_) {
      meta.content = next;
    }
    syncUi();
  });

  mq.addEventListener("change", syncUi);
  syncUi();
}

// ============================================================================
// 2. Scroll Progress Fallback (Modern Web Guidance)
// ============================================================================
function setupScrollIndicators() {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nativeTimeline = typeof CSS !== "undefined" && CSS.supports("animation-timeline", "scroll()");

  if (!nativeTimeline && !reduced) {
    const update = () => {
      const doc = document.documentElement;
      const maxScroll = Math.max(1, doc.scrollHeight - window.innerHeight);
      const ratio = Math.min(1, Math.max(0, window.scrollY / maxScroll));
      doc.style.setProperty("--scroll-progress", ratio.toFixed(4));
    };
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update, { passive: true });
    update();
  }
}

// ============================================================================
// 3. Popover API Natif « i » (Desktop positionné + Mobile Bottom Sheet)
// ============================================================================
async function ensurePopoverSupport() {
  if (!Object.hasOwn(HTMLElement.prototype, "popover")) {
    try {
      await import("https://cdn.jsdelivr.net/npm/@oddbird/popover-polyfill@0.7.0/dist/popover.min.js");
    } catch (_) {
      // Fallback manuel géré plus bas si hors ligne
    }
  }
}

function setupInfoPopover() {
  const pop = document.getElementById("info-popover");
  const catEl = document.getElementById("info-popover-cat");
  const titleEl = document.getElementById("info-popover-title");
  const bodyEl = document.getElementById("info-popover-body");
  const proofEl = document.getElementById("info-popover-proof");
  const closeBtn = document.getElementById("info-popover-close");
  if (!pop || !catEl || !titleEl || !bodyEl || !proofEl) return;

  ensurePopoverSupport();

  function isOpen() {
    return pop.matches(":popover-open") || pop.classList.contains(":popover-open");
  }

  function closePop() {
    if (typeof pop.hidePopover === "function") {
      try {
        if (pop.matches(":popover-open")) pop.hidePopover();
      } catch (_) {}
    }
    pop.classList.remove(":popover-open");
    if (state.activeInfoTrigger) {
      state.activeInfoTrigger.setAttribute("aria-expanded", "false");
      state.activeInfoTrigger = null;
    }
  }
  closePopover = closePop;

  function positionDesktop(trigger) {
    if (window.innerWidth < 640) {
      pop.style.left = "";
      pop.style.top = "";
      return;
    }
    const pad = 12;
    const tr = trigger.getBoundingClientRect();
    const pr = pop.getBoundingClientRect();
    const popW = pr.width || 390;
    const popH = pr.height || 210;

    let left = tr.left + tr.width / 2 - popW / 2;
    left = Math.max(pad, Math.min(window.innerWidth - popW - pad, left));

    const spaceBelow = window.innerHeight - tr.bottom - pad;
    const spaceAbove = tr.top - pad;
    let top;
    if (spaceBelow >= popH || spaceBelow >= spaceAbove) {
      top = Math.min(window.innerHeight - popH - pad, tr.bottom + 8);
    } else {
      top = Math.max(pad, tr.top - popH - 8);
    }

    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function openForTrigger(trigger) {
    const key = trigger.getAttribute("data-info");
    const entry = EXPLICATIONS[key];
    if (!entry) return;

    if (state.activeInfoTrigger === trigger && isOpen()) {
      closePop();
      return;
    }

    if (state.activeInfoTrigger) {
      state.activeInfoTrigger.setAttribute("aria-expanded", "false");
    }

    catEl.textContent = entry.cat || "Explication";
    titleEl.textContent = entry.titre || key;
    bodyEl.textContent = entry.texte || "";
    if (entry.preuve) {
      proofEl.textContent = entry.preuve;
      proofEl.style.display = "block";
    } else {
      proofEl.textContent = "";
      proofEl.style.display = "none";
    }

    state.activeInfoTrigger = trigger;
    trigger.setAttribute("aria-expanded", "true");

    if (typeof pop.showPopover === "function") {
      try {
        pop.showPopover();
      } catch (_) {
        pop.classList.add(":popover-open");
      }
    } else {
      pop.classList.add(":popover-open");
    }
    requestAnimationFrame(() => positionDesktop(trigger));
  }

  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".info-btn[data-info]");
    if (btn) {
      ev.stopPropagation();
      openForTrigger(btn);
      return;
    }
    if (!(typeof pop.showPopover === "function") && isOpen() && !pop.contains(ev.target)) {
      closePop();
    }
  });

  closeBtn?.addEventListener("click", closePop);

  pop.addEventListener("toggle", (ev) => {
    if (ev.newState === "closed" && state.activeInfoTrigger) {
      state.activeInfoTrigger.setAttribute("aria-expanded", "false");
      state.activeInfoTrigger = null;
    }
  });

  window.addEventListener(
    "resize",
    () => {
      if (state.activeInfoTrigger && isOpen()) {
        positionDesktop(state.activeInfoTrigger);
      }
    },
    { passive: true }
  );
}

// ============================================================================
// 4. Chapitre 01 : Simulateur, Fan Chart SVG Interactif & Tableau Booktabs
// ============================================================================
function renderMastheadStats() {
  const sims = state.data?.portefeuille_1000eur?.simulations_1000eur;
  if (!sims) return;
  const b365 = sims.Profil_B_Optimal_Max_Sharpe.horizons["365j"];
  const b30 = sims.Profil_B_Optimal_Max_Sharpe.horizons["30j"];
  const a365 = sims.Profil_A_Prudent_Jour1.horizons["365j"];

  document.getElementById("hero-b-gain").textContent = fmtEur(b365.gain_moyen_eur);
  document.getElementById("hero-b-sub").textContent = `30 j : ${fmtEur(b30.gain_moyen_eur)} · P(>0) ${fmtRawPct(b365.proba_positif * 100, false)}`;
  document.getElementById("hero-a-gain").textContent = `${fmtEur(a365.gain_moyen_eur)} / an`;
  document.getElementById("hero-sharpe").textContent = b365.sharpe_moyen.toLocaleString("fr-FR", {
    minimumFractionDigits: 3,
    maximumFractionDigits: 3,
  });
  document.getElementById("hero-dd-p95").textContent = fmtEur(b30.dd_max_p95_eur, false);
}

function computeScaling(cap) {
  const sims = state.data?.portefeuille_1000eur?.simulations_1000eur;
  const b30 = sims?.Profil_B_Optimal_Max_Sharpe?.horizons?.["30j"];
  if (!b30) return null;
  const p2_30 = b30.contribution_moyenne_piliers_eur.P2_Turf_PMU || 0;
  const p6_30 = b30.contribution_moyenne_piliers_eur.P6_Freebets_Defis_BoostsCouverts || 0;
  const scalable_30 = b30.gain_moyen_eur - p2_30 - p6_30;

  const mult = cap / 1000.0;
  const turfCap = p2_30 * Math.min(2.5, mult);
  const promoCap = p6_30 * Math.min(1.8, Math.max(0.5, 1.0 + 0.25 * (mult - 1.0)));
  const effMult = cap <= 5000 ? mult : 5.0 + 0.7 * (mult - 5.0);
  const sportsMilieux = scalable_30 * effMult;
  const totalMonthly = sportsMilieux + turfCap + promoCap;
  const scaleFactor = b30.gain_moyen_eur ? totalMonthly / b30.gain_moyen_eur : 1;
  return { turfCap, promoCap, sportsMilieux, totalMonthly, scaleFactor };
}

function renderFanChart() {
  const svg = document.getElementById("fan-svg");
  const rawCurve = state.data?.portefeuille_1000eur?.simulations_1000eur?.Profil_B_Optimal_Max_Sharpe?.horizons?.["365j"]?.fan_curve;
  if (!svg || !Array.isArray(rawCurve) || rawCurve.length === 0) return;

  const maxDay = state.horizon === "30j" ? 30 : state.horizon === "180j" ? 180 : 365;
  const scaling = computeScaling(state.capital);
  const scaleFactor = scaling ? scaling.scaleFactor : 1;

  const curve = rawCurve
    .filter((d) => d.jour <= maxDay)
    .map((d) => ({
      jour: d.jour,
      p5: d.p5 * scaleFactor,
      p25: d.p25 * scaleFactor,
      median: d.median * scaleFactor,
      p75: d.p75 * scaleFactor,
      p95: d.p95 * scaleFactor,
    }));
  if (curve.length === 0) return;

  const titleEl = document.getElementById("fan-panel-title");
  if (titleEl) {
    titleEl.textContent = `Éventail Monte-Carlo (${maxDay} j · ${state.capital.toLocaleString("fr-FR")} €)`;
  }

  const W = 640;
  const H = 275;
  const m = { top: 18, right: 48, bottom: 30, left: 64 };
  const pw = W - m.left - m.right;
  const ph = H - m.top - m.bottom;

  const rawMin = Math.min(0, ...curve.map((d) => d.p5));
  const rawMax = Math.max(100, ...curve.map((d) => d.p95));
  const span = Math.max(200, rawMax - rawMin);
  const minY = rawMin < 0 ? rawMin - Math.max(40, span * 0.08) : -Math.max(30, span * 0.06);
  const maxY = rawMax + Math.max(40, span * 0.09);

  const xScale = (jour) => m.left + ((jour - 1) / Math.max(1, maxDay - 1)) * pw;
  const yScale = (val) => m.top + ph - ((val - minY) / (maxY - minY)) * ph;

  const areaPath = (lowKey, highKey) => {
    const topPts = curve.map((d) => `${xScale(d.jour).toFixed(1)},${yScale(d[highKey]).toFixed(1)}`);
    const botPts = [...curve].reverse().map((d) => `${xScale(d.jour).toFixed(1)},${yScale(d[lowKey]).toFixed(1)}`);
    return `M ${topPts.join(" L ")} L ${botPts.join(" L ")} Z`;
  };

  const linePath = (key) =>
    "M " + curve.map((d) => `${xScale(d.jour).toFixed(1)},${yScale(d[key]).toFixed(1)}`).join(" L ");

  const stepCandidates = [50, 100, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000];
  const rawStep = maxY / 4;
  const yStep = stepCandidates.find((s) => s >= rawStep) || 20000;
  const yTicks = [0];
  for (let v = yStep; v <= maxY * 0.96; v += yStep) yTicks.push(v);

  const xTicks =
    maxDay === 30
      ? [1, 7, 15, 30]
      : maxDay === 180
        ? [1, 30, 60, 90, 120, 180]
        : [1, 30, 90, 180, 270, 365];
  const zeroY = yScale(0).toFixed(1);

  const fmtAxisEur = (v) => {
    if (v === 0) return "0 €";
    if (v >= 1000) {
      const k = v / 1000;
      return `+${Number.isInteger(k) ? k : k.toFixed(1).replace(".", ",")}k €`;
    }
    return `+${v} €`;
  };

  const gridLines = yTicks
    .map((v) => {
      const y = yScale(v).toFixed(1);
      if (v === 0) {
        return `<text x="${m.left - 8}" y="${Number(y) + 4}" text-anchor="end" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10.5">0 €</text>`;
      }
      return `<line x1="${m.left}" y1="${y}" x2="${W - m.right}" y2="${y}" stroke="var(--rule-light)" stroke-dasharray="2 3" />
              <text x="${m.left - 8}" y="${Number(y) + 4}" text-anchor="end" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10.5">${fmtAxisEur(v)}</text>`;
    })
    .join("");

  const xLabels = xTicks
    .map((j) => {
      const x = xScale(j).toFixed(1);
      return `<line x1="${x}" y1="${m.top + ph}" x2="${x}" y2="${m.top + ph + 4}" stroke="var(--rule-mid)" />
              <text x="${x}" y="${H - 8}" text-anchor="middle" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10.5">J${j}</text>`;
    })
    .join("");

  const activeIdx =
    state.hoverDayIndex !== null ? Math.min(curve.length - 1, Math.max(0, state.hoverDayIndex)) : curve.length - 1;
  const pt = curve[activeIdx] || curve[curve.length - 1];
  const lastPt = curve[curve.length - 1];
  const hx = xScale(pt.jour).toFixed(1);
  const hyMed = yScale(pt.median).toFixed(1);

  const yP95 = yScale(lastPt.p95);
  const yMed = yScale(lastPt.median);
  const yP5 = yScale(lastPt.p5);
  const lblP95Y = Math.min(yP95, yMed - 12);
  const lblP5Y = Math.max(yP5, yMed + 12);
  const rightX = (W - m.right + 7).toFixed(1);

  svg.innerHTML = `
    <defs>
      <linearGradient id="fanGradOuter" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--accent)" stop-opacity="0.16" />
        <stop offset="100%" stop-color="var(--accent)" stop-opacity="0.04" />
      </linearGradient>
      <linearGradient id="fanGradInner" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--accent)" stop-opacity="0.28" />
        <stop offset="100%" stop-color="var(--accent)" stop-opacity="0.10" />
      </linearGradient>
    </defs>
    <line x1="${m.left}" y1="${m.top + ph}" x2="${W - m.right}" y2="${m.top + ph}" stroke="var(--rule-mid)" />
    ${gridLines}
    <line x1="${m.left}" y1="${zeroY}" x2="${W - m.right}" y2="${zeroY}" stroke="var(--crimson)" stroke-width="1.15" stroke-dasharray="4 3" />
    <path d="${areaPath("p5", "p95")}" fill="url(#fanGradOuter)" />
    <path d="${areaPath("p25", "p75")}" fill="url(#fanGradInner)" />
    <path d="${linePath("p5")}" fill="none" stroke="var(--accent)" stroke-width="0.9" stroke-dasharray="3 3" opacity="0.55" />
    <path d="${linePath("p95")}" fill="none" stroke="var(--accent)" stroke-width="0.9" stroke-dasharray="3 3" opacity="0.55" />
    <path d="${linePath("median")}" fill="none" stroke="var(--accent)" stroke-width="2.4" />
    <line x1="${hx}" y1="${m.top}" x2="${hx}" y2="${m.top + ph}" stroke="var(--ink-primary)" stroke-width="1" stroke-dasharray="2 2" opacity="0.45" />
    <circle cx="${hx}" cy="${hyMed}" r="4.5" fill="var(--accent)" stroke="var(--bg-surface)" stroke-width="2" />
    <text x="${rightX}" y="${(lblP95Y + 3).toFixed(1)}" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">P95</text>
    <text x="${rightX}" y="${(yMed + 3).toFixed(1)}" fill="var(--accent)" font-family="var(--font-mono)" font-weight="600" font-size="10">Méd.</text>
    <text x="${rightX}" y="${(lblP5Y + 3).toFixed(1)}" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">P5</text>
    ${xLabels}
  `;

  document.getElementById("tt-day").textContent = pt.jour;
  document.getElementById("tt-p5").textContent = fmtEur(pt.p5);
  document.getElementById("tt-p25").textContent = fmtEur(pt.p25);
  document.getElementById("tt-med").textContent = fmtEur(pt.median);
  document.getElementById("tt-p75").textContent = fmtEur(pt.p75);
  document.getElementById("tt-p95").textContent = fmtEur(pt.p95);
  document.getElementById("fan-summary-badge").textContent = `J${maxDay} Médiane ${fmtEur(lastPt.median)}`;

  const onMove = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * W;
    const estDay = Math.max(1, Math.min(maxDay, Math.round(((relX - m.left) / pw) * Math.max(1, maxDay - 1) + 1)));
    let bestIdx = 0;
    let bestDist = Infinity;
    curve.forEach((d, idx) => {
      const dist = Math.abs(d.jour - estDay);
      if (dist < bestDist) {
        bestDist = dist;
        bestIdx = idx;
      }
    });
    if (bestIdx !== state.hoverDayIndex) {
      state.hoverDayIndex = bestIdx;
      renderFanChart();
    }
  };

  svg.onmousemove = (e) => onMove(e.clientX);
  svg.ontouchmove = (e) => {
    if (e.touches[0]) onMove(e.touches[0].clientX);
  };
  svg.onmouseleave = () => {
    if (state.hoverDayIndex !== null) {
      state.hoverDayIndex = null;
      renderFanChart();
    }
  };
}

function renderPillarBarsAndScaling() {
  const sims = state.data?.portefeuille_1000eur?.simulations_1000eur;
  if (!sims) return;

  const hData = sims[state.profile].horizons[state.horizon];
  const contrib = hData.contribution_moyenne_piliers_eur || {};
  const entries = Object.entries(contrib);
  const maxAbs = Math.max(1, ...entries.map(([, v]) => Math.abs(v)));

  const shortName = (PROFILE_LABELS[state.profile] || state.profile).split("—")[0].trim();
  document.getElementById("pbar-panel-title").textContent = `Piliers (${shortName} · ${state.horizon})`;
  document.getElementById("pbar-total-badge").textContent = fmtEur(hData.gain_moyen_eur);

  const barsEl = document.getElementById("pillar-bars");
  barsEl.innerHTML = entries
    .map(([k, val]) => {
      const pct = Math.min(100, (Math.abs(val) / maxAbs) * 100);
      const fillCls = k === "P2_Turf_PMU" ? "pbar-fill turf" : val <= 0 ? "pbar-fill muted" : "pbar-fill";
      return `
        <div class="pbar-row">
          <div class="pbar-label">${escapeHtml(PILIER_BAR_LABELS[k] || k)}</div>
          <div class="pbar-track"><div class="${fillCls}" style="width:${pct.toFixed(1)}%"></div></div>
          <div class="pbar-val ${val > 0 ? "val-pos" : ""}">${fmtEur(val)}</div>
        </div>
      `;
    })
    .join("");

  const scaling = computeScaling(state.capital);
  if (!scaling) return;
  const { turfCap, promoCap, sportsMilieux, totalMonthly } = scaling;
  const cap = state.capital;

  document.getElementById("capital-readout").textContent = `${cap.toLocaleString("fr-FR")} €`;
  document.getElementById("scale-cap-label").textContent = `${cap.toLocaleString("fr-FR")} €`;
  document.getElementById("scale-monthly").textContent = `${fmtEur(totalMonthly)}/mois`;
  document.getElementById("scale-sports").textContent = fmtEur(sportsMilieux);
  document.getElementById("scale-turf-promos").textContent = fmtEur(turfCap + promoCap);

  const pfEl = document.getElementById("pinnfeed-status");
  if (cap >= 2000) {
    pfEl.className = "pinnfeed-note paid";
    pfEl.innerHTML = `<span><strong>Seuil PinnFeed atteint (≥ 2 000 €)</strong> — L'abonnement 49 USD/mois (~45 €) représente &lt; 34 % du flux Sports+Milieux (${fmtEur(sportsMilieux)}/mois) et se rentabilise.</span><button type="button" class="info-btn" data-info="sim_pinnfeed" aria-label="Explication : Seuil PinnFeed">i</button>`;
  } else {
    pfEl.className = "pinnfeed-note free";
    pfEl.innerHTML = `<span><strong>Flux gratuit Sniper 2 phases optimal (&lt; 2 000 €)</strong> — Gardez 0 € d'abonnement tant que Sports+Milieux reste sous ~135 €/mois.</span><button type="button" class="info-btn" data-info="sim_pinnfeed" aria-label="Explication : Seuil PinnFeed">i</button>`;
  }
}

function renderSimulationTable() {
  const sims = state.data?.portefeuille_1000eur?.simulations_1000eur;
  if (!sims) return;

  const hLabelMap = { "30j": "Horizon 30 jours", "180j": "Horizon 180 jours", "365j": "Horizon 365 jours" };
  document.getElementById("tbl-horizon-label").textContent = hLabelMap[state.horizon] || state.horizon;

  const order = [
    "Profil_B_Optimal_Max_Sharpe",
    "Profil_A_Prudent_Jour1",
    "Profil_B_Stress_Turf_30pct",
    "Profil_C_Croissance_Composee",
    "Benchmark_P2_Turf_Seul",
    "Benchmark_P1_Seul",
  ];

  const tbody = document.getElementById("sim-table-body");
  tbody.innerHTML = order
    .map((key) => {
      const h = sims[key].horizons[state.horizon];
      const highlight = key === state.profile ? "row-highlight" : "";
      return `
        <tr class="${highlight}" data-pick-profile="${key}" style="cursor:pointer;">
          <td data-label="Profil"><strong>${escapeHtml(PROFILE_LABELS[key] || key)}</strong></td>
          <td data-label="Gain Moy." class="num ${h.gain_moyen_eur > 0 ? "val-pos" : "val-neg"}">${fmtEur(h.gain_moyen_eur)}</td>
          <td data-label="Médiane" class="num">${fmtEur(h.gain_median_eur)}</td>
          <td data-label="IC 90 %" class="num">[${fmtEur(h.p5_eur)} ; ${fmtEur(h.p95_eur)}]</td>
          <td data-label="P(> 0)" class="num">${fmtRawPct(h.proba_positif * 100, false)}</td>
          <td data-label="DD Méd / P95" class="num">${fmtEur(h.dd_max_median_eur, false)} / <span class="val-warn">${fmtEur(h.dd_max_p95_eur, false)}</span></td>
          <td data-label="Sharpe" class="num"><strong>${h.sharpe_moyen.toLocaleString("fr-FR", { minimumFractionDigits: 3, maximumFractionDigits: 3 })}</strong></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("tr[data-pick-profile]").forEach((tr) => {
    tr.addEventListener("click", () => {
      state.profile = tr.dataset.pickProfile;
      document.getElementById("sim-profile-select").value = state.profile;
      renderPillarBarsAndScaling();
      renderSimulationTable();
    });
  });
}

// ============================================================================
// 5. Chapitre 02 : 6 Piliers & Matrice de Corrélation
// ============================================================================
function renderPillarDetail() {
  const card = document.getElementById("pillar-detail-card");
  if (!card || !state.data) return;

  const p = state.data.piliers;
  const p1 = p.P1_value_sports.jouee_60s_kelly_1_8;
  const p2 = p.P2_turf_pmu;
  const p3 = p.P3_props_us;
  const p4 = p.P4_euria_milieux;
  const p56 = p.P5_P6_boosts_lab;

  const views = {
    P1: {
      title: "Pilier 1 · Value Betting Pré-Match ANJ (≤ 60 s & Sniper 2 Phases)",
      badge: `ROI OOS ${fmtPct(p1.oos_post_20_11.roi)} · CLV +3,53 %`,
      badgeCls: "tag-ok",
      infoKey: "pilier_p1",
      desc: "Pinnacle Sniper 2 phases (/matchups/{id}/markets/straight) + Matchbook/Smarkets + Polymarket en corroboration uniquement. Exclusion automatique > 60 s sans confirmation et garde Anti-Steam.",
      stats: [
        { k: "P1 Full (343 paris joués)", v: `${fmtPct(p1.full.roi)} (${fmtEur(p1.full.gain)})`, info: "p1_oos" },
        { k: "OOS Post-20/11 (31 paris)", v: `${fmtPct(p1.oos_post_20_11.roi)} · CLV +3,5 %`, info: "p1_oos" },
        { k: "VPS Déc. P3 (18 paris)", v: `${fmtPct(p1.p3_vps_dec.roi)} · CLV +3,4 %`, info: "p1_oos" },
        { k: "Dispersion Books ANJ", v: `PMU +21,8 % · Unibet +22,3 %`, info: "p1_books" },
      ],
      tableTitle: "Répartition historique Pilier 1 par bookmaker ANJ (343 paris joués)",
      tableHead: ["Bookmaker", "Paris", "Mises €", "Gain €", "ROI", "CLV Match"],
      tableRows: Object.entries(p1.par_bookmaker).map(([b, r]) => [
        b,
        String(r.n),
        fmtEur(r.mises, false),
        fmtEur(r.gain),
        fmtPct(r.roi),
        fmtPct(r.clv_match),
      ]),
    },
    P2: {
      title: "Pilier 2 · Turf PMU Parimutuel (specialisation=INTERNET)",
      badge: `Holdout 24–25 : +10 % à +21 %`,
      badgeCls: "tag-warn",
      infoKey: "pilier_p2",
      desc: "Modèle Benter 30 variables + Harville escompté (λ₂=0,76, λ₃=0,62). Porte 1 obligatoire de 4 semaines en observation paper T-2 / T-1 sur Contabo avant tout euro réel.",
      stats: [
        { k: "Couplé Gagnant ≥ 1,30 (Holdout)", v: "+15,0 % ROI (z 3,7)", info: "p2_gate" },
        { k: "Couplé Placé ≥ 1,30 (Holdout)", v: "+10,0 % ROI (z 3,2)", info: "p2_harville" },
        { k: "Portefeuille 22/j (2026 final)", v: "+18,72 % (4 722 paris)", info: "p2_gate" },
        { k: "Décote prudente simulée", v: "−50 % sur l'edge final", info: "p2_gate" },
      ],
      tableTitle: "Comparatif Stratégies Turf (2026 Walk-Forward vs Holdout 2024–25 Pools Finaux)",
      tableHead: ["Stratégie", "Paris 2026", "ROI 2026", "Holdout 24–25", "T-2 (−50 %)", "Verdict"],
      tableRows: [
        ["couple_CG_1.30", String(p2.strategies["couple_CG_1.30"].n_paris_2026), fmtPct(p2.strategies["couple_CG_1.30"].roi_2026), "+15,0 % (z 3,7)", "+7,5 %", "Garder après Porte 1"],
        ["couple_CP_1.30", String(p2.strategies["couple_CP_1.30"].n_paris_2026), fmtPct(p2.strategies["couple_CP_1.30"].roi_2026), "+10,0 % (z 3,2)", "+5,0 %", "Garder après Porte 1"],
        ["sp_P_1.05", String(p2.strategies["sp_P_1.05"].n_paris_2026), fmtPct(p2.strategies["sp_P_1.05"].roi_2026), "+11,0 % (z 2,4)", "+5,5 %", "Garder (2–5 €)"],
        ["sp_G_1.10", String(p2.strategies["sp_G_1.10"].n_paris_2026), fmtPct(p2.strategies["sp_G_1.10"].roi_2026), "+21,0 % (z 1,9)", "+10,5 %", "Dispersé · 2 € max"],
        ["placemod_P_trot", String(p2.strategies.placemod_P_trot.n_paris_2026), fmtPct(p2.strategies.placemod_P_trot.roi_2026), "+0,6 % (z 0,5)", "+0,3 %", "REJETÉ (Surajusté)"],
        ["steam_G / favori_P", "36 011", "−8,8 % / −7,0 %", "N/A", "< 0 %", "BANNIS"],
      ],
    },
    P3: {
      title: "Pilier 3 · Props Joueurs NBA & NHL (Consensus US Strict)",
      badge: `props_us : ${fmtPct(p3.cotes_lab_props_us.roi)} (n=16)`,
      badgeCls: "tag-warn",
      infoKey: "pilier_p3",
      desc: "Croisement FanDuel Ohio + DraftKings New Jersey + Pinnacle via Contabo US vs Kambi/PMU/Unibet. Risque de limitation ANJ maximal : exiger consensus exact US et exclure les buteurs foot.",
      stats: [
        { k: "cotes-value props papier (148)", v: `CLV +3,23 %`, info: "pilier_p3" },
        { k: "cotes-lab props_us (16 réglés)", v: `${fmtPct(p3.cotes_lab_props_us.roi)} (${fmtEur(p3.cotes_lab_props_us.gain)})`, info: "pilier_p3" },
        { k: "Espérance 1 000 € (Profil B)", v: `+9,3 € / mois (Kelly ⅛)`, info: "kpi_profil_b" },
        { k: "Buteurs Football ANJ", v: "EXCLUS (20–30 % vig)", info: "pilier_p3" },
      ],
    },
    P4: {
      title: "Pilier 4 · Milieux Euria Phase A & Dynamiques Freeroll",
      badge: `Exact Pinnacle : ${fmtPct(p4.pinnacle_exact_ev_pos_upm.roi_100)}`,
      badgeCls: "tag-ok",
      infoKey: "pilier_p4",
      desc: "Audit de 19 730 épisodes : on jette définitivement la loi normale (−384,8 €) pour ne garder que la Phase A (¼ Kelly, risque hors ≤ 1,5 % BR & ≥ −20 €) sur 2 lignes exactes + Poisson Foot calibré.",
      stats: [
        { k: "Normale non calibrée (206 m.)", v: `${fmtPct(p4.normale_non_calibree_upm.roi_100)} (${fmtEur(p4.normale_non_calibree_upm.gain_eur)})`, info: "piege_13" },
        { k: "Pinnacle 2 lignes EV>0 (14 m.)", v: `${fmtPct(p4.pinnacle_exact_ev_pos_upm.roi_100)} (${fmtEur(p4.pinnacle_exact_ev_pos_upm.gain_eur)})`, info: "pilier_p4" },
        { k: "Phase A Stricte (1/match)", v: `${fmtPct(p4.phase_a_stricte_upm.roi_100)} (DD 16,4 €)`, info: "pilier_p4" },
        { k: "Corrélation vs P1 / P2", v: `−0,228 / −0,211 (amortisseur)`, info: "matrice_corr" },
      ],
    },
    P5: {
      title: "Pilier 5 · Football Early Payout +2 & Modèles Dérivés Ancrés",
      badge: `EP+2 : +1,5 % à +4 % edge`,
      badgeCls: "tag-ok",
      infoKey: "pilier_p5",
      desc: "Exploite l'EP+2 inclus gratuitement chez Winamax (1N2) et Betclic (EarlyWin +2) via DP Dixon-Coles ancrée sur Pinnacle, ainsi que Markov Tennis corrigé Best-of-3 / Best-of-5.",
      stats: [
        { k: "regles_speciales (cotes-lab)", v: `${fmtPct(p56.cotes_lab_live.regles_speciales.roi)} (n=3)`, info: "pilier_p5" },
        { k: "Tennis Abandon signe > 2,0", v: `CORRIGÉ / BLOQUÉ > 1,90`, info: "piege_16" },
        { k: "Markov Grand Chelem Bo5", v: `CORRIGÉ (AO/RG/Wimb/USO)`, info: "piege_15" },
        { k: "Opposition frontale 1N2", v: `INTERDITE (−180e-4 log-loss)`, info: "piege_12" },
      ],
    },
    P6: {
      title: "Pilier 6 · Freebets SNR, Défis, Boosts Couverts & Grilles",
      badge: `+15,5 € / mois à 1 000 €`,
      badgeCls: "tag-info",
      infoKey: "pilier_p6",
      desc: "Cashflow mécanique presque sans variance : Freebets SNR (70–75 % valeur), boosts uniquement si couverts arithmétiquement (1/c + Σ 1/couv < 1), et grilles limitées aux reports Winamax ≥ 2 000 €.",
      stats: [
        { k: "979 Boosts à l'aveugle", v: `−6,6 % ROI (−641,5 €)`, info: "piege_11" },
        { k: "95 Boosts filtrés récents", v: `${fmtPct(p56.cotes_value_boosts_95.roi)} (${fmtEur(p56.cotes_value_boosts_95.gain)})`, info: "piege_11" },
        { k: "Grilles FDJ brutes (222)", v: `−89,95 % ROI → Reports seuls`, info: "repo_cotes_lab" },
        { k: "Boosts Couverts & Défis", v: `+15,5 € / mois estimé`, info: "pilier_p6" },
      ],
    },
  };

  const cur = views[state.activePillar] || views.P1;
  let subTableHtml = "";
  if (cur.tableRows) {
    subTableHtml = `
      <div tabindex="0" role="region" aria-label="${escapeHtml(cur.tableTitle)}" class="table-wrapper" style="margin-top: 1rem;">
        <table class="ledger-table">
          <caption>${escapeHtml(cur.tableTitle)}</caption>
          <thead><tr>${cur.tableHead.map((h) => `<th>${escapeHtml(h)}</th>`).join("")}</tr></thead>
          <tbody>
            ${cur.tableRows
              .map(
                (row) =>
                  `<tr>${row
                    .map((cell, i) => `<td data-label="${escapeHtml(cur.tableHead[i])}" class="${i > 0 ? "mono" : ""}">${escapeHtml(cell)}</td>`)
                    .join("")}</tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  card.innerHTML = `
    <div class="panel-head">
      <h3 class="panel-title with-info">
        <span>${escapeHtml(cur.title)}</span>
        <button type="button" class="info-btn" data-info="${cur.infoKey}" aria-label="Explication détaillée ${escapeHtml(state.activePillar)}">i</button>
      </h3>
      <span class="tag ${cur.badgeCls}">${escapeHtml(cur.badge)}</span>
    </div>
    <p style="font-size: 0.88rem; color: var(--ink-secondary); margin: 0;">${escapeHtml(cur.desc)}</p>
    <div class="pillar-stats-grid">
      ${cur.stats
        .map(
          (st) => `
          <div class="stat-box">
            <div class="stat-k">
              <span>${escapeHtml(st.k)}</span>
              <button type="button" class="info-btn" data-info="${st.info}" aria-label="Explication : ${escapeHtml(st.k)}">i</button>
            </div>
            <div class="stat-v">${escapeHtml(st.v)}</div>
          </div>`
        )
        .join("")}
    </div>
    ${subTableHtml}
  `;
}

function renderCorrelationMatrix() {
  const el = document.getElementById("corr-matrix");
  const corrData = state.data?.portefeuille_1000eur?.correlations_empiriques;
  if (!el || !corrData) return;

  const short = {
    P1_Value_Sports: "P1 Value",
    P2_Turf_PMU: "P2 Turf",
    P3_Props_US: "P3 Props",
    P4_Euria_Milieux: "P4 Euria",
  };
  const keys = corrData.piliers;

  let html = `<div class="corr-head">Paire</div>` + keys.map((k) => `<div class="corr-head">${short[k]}</div>`).join("");
  for (const r of keys) {
    html += `<div class="corr-row-label">${short[r]}</div>`;
    for (const c of keys) {
      const val = corrData.correlations[r][c];
      const days = corrData.jours_chevauchement[r][c];
      if (r === c) {
        html += `<div class="corr-cell corr-diag">1,00<br><span style="font-size:0.66rem;">(${days} j)</span></div>`;
      } else {
        const cls = val < 0 ? "corr-neg" : "corr-pos";
        const s = (val > 0 ? "+" : "−") + Math.abs(val).toFixed(3).replace(".", ",");
        html += `<div class="corr-cell ${cls}">${s}<br><span style="font-size:0.66rem; font-weight:400;">(${days} j)</span></div>`;
      }
    }
  }
  el.innerHTML = html;
}

// ============================================================================
// 6. Chapitre 03 : Cartes Audit des 7 Dépôts
// ============================================================================
const REPOS_AUDIT = [
  {
    id: "cotes-value",
    cat: "core",
    infoKey: "repo_cotes_value",
    role: "Cœur Production & Gouvernance",
    badge: "Base Principale",
    badgeCls: "tag-ok",
    dataSpan: "8 064 paris · 05/10 → 08/12/2026",
    oos: "OOS post-20/11 : CLV +3,53 % · Témoin 14/11 : +2,92 % (p=0,001)",
    keep: "simulation.py, cloture_figee, clv_jouable (+3m), controle.py, derive.py, pulsescore.py + règlements ANJ, relais Supabase, daemon 60 s, Pushover.",
    drop: "Client bulk Pinnacle caché 905 s remplacé par Sniper 2 phases (≤ 30 s) ; vieux labo 97 stratégies ; cotes boostées non couvertes.",
  },
  {
    id: "valedge-fr",
    cat: "core",
    infoKey: "repo_valedge_fr",
    role: "Ingénierie Temps Réel & Cloudflare Edge",
    badge: "Accélérateur Latence",
    badgeCls: "tag-ok",
    dataSpan: "11 flux · Workers / D1 / KV",
    oos: "Zero-cache /index.html + Sniper /markets/straight (≤ 30 s)",
    keep: "Pinnacle Sniper 2 phases, split récursif Kambi PMU à 1 950 offres, fix NHL OT/SO + Basket QT1, déduplication Unibet/PSEL, Anti-Steam SQLite WAL 24 h.",
    drop: "Exécution isolée sur GitHub Actions 10 min (transférée sur Contabo 60 s).",
  },
  {
    id: "turf",
    cat: "core",
    infoKey: "repo_turf",
    role: "Pilier 2 · Turf PMU Parimutuel (0 Limitation)",
    badge: "Porte 1 Obligatoire",
    badgeCls: "tag-warn",
    dataSpan: "509k partants 2026 + 31k courses Holdout 24–25",
    oos: "Holdout 24–25 pools finaux : CG +15 % (z 3,7) · CP +10 % (z 3,2) · SP P +11 %",
    keep: "API PMU INTERNET, Benter LogitConditionnel 30 vars sans fuite, Harville escompté + vraie formule CP, simulation d'impact de mise, veille T-4/T-2/T-1.",
    drop: "Simple Gagnant forme (+0,4 %), placemod_P_trot (surajusté +0,6 % OOS), ZEturf (−8/−13 %), steam PMU (−8,8 %).",
  },
  {
    id: "cotes-lab",
    cat: "rd",
    infoKey: "repo_cotes_lab",
    role: "Modèles Dérivés, Props US & Règles Spéciales",
    badge: "4 Bugs Patchés",
    badgeCls: "tag-info",
    dataSpan: "562 paris papier · 07–08/12/2026",
    oos: "props_us : +26,99 % (16 réglés) · regles_speciales EP+2 : +35,77 % (3)",
    keep: "Dixon-Coles (EP+2 DP + dérivés), Markov Tennis (corrigé Bo5), Props US (FanDuel/DK + NegBin), reports Winamax ≥ 2 000 €, Betfair Irlande.",
    drop: "Bug Harville 1re place, bug Tennis Abandon >2,0, tables COMBO_BONUS gonflées, freebets comptés en cash, live_pauses 0-0 AH, grilles FDJ brutes (−89,95 %).",
  },
  {
    id: "Euria",
    cat: "rd",
    infoKey: "repo_euria",
    role: "Pilier 4 · Milieux +EV & Convertisseur Promos",
    badge: "Phase A Stricte",
    badgeCls: "tag-ok",
    dataSpan: "19 730 épisodes audités",
    oos: "Exact Pinnacle EV>0 : +9,68 % (14 m.) · Phase A stricte : +4,21 %",
    keep: "Régime Phase A (¼ Kelly, 1,5 % max hors-milieu, ≥ −20 €), dynamiques freeroll (hors ≥ 0), convertisseur Freebets SNR / Remboursé si perdant.",
    drop: "Loi normale mixte-sigma (−384,8 € / −4 σ), échelles cotes < 1,25 (68 % des pertes), Polymarket seul, Hockey Poisson.",
  },
  {
    id: "cotes-boostees",
    cat: "guard",
    infoKey: "repo_cotes_boostees",
    role: "Audit Boosts ANJ (6 Sites)",
    badge: "Filtre Couverts Seuls",
    badgeCls: "tag-bad",
    dataSpan: "979 boosts + 95 récents réglés",
    oos: "Global 979 : −6,6 % ROI (−641,5 €) · ≥ +30 % hausse : −33,1 % ROI",
    keep: "regle_auto.py (188/188 accord vs IA), parseur Nuxt SSR sans eval, boosts arithmétiquement couverts en arbitrage (1/c + Σ 1/couv < 1).",
    drop: "Tout boost non couvert à l'aveugle, modèle logistique sur prior book (Brier 0,2179), proxy résidentiel payant Bright Data.",
  },
  {
    id: "valuebet-fr",
    cat: "guard",
    infoKey: "repo_valuebet_fr",
    role: "Devig Python Stdlib & Preuve Limites Directes",
    badge: "Preuve Négative Vitale",
    badgeCls: "tag-bad",
    dataSpan: "4 712 marchés + 719 Turf OFFLINE",
    oos: "Sports directs sans Sniper : 0 pari · Turf OFFLINE : −2,0 % ROI (15,55 % vig)",
    keep: "valuebet/devig.py (4 méthodes power/shin/mult/add + robust) et tracking budget API propre.",
    drop: "Client Turf PMU OFFLINE sans specialisation=INTERNET et scan direct sur Unibet/NetBet sans Winamax/PMU ni Sniper.",
  },
];

function renderRepos() {
  const container = document.getElementById("repo-cards");
  if (!container) return;
  const list = state.repoFilter === "all" ? REPOS_AUDIT : REPOS_AUDIT.filter((r) => r.cat === state.repoFilter);
  container.innerHTML = list
    .map(
      (r, idx) => `
      <article class="repo-card ${idx === 0 && state.repoFilter === "all" ? "wide" : ""}">
        <div class="repo-top">
          <div>
            <a class="repo-name" href="https://github.com/Matttgic/${r.id}" target="_blank" rel="noopener">Matttgic/${r.id}</a>
            <span class="repo-role">${escapeHtml(r.role)}</span>
          </div>
          <div class="with-info">
            <span class="tag ${r.badgeCls}">${escapeHtml(r.badge)}</span>
            <button type="button" class="info-btn" data-info="${r.infoKey}" aria-label="Audit détaillé ${r.id}">i</button>
          </div>
        </div>
        <div class="mono" style="font-size:0.77rem; color:var(--ink-secondary);">
          <strong>${escapeHtml(r.dataSpan)}</strong> · ${escapeHtml(r.oos)}
        </div>
        <div class="repo-split">
          <div>
            <span class="repo-col-label"><span class="dot dot-ok"></span> À conserver / unifier</span>
            <div>${escapeHtml(r.keep)}</div>
          </div>
          <div>
            <span class="repo-col-label"><span class="dot dot-bad"></span> Corrigé / éliminé</span>
            <div>${escapeHtml(r.drop)}</div>
          </div>
        </div>
      </article>
    `
    )
    .join("");
}

// ============================================================================
// 7. Chapitre 04 : Simulateur Pushover 6 Scénarios + Boutons 1-Tap
// ============================================================================
const PUSH_SCENARIOS = {
  niv1_value: {
    cls: "prio-1",
    prio: "priority = 1 · son : cashregister (bypass heures calmes)",
    ttl: "TTL : coup d'envoi · verif_unibet.py OK (cote confirmée)",
    title: "PMU Sport +9,4 % · Zverev vs Fritz (ATP)",
    body: "Sélection : Victoire Zverev @ 2,18 (PMU Sport)\nPrix juste Pinnacle : 1,99 (devig Power · Sniper Age 18 s)\nSources : Pinnacle + Matchbook · Mise Kelly ⅛ : 14 € (arrondi 1 € sup.)\nLien direct : pmu.fr/sport/... · ID #EV-8841",
  },
  niv1_freeroll: {
    cls: "prio-1",
    prio: "priority = 1 · son : cashregister (freeroll certifié)",
    ttl: "TTL : 1h 40m · Anti-Steam WAL OK",
    title: "MILIEU FREEROLL Euria · Euroleague Total",
    body: "Jambe 1 : Over 163,5 @ 1,94 (Winamax · 25 €)\nJambe 2 : Under 166,5 @ 1,98 (Unibet · 24 €)\nRisque hors-milieu : +1,20 € garanti (hors >= 0 !)\nGain si tombe 164 / 165 / 166 : +49,00 €",
  },
  niv0_props: {
    cls: "",
    prio: "priority = 0 · son : pushover (heures calmes respectées)",
    ttl: "TTL : coup d'envoi · Consensus US 3/3 exact",
    title: "PROPS NBA +11,8 % · J. Brunson Points +27,5",
    body: "Unibet/PSEL : Over 27,5 @ 1,92 (flux LVS unique)\nRéf US (Contabo) : Pinnacle 1,73 / FanDuel 1,71 / DraftKings 1,72\nMise recommandée : 10 € (plafond anti-limitation ANJ)\nAttention : 0 surebet Unibet/PSEL autorisé",
  },
  niv0_turf: {
    cls: "prio-turf",
    prio: "priority = 0 · son : bike (actif après Porte 1)",
    ttl: "TTL STRICT = 90 s (expire avant le départ !)",
    title: "TURF T-1 min · R1C4 Vincennes · Couplé Placé ≥ 1,30",
    body: "Paire modèle Benter + Harville : 4 – 9 (probable 6,40)\nRatio valeur calculée / probable PMU INTERNET : 1,38\nPool actuel : 41 % posé à T-1 · Mise plate stricte : 2 €\nLien PMU : turf.pmu.fr/programme/R1C4",
  },
  niv_recap: {
    cls: "prio-quiet",
    prio: "priority = −1 · son : none (silencieux 07h45)",
    ttl: "Compilation nocturne 01h00–07h45 Paris",
    title: "Récap Matinal 07h45 · Contabo & 3 Opportunités Vivantes",
    body: "Nuit : 14 values ≤ 60 s collectées · 3 toujours > cote_min_jeu :\n• Unibet Basket AH +5,8 % @ 1,95 (mise 11 €)\n• Winamax Grille 7 report 4 200 € (deadline 19h45)\n• Défi hebdo Unibet : 1 palier restant (EV +7,4 €)",
  },
  niv_limite: {
    cls: "prio-quiet",
    prio: "priority = −1 · son : none (détection auto ANJ)",
    ttl: "Seuil déclenché : ≥ 3 plafonds & ≥ 30 %",
    title: "Alerte Limitation ANJ · Betclic Props / Tennis",
    body: "Vos réponses 1-tap sur Betclic montrent 4 / 11 paris « Plafonné » (36,4 %).\nAction auto appliquée :\n• Seuil minimum Betclic relevé à ≥ 10 % (hors sniper)\n• Props joueurs routés prioritairement vers Unibet / Winamax",
  },
};

function renderPushScenario() {
  const sc = PUSH_SCENARIOS[state.pushScenario] || PUSH_SCENARIOS.niv1_value;
  document.getElementById("push-meta-prio").textContent = sc.prio;
  document.getElementById("push-meta-ttl").textContent = sc.ttl;
  document.getElementById("push-title-text").textContent = sc.title;
  document.getElementById("push-body-text").textContent = sc.body;
  const box = document.getElementById("push-notif-box");
  box.className = `push-notif ${sc.cls}`;
  document.getElementById("push-tap-feedback").textContent = "";
  document.querySelectorAll(".push-action-pill").forEach((b) => b.classList.remove("selected"));
}

// ============================================================================
// 8. Chapitre 05 : Les 22 Pièges & Bugs (Données exactes docs/PIEGES_ET_BUGS.md)
// ============================================================================
const PITFALLS = [
  { id: 1, key: "piege_01", cat: "stat", title: "Clôture Pinnacle figée (cache 905 s)", source: "cotes-value", impact: "Gonflait la CLV déc. de +1,4 % à +3,3 % (97 % figées < 5 min)", fix: "Exclure si écart < 0,1 % et Δt < 1 200 s (20 min)." },
  { id: 2, key: "piege_02", cat: "stat", title: "Sélection sur prix sharp périmé (> 60 s)", source: "cotes-value", impact: "CLV 60–120 s = −3,7 % ; > 120 s = −2,4 % (vs +3,5 % ≤ 60 s)", fix: "Exiger age_pinnacle <= 60 s (Sniper 2 phases) ou ≥ 2 sources." },
  { id: 3, key: "piege_03", cat: "stat", title: "CLV détection vs clv_jouable (+3 min)", source: "cotes-value", impact: "30 % meurent ≤ 1 min, 55 % ≤ 2 min (~0,5 pt/min perdu)", fix: "Relire cote_jouable à +180 s ; Betclic ≥ 10 % (≥ 6 % sniper)." },
  { id: 4, key: "piege_04", cat: "stat", title: "Contre-steam FR (cote FR en hausse récente)", source: "cotes-value + valedge", impact: "CLV = −3,5 % post-20/11 (P3 : −6,3 %)", fix: "Garde Anti-Steam SQLite WAL bloquant +1,5 % / 10 min." },
  { id: 5, key: "piege_05", cat: "stat", title: "Surajustement / Tests multiples (12 319 règles)", source: "cotes-value + turf", impact: "Top 10/50 règles font −2,0 %/−2,3 % OOS ; placemod_P_trot +0,6 %", fix: "Geler avant OOS + Holm/Bonferroni ; zéro réoptimisation glissante." },
  { id: 6, key: "piege_06", cat: "stat", title: "Corrélation intra-match / intra-journée", source: "cotes-value + Euria", impact: "Sous-estime l'IC de 39 % (~2,07 paris/match ou 60 milieux/match)", fix: "1 meilleur EV/match en Euria ; CLV & IC clusterisés par match/jour." },
  { id: 7, key: "piege_07", cat: "stat", title: "Lookahead sources & auto-confirmation Consensus", source: "cotes-value", impact: "+28 paris fantômes (+60 €) et Consensus/Poly (−19,5 %)", fix: "Ne compter que REFERENCES_JOUEES connues à t_decision." },
  { id: 8, key: "piege_08", cat: "stat", title: "Biais favori-outsider (FLB) sur cotes > 5,0", source: "cotes-value + turf", impact: "Cotes 5–10 = −40/−80 % ROI ; Turf 51+ = −45,9 % ROI", fix: "Plafonner value simples ≤ 5,0 (6,0 sniper) ; Power turf α≈1,07." },
  { id: 9, key: "piege_09", cat: "stat", title: "Argent tardif PMU (pools finaux vs T-2/T-1)", source: "turf + valuebet-fr", impact: "23 % du pool posé à T-4, 41 % à T-1 ; T-30 = −16 % ROI", fix: "Agir à T-2/T-1, haircut −50 %, mise 2–5 €, Porte 1 (4 sem.)." },
  { id: 10, key: "piege_10", cat: "stat", title: "Polymarket seul & faux matchings homonymes", source: "cotes-value", impact: "Poly seul = −39 % ROI (CD Recoleta ≠ Deportes Recoleta)", fix: "Corroboration uniquement + parité genre/réserves/préfixes." },
  { id: 11, key: "piege_11", cat: "stat", title: "Illusion des cotes boostées & hausse inversée", source: "cotes-boostees", impact: "979 boosts = −6,6 % ROI ; hausse ≥ +30 % = −33,1 % ROI", fix: "Boosts uniquement si 100 % couverts ou EV Pinnacle ≥ +5 %." },
  { id: 12, key: "piege_12", cat: "stat", title: "Modèles DC / Elo autonomes vs Pinnacle 1N2", source: "cotes-value", impact: "Perd −180 à −208×10⁻⁴ log-loss et −6,1 % ROI (174k matchs)", fix: "Ne pricer que les dérivés absents chez Pinnacle en ancrant sur Pinnacle." },
  { id: 13, key: "piege_13", cat: "bug", title: "Loi normale Euria mixte-sigma + FACTEUR_SIGMA", source: "Euria / cotes-value", impact: "−11,1 % ROI (−4,0 σ) sur 12 275 milieux ; queues ×5–8", fix: "Bannir normale & échelles < 1,25 ; Phase A sur exact Pinnacle." },
  { id: 14, key: "piege_14", cat: "bug", title: "Harville appliqué avant la 1ʳᵉ place", source: "cotes-lab", impact: "p**gamma avant rang 1 faussait toutes marginales", fix: "Garder p_i intact au rang 1 ; escompter rangs 2 et 3 seulement." },
  { id: 15, key: "piege_15", cat: "bug", title: "Tennis Markov codé en dur à best_of=3", source: "cotes-lab", impact: "Grands Chelems ATP (5 sets) calculés comme 3 sets", fix: "Détecter les 4 Grands Chelems hommes et passer best_of=5." },
  { id: 16, key: "piege_16", cat: "bug", title: "Bonus Tennis Abandon +0,018 de signe faux > 2,0", source: "cotes-lab", impact: "Formule exacte r/2×(2−c) devient négative dès cote > 2,00", fix: "Utiliser formule exacte et bloquer dès cote > 1,90." },
  { id: 17, key: "piege_17", cat: "bug", title: "Table COMBO_BONUS gonflée & Freebets en cash", source: "cotes-lab", impact: "Débitait −10 € cash sur freebet perdant ; bonus irréalistes", fix: "Grille réelle par book ANJ + comptabilité SNR (perte cash 0 €)." },
  { id: 18, key: "piege_18", cat: "bug", title: "Fenêtre steam_tardif tronquée à 25–30 min", source: "cotes-lab", impact: "_MAX_SNAPSHOTS=6 ne gardait que 25 min au lieu de 120 min", fix: "SQLite WAL 24 h sur Contabo ou _MAX_SNAPSHOTS >= 36." },
  { id: 19, key: "piege_19", cat: "bug", title: "Handicap Live Foot 0-0 & \"timeout\" en pause", source: "cotes-lab", impact: "Score remis à 0-0 chez Pinnacle vs final FR ; pauses factices", fix: "Exclure AH live non-raz, retirer timeout, latence < 15 s." },
  { id: 20, key: "piege_20", cat: "bug", title: "Survivance CLV Turf gagnants & UTC+1 fixe", source: "cotes-lab", impact: "Clôture écrite uniquement sur classés ; décalage été 22h–00h", fix: "Clôture sur tous les partants + ZoneInfo('Europe/Paris')." },
  { id: 21, key: "piege_21", cat: "bug", title: "ESPN OT sur TEMPS_REG, Kambi 2000 & NHL SO", source: "cotes-lab + cotes-value", impact: "Prolongation cassait 1N2 ; ~740 props NBA coupés à 2 000", fix: "NHL Official API + bissection Kambi 1 950 + regex _OT_INCL_RE." },
  { id: 22, key: "piege_22", cat: "bug", title: "PMU Turf OFFLINE (15,55 % vig) & Unibet/PSEL doublé", source: "valuebet-fr + cotes-value", impact: "Prélèvement +3 pts ; faux surebets & double mise LVS", fix: "Exiger specialisation=INTERNET ; fusionner unibet_psel." },
];

function renderPitfalls() {
  const grid = document.getElementById("pitfalls-grid");
  if (!grid) return;

  const q = state.pitfallQuery.trim().toLowerCase();
  const list = PITFALLS.filter((p) => {
    if (state.pitfallCat !== "all" && p.cat !== state.pitfallCat) return false;
    if (!q) return true;
    return `${p.title} ${p.source} ${p.impact} ${p.fix}`.toLowerCase().includes(q);
  });

  if (list.length === 0) {
    grid.innerHTML = `<div class="surface" style="grid-column: 1 / -1;">Aucun piège ne correspond à « ${escapeHtml(state.pitfallQuery)} ». Essayez « Pinnacle », « Turf » ou « Harville ».</div>`;
    return;
  }

  grid.innerHTML = list
    .map(
      (p) => `
      <article class="pitfall-card">
        <div class="pitfall-top">
          <div>
            <div class="pitfall-meta"><span class="dot ${p.cat === "stat" ? "dot-warn" : "dot-bad"}"></span> #${String(p.id).padStart(2, "0")} · ${p.cat === "stat" ? "Biais" : "Bug"}</div>
            <div class="pitfall-title">${escapeHtml(p.title)}</div>
          </div>
          <button type="button" class="info-btn" data-info="${p.key}" aria-label="Explication piège ${p.id}">i</button>
        </div>
        <div class="pitfall-impact">${escapeHtml(p.impact)} <span style="color:var(--ink-muted);">(${escapeHtml(p.source)})</span></div>
        <div class="pitfall-fix"><strong>Correctif :</strong> ${escapeHtml(p.fix)}</div>
      </article>
    `
    )
    .join("");
}

// ============================================================================
// 9. Chapitre 06 : Jour 1 & Feuille de Route Capital + Chapitre 07 : Prompt
// ============================================================================
function renderDay1AndRoadmap() {
  const pf = state.data?.portefeuille_1000eur;
  if (!pf) return;

  document.getElementById("day1-table-body").innerHTML = pf.repartition_jour1_1000eur
    .map(
      (r) => `
      <tr>
        <td data-label="Compte"><strong>${escapeHtml(r.bookmaker)}</strong></td>
        <td data-label="Dépôt €" class="num">${fmtEur(r.montant_eur, false, 0)}</td>
        <td data-label="Part" class="num">${r.part_pct} %</td>
        <td data-label="Rôle">${escapeHtml(r.role)}</td>
      </tr>
    `
    )
    .join("");

  document.getElementById("roadmap-table-body").innerHTML = pf.roadmap_capital
    .map(
      (r) => `
      <tr>
        <td data-label="Capital" class="num"><strong>${r.capital_eur.toLocaleString("fr-FR")} €</strong></td>
        <td data-label="Espérance / mois" class="num val-pos">${fmtEur(r.gain_mensuel_attendu_eur)}</td>
        <td data-label="Sports+Milieux" class="num">${fmtEur(r.sports_milieux_ep2_eur, false)}</td>
        <td data-label="Turf ≤5€" class="num">${fmtEur(r.turf_plafonne_5eur_max, false)}</td>
        <td data-label="Seuil API"><span class="tag ${r.capital_eur >= 2000 ? "tag-ok" : "tag-info"}">${escapeHtml(r.note)}</span></td>
      </tr>
    `
    )
    .join("");
}

function setupPromptStudio(text) {
  const viewer = document.getElementById("prompt-viewer");
  const linesCount = document.getElementById("prompt-lines-count");
  const copyBtn = document.getElementById("copy-prompt-btn");
  if (!viewer) return;

  viewer.textContent = text;
  if (linesCount) linesCount.textContent = String(text.split("\n").length);

  copyBtn?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    const prev = copyBtn.textContent;
    copyBtn.textContent = "Copié dans le presse-papier ✓";
    setTimeout(() => {
      copyBtn.textContent = prev;
    }, 2200);
  });
}

// ============================================================================
// 10. Routeur Multi-Pages, Sous-Onglets & Bilan Live / Historique
// ============================================================================
const PAGE_ORDER = ["accueil", "bilan", "simulateur", "piliers", "contabo", "audit", "plan"];

const LEGACY_HASH_MAP = {
  "chap-01": { page: "simulateur" },
  "chap-02": { page: "piliers" },
  "chap-03": { page: "audit", subtab: "repos" },
  "chap-04": { page: "contabo" },
  "chap-05": { page: "audit", subtab: "pieges" },
  "chap-06": { page: "plan", subtab: "jour1" },
  "chap-07": { page: "plan", subtab: "prompt" },
};

async function copyTextSafe(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (_) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
}

function setSubTab(group, subtab) {
  if (!group || !subtab) return;
  state.subtabs[group] = subtab;
  document.querySelectorAll(`[data-subtab-group="${group}"][data-subtab]`).forEach((btn) => {
    const isOn = btn.dataset.subtab === subtab;
    btn.classList.toggle("active", isOn);
    if (btn.getAttribute("role") === "tab") {
      btn.setAttribute("aria-selected", String(isOn));
    }
  });
  document.querySelectorAll(`[data-subpanel-group="${group}"][data-subpanel]`).forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.subpanel === subtab);
  });
}

function setActivePage(pageId, { updateHash = true, scrollTop = true } = {}) {
  const target = PAGE_ORDER.includes(pageId) ? pageId : "accueil";
  state.activePage = target;
  closePopover();

  document.querySelectorAll(".page-view[data-page]").forEach((sec) => {
    sec.classList.toggle("active", sec.dataset.page === target);
  });
  document.querySelectorAll("[data-page-tab]").forEach((tab) => {
    const isOn = tab.dataset.pageTab === target;
    tab.classList.toggle("active", isOn);
    tab.setAttribute("aria-selected", String(isOn));
  });

  if (updateHash && window.location.hash !== `#${target}`) {
    try {
      history.replaceState(null, "", `#${target}`);
    } catch (_) {
      window.location.hash = `#${target}`;
    }
  }
  if (scrollTop) {
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  if (target === "simulateur") {
    renderFanChart();
  } else if (target === "bilan" && state.liveBilan) {
    renderLiveEquitySvg(state.liveBilan?.sports_ledger?.all?.curve || []);
  }
}

function resolveRouteFromLocation() {
  const rawHash = (window.location.hash || "").replace(/^#/, "").trim();
  const params = new URLSearchParams(window.location.search);

  if (LEGACY_HASH_MAP[rawHash]) {
    const mapped = LEGACY_HASH_MAP[rawHash];
    if (mapped.subtab) setSubTab(mapped.page, mapped.subtab);
    setActivePage(mapped.page, { updateHash: false, scrollTop: false });
  } else if (PAGE_ORDER.includes(rawHash)) {
    setActivePage(rawHash, { updateHash: false, scrollTop: false });
  } else {
    setActivePage("accueil", { updateHash: false, scrollTop: false });
  }

  const journalAction = params.get("r");
  const journalBook = params.get("book");
  if (journalAction) {
    setActivePage("contabo", { updateHash: false, scrollTop: false });
    const fb = document.getElementById("push-tap-feedback");
    if (fb) {
      fb.textContent = `Lien Pushover 1-tap détecté (« ${journalAction} »${journalBook ? ` sur ${journalBook}` : ""}). Exécutez vos actions directement depuis Contabo / CLI.`;
    }
  }
}

function formatRelativeTimeFr(isoStr) {
  if (!isoStr) return "non synchronisé";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return String(isoStr);
  const diffMin = Math.round((Date.now() - dt.getTime()) / 60000);
  if (diffMin < 1) return "à l'instant";
  if (diffMin < 60) return `il y a ${diffMin} min`;
  const diffH = Math.round(diffMin / 60);
  if (diffH < 48) return `il y a ${diffH} h`;
  return dt.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

async function fetchLiveBilan(forceFresh = false) {
  if (state.liveRefreshing) return;
  state.liveRefreshing = true;
  const btn = document.getElementById("refresh-live-btn");
  if (btn) btn.textContent = "Sync…";

  const isLocal =
    ["localhost", "127.0.0.1", "::1"].includes(window.location.hostname) ||
    window.location.protocol === "file:";

  const urls = isLocal
    ? [forceFresh ? `./data/live_bilan.json?t=${Date.now()}` : "./data/live_bilan.json"]
    : [
        ...(forceFresh
          ? ["https://api.github.com/repos/Matttgic/edge-ultime/contents/live_bilan.json?ref=donnees"]
          : []),
        `https://raw.githubusercontent.com/Matttgic/edge-ultime/donnees/live_bilan.json?t=${
          forceFresh ? Date.now() : Math.floor(Date.now() / 60000)
        }`,
        "./data/live_bilan.json",
      ];

  try {
    for (const url of urls) {
      try {
        const headers = url.includes("api.github.com")
          ? { Accept: "application/vnd.github.raw+json" }
          : undefined;
        const resp = await fetch(url, { headers, cache: forceFresh ? "no-store" : "default" });
        if (!resp.ok) continue;
        const data = await resp.json();
        if (data && typeof data === "object") {
          state.liveBilan = data;
          renderLiveBilan();
          return;
        }
      } catch (_) {
        continue;
      }
    }
  } finally {
    state.liveRefreshing = false;
    if (btn) btn.textContent = "Rafraîchir";
  }
}

function renderLiveEquitySvg(curve) {
  const svg = document.getElementById("live-equity-svg");
  if (!svg) return;

  const W = 640;
  const H = 190;
  if (!Array.isArray(curve) || curve.length === 0) {
    svg.innerHTML = `
      <line x1="48" y1="115" x2="612" y2="115" stroke="var(--rule-light)" stroke-dasharray="3 3" />
      <text x="330" y="96" text-anchor="middle" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="11.5">
        Courbe P&amp;L en attente des premiers paris réglés (0 pari clôturé pour l'instant)
      </text>
    `;
    return;
  }

  const m = { top: 18, right: 24, bottom: 26, left: 56 };
  const pw = W - m.left - m.right;
  const ph = H - m.top - m.bottom;

  const vals = curve.flatMap((d) => [Number(d.profit_u || 0), Number(d.expected_u || 0), 0]);
  const minY = Math.min(-1, ...vals) - 0.5;
  const maxY = Math.max(1, ...vals) + 0.5;
  const n = Math.max(1, curve.length - 1);

  const xScale = (i) => m.left + (i / n) * pw;
  const yScale = (v) => m.top + ph - ((v - minY) / Math.max(0.1, maxY - minY)) * ph;

  const profitPath = "M " + curve.map((d, i) => `${xScale(i).toFixed(1)},${yScale(d.profit_u || 0).toFixed(1)}`).join(" L ");
  const evPath = "M " + curve.map((d, i) => `${xScale(i).toFixed(1)},${yScale(d.expected_u || 0).toFixed(1)}`).join(" L ");
  const zeroY = yScale(0).toFixed(1);
  const last = curve[curve.length - 1];
  const lx = xScale(curve.length - 1).toFixed(1);
  const ly = yScale(last.profit_u || 0).toFixed(1);

  svg.innerHTML = `
    <line x1="${m.left}" y1="${zeroY}" x2="${W - m.right}" y2="${zeroY}" stroke="var(--rule-mid)" stroke-dasharray="3 3" />
    <text x="${m.left - 8}" y="${Number(zeroY) + 4}" text-anchor="end" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">0 u</text>
    <path d="${evPath}" fill="none" stroke="var(--ink-muted)" stroke-width="1.4" stroke-dasharray="4 3" />
    <path d="${profitPath}" fill="none" stroke="var(--accent)" stroke-width="2.4" />
    <circle cx="${lx}" cy="${ly}" r="4" fill="var(--accent)" stroke="var(--bg-surface)" stroke-width="2" />
    <text x="${m.left}" y="${H - 6}" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">#1 (${escapeHtml(last.date || "")})</text>
    <text x="${W - m.right}" y="${H - 6}" text-anchor="end" fill="var(--accent)" font-family="var(--font-mono)" font-size="10">Cumul ${(last.profit_u >= 0 ? "+" : "") + Number(last.profit_u || 0).toFixed(2)} u</text>
  `;
}

function renderLiveBilan() {
  const data = state.liveBilan;
  if (!data) return;

  const srv = data.server || {};
  const cyclesDone = Number(srv.cycles_done || 0);
  const isLive = data.status === "live" && (cyclesDone > 0 || Boolean(srv.sports_heartbeat) || Boolean(srv.turf_heartbeat));
  const updatedDt = data.updated_at ? new Date(data.updated_at) : null;
  const ageMin = updatedDt && !Number.isNaN(updatedDt.getTime()) ? (Date.now() - updatedDt.getTime()) / 60000 : null;
  const isFresh = isLive && ageMin !== null && ageMin < 30;

  // Topbar pill & nav indicator
  const pill = document.getElementById("topbar-live-pill");
  const pillDot = document.getElementById("topbar-live-dot");
  const pillText = document.getElementById("topbar-live-text");
  const navDot = document.getElementById("nav-bilan-dot");
  if (pill && pillDot && pillText) {
    pill.className = `live-pill ${isFresh ? "online" : "offline"}`;
    pillDot.className = `dot ${isFresh ? "dot-ok" : "dot-warn"}`;
    pillText.textContent = isFresh
      ? `Contabo · Live (${cyclesDone} c.)`
      : isLive
        ? `Contabo · ${formatRelativeTimeFr(data.updated_at)}`
        : "Contabo · Attente synchro";
  }
  if (navDot) {
    navDot.className = `tab-dot ${isFresh ? "ok" : "warn"}`;
  }

  const updBadge = document.getElementById("live-updated-badge");
  if (updBadge) {
    updBadge.className = `tag ${isFresh ? "tag-ok" : "tag-info"}`;
    updBadge.textContent = data.updated_at ? `Synchro : ${formatRelativeTimeFr(data.updated_at)}` : "Synchro : non activée";
  }

  // Bandeau Accueil
  const accDot = document.getElementById("accueil-live-dot");
  const accTitle = document.getElementById("accueil-live-title");
  const accSub = document.getElementById("accueil-live-sub");
  const sportsAll = data.sports_ledger?.all || {};
  const kpis = sportsAll.kpis || {};
  const userKpis = data.user_bets?.kpis || {};
  const turf = data.turf_ledger || {};
  const opps = Array.isArray(data.current_opportunities) ? data.current_opportunities : [];

  if (accDot && accTitle && accSub) {
    accDot.className = `dot ${isFresh ? "dot-ok" : "dot-warn"}`;
    if (isLive) {
      const shb = srv.sports_heartbeat || {};
      accTitle.innerHTML = `Contabo actif — ${cyclesDone} cycles complétés · ${opps.length} opportunité(s) active(s)`;
      accSub.textContent = `Dernier scan ${formatRelativeTimeFr(data.updated_at)} · ${shb.matched_matches || 0} matchs croisés · Paper Sports : ${kpis.total || 0} paris · Turf T-1 : ${turf.gate1?.current_settled || 0}/100 (${String(turf.turf_mode || "paper").toUpperCase()}).`;
    } else {
      accTitle.innerHTML = `Statut Contabo : en attente de synchronisation vers la branche <code>donnees</code>`;
      accSub.innerHTML = `Votre bot scanne sur Contabo mais aucune mise n'est jouée automatiquement : activez <code>EDGE_GITHUB_TOKEN</code> sur le serveur pour remonter le live ici toutes les 5 min.`;
    }
  }

  // Status banner inside Bilan & Live
  const banner = document.getElementById("live-status-banner");
  if (banner) {
    if (isLive) {
      const shb = srv.sports_heartbeat || {};
      banner.className = "status-banner online";
      banner.innerHTML = `
        <div class="status-banner-main">
          <div style="font-weight: 600; font-size: 0.94rem;">
            Serveur Contabo synchronisé (${escapeHtml(formatRelativeTimeFr(data.updated_at))}) — ${cyclesDone} cycles exécutés
          </div>
          <p style="margin: 0.3rem 0 0; font-size: 0.83rem; color: var(--ink-secondary);">
            Bankroll : <strong class="mono">${Number(srv.bankroll_eur || 1000).toLocaleString("fr-FR")} €</strong> ·
            Dernier cycle : <span class="mono">${shb.sharp_quotes || 0} cotes sharp / ${shb.book_quotes || 0} cotes ANJ (${shb.matched_matches || 0} matchs)</span> ·
            Turf : <code>${escapeHtml(String(turf.turf_mode || "paper").toUpperCase())}</code> ·
            Alertes envoyées (72 h) : <strong class="mono">${data.alerts?.sent_72h || 0}</strong> (file récap : ${data.alerts?.pending_recap || 0}).
          </p>
        </div>
      `;
    } else {
      banner.className = "status-banner pending";
      banner.innerHTML = `
        <div class="status-banner-main">
          <div style="font-weight: 600; font-size: 0.94rem;">En attente de la première synchronisation automatique depuis Contabo</div>
          <p style="margin: 0.35rem 0 0; font-size: 0.84rem; color: var(--ink-secondary); max-width: 74ch;">
            Votre bot tourne déjà sur Contabo, mais deux choses expliquent « 0 pari » :
            <strong>(1)</strong> le moteur n'exécute jamais de mise automatique sans vous alerter sur Pushover,
            et <strong>(2)</strong> la synchro vers cet onglet (<code>EDGE_GITHUB_TOKEN</code> → branche <code>donnees</code>) vient d'être ajoutée dans cette mise à jour.
          </p>
          <div class="sync-cmd-row">
            <code class="deploy-cmd" id="sync-deploy-cmd">sudo bash -c 'git -C /opt/edge-ultime pull --ff-only &amp;&amp; bash /opt/edge-ultime/serveur/installer.sh'</code>
            <button type="button" id="copy-sync-cmd-btn" class="btn-ghost" style="padding: 0.28rem 0.65rem; font-size: 0.75rem; white-space: nowrap;">Copier</button>
          </div>
        </div>
      `;
    }
  }

  // 4 KPI Cards
  document.getElementById("live-kpi-paper-cnt").textContent = String(kpis.total || 0);
  document.getElementById("live-kpi-paper-sub").textContent = `${data.sports_ledger?.jouer_kpis?.total || 0} JOUER · ${kpis.pending || 0} en attente · ${(kpis.won || 0) + (kpis.lost || 0)} réglés`;

  const roiEl = document.getElementById("live-kpi-roi");
  const roiPct = Number(kpis.roi_pct || 0);
  roiEl.textContent = fmtRawPct(roiPct);
  roiEl.className = `kpi-value ${roiPct > 0 ? "pos" : ""}`;
  document.getElementById("live-kpi-profit-sub").textContent = `${(kpis.profit_u >= 0 ? "+" : "") + Number(kpis.profit_u || 0).toFixed(2)} u · EV attendue ${(kpis.expected_u >= 0 ? "+" : "") + Number(kpis.expected_u || 0).toFixed(2)} u`;

  const clvTxt = kpis.avg_clv_pct != null ? fmtRawPct(Number(kpis.avg_clv_pct), true, 2) : "—";
  const pclvTxt = kpis.avg_playable_clv_pct != null ? fmtRawPct(Number(kpis.avg_playable_clv_pct), true, 2) : "—";
  document.getElementById("live-kpi-clv").textContent = `${clvTxt} / ${pclvTxt}`;
  document.getElementById("live-kpi-clv-sub").textContent = `${kpis.clv_samples || 0} échantillons · battu ${kpis.clv_beat_rate_pct != null ? fmtRawPct(Number(kpis.clv_beat_rate_pct), false) : "—"}`;

  document.getElementById("live-kpi-real").textContent = fmtEur(Number(userKpis.profit_eur || 0), true, 2);
  document.getElementById("live-kpi-real-sub").textContent = `${userKpis.total || 0} ticket(s) · misé ${fmtEur(Number(userKpis.staked_eur || 0), false, 0)} · edge-ultime add-bet`;

  // Sources Health
  const sources = Array.isArray(data.sources) ? data.sources : [];
  const srcGrid = document.getElementById("live-sources-grid");
  const srcBadge = document.getElementById("live-sources-badge");
  if (srcGrid && srcBadge) {
    if (sources.length === 0) {
      srcBadge.textContent = "En attente";
      srcBadge.className = "tag tag-info";
      srcGrid.innerHTML = `<div class="empty-inline">Aucune remontée de flux enregistrée pour le moment dans <code>live_bilan.json</code>.</div>`;
    } else {
      const okCount = sources.filter((s) => s.ok).length;
      srcBadge.textContent = `${okCount}/${sources.length} OK`;
      srcBadge.className = `tag ${okCount >= sources.length - 1 ? "tag-ok" : "tag-warn"}`;
      srcGrid.innerHTML = sources
        .map(
          (s) => `
          <div class="source-item">
            <span class="source-name"><span class="dot ${s.ok ? "dot-ok" : "dot-bad"}"></span>${escapeHtml(s.display_name || s.source_name)}</span>
            <span class="mono" style="color: var(--ink-muted); font-size: 0.72rem; white-space: nowrap;">
              ${s.ok ? `${Number(s.quotes_count || 0).toLocaleString("fr-FR")} q${s.age_median_s != null ? ` · ${s.age_median_s}s` : ""}` : escapeHtml(s.last_error || "KO")}
            </span>
          </div>`
        )
        .join("");
    }
  }

  // ANJ Limitations
  const anj = Array.isArray(data.anj_limitations) ? data.anj_limitations : [];
  const anjGrid = document.getElementById("live-anj-grid");
  if (anjGrid) {
    const activeAnj = anj.filter((a) => (a.total || 0) > 0 || a.limited);
    if (activeAnj.length === 0) {
      anjGrid.innerHTML = `<div class="empty-inline">0 alerte plafonnée journalisée sur vos comptes ANJ.</div>`;
    } else {
      anjGrid.innerHTML = activeAnj
        .map(
          (a) => `
          <div class="anj-item">
            <span><strong>${escapeHtml(a.bookmaker)}</strong></span>
            <span class="mono ${a.limited ? "val-neg" : ""}">${a.plafonnes}/${a.total} (${Math.round((a.ratio || 0) * 100)} %)</span>
          </div>`
        )
        .join("");
    }
  }

  // Turf Porte 1
  const gate1 = turf.gate1 || {};
  const settledT1 = Number(gate1.current_settled || 0);
  const targetT1 = Number(gate1.target_settled || 100);
  const pctT1 = Math.min(100, Math.round((settledT1 / Math.max(1, targetT1)) * 100));
  const modeTag = document.getElementById("live-turf-mode-tag");
  if (modeTag) {
    const isPaper = String(turf.turf_mode || "paper") !== "live";
    modeTag.className = `tag ${isPaper ? "tag-warn" : "tag-ok"}`;
    modeTag.textContent = isPaper ? `MODE PAPER (${Number(turf.stake_eur || 2)} € virtuel)` : `MODE LIVE (${Number(turf.stake_eur || 2)} €)`;
  }
  document.getElementById("live-turf-gate1-text").textContent = `${settledT1} / ${targetT1} paris T-1 réglés (${pctT1} %)`;
  document.getElementById("live-turf-t1-roi").textContent = `ROI T-1 : ${settledT1 > 0 ? fmtRawPct(Number(gate1.current_roi_t1_pct || 0)) : "—"} (cible ≥ +5,0 %)`;
  document.getElementById("live-turf-progress-bar").style.width = `${pctT1}%`;
  document.getElementById("live-turf-hist-days").textContent = `${turf.history_days || 0} j`;
  document.getElementById("live-turf-signals").textContent = `${turf.total_signals || 0} (${turf.t1?.n || 0} T-1)`;
  document.getElementById("live-turf-profit").textContent = fmtEur(Number(turf.profit_eur || 0));

  const turfStrats = Array.isArray(turf.by_strategy) ? turf.by_strategy : [];
  const stratsEl = document.getElementById("live-turf-strats");
  if (stratsEl) {
    stratsEl.innerHTML =
      turfStrats.length === 0
        ? "Le daemon <code>edge-ultime-turf.service</code> enregistre automatiquement les signaux PMU T-4 / T-2 / T-1 sans miser d'euro réel."
        : turfStrats
            .slice(0, 6)
            .map(
              (s) =>
                `<span class="tag tag-info" style="margin: 0.15rem 0.25rem 0 0;">${escapeHtml(s.strategie)} · ${s.settled}/${s.n} · ${s.settled > 0 ? fmtRawPct(s.roi_pct) : "paper"}</span>`
            )
            .join("");
  }

  // Active opportunities table
  const oppsCount = document.getElementById("live-opps-count");
  const oppsBody = document.getElementById("live-opps-tbody");
  if (oppsCount && oppsBody) {
    const hasJouer = opps.some((o) => o.verdict === "JOUER");
    const hasSurv = opps.some((o) => o.verdict === "SURVEILLER");
    const playCnt = opps.filter((o) => o.verdict === "JOUER" || o.verdict === "SURVEILLER").length;
    const piegeCnt = opps.length - playCnt;
    oppsCount.textContent =
      piegeCnt > 0 ? `${playCnt} active(s) · ${piegeCnt} piège(s) filtré(s)` : `${playCnt} active(s)`;
    oppsCount.className = `tag ${hasJouer ? "tag-ok" : hasSurv ? "tag-warn" : "tag-info"}`;
    if (opps.length === 0) {
      oppsBody.innerHTML = `
        <tr>
          <td colspan="7" style="color: var(--ink-muted); padding: 1rem 0.75rem; white-space: normal;">
            Aucune opportunité active sur ce cycle (seuil strict ≤ 60 s, edge ≥ +3,5 %, Anti-Steam). Sur 8 064 détections brutes passées, seules ~5/jour passaient tous les filtres.
          </td>
        </tr>`;
    } else {
      oppsBody.innerHTML = opps
        .slice(0, 30)
        .map((o) => {
          const lineStr = o.line != null ? ` (${o.line})` : "";
          const badgeCls = o.verdict === "JOUER" ? "tag-ok" : o.verdict === "SURVEILLER" ? "tag-warn" : "tag-bad";
          return `
            <tr>
              <td data-label="Match"><strong>${escapeHtml(o.home || "")} – ${escapeHtml(o.away || "")}</strong><div class="mono" style="font-size:0.72rem;color:var(--ink-muted);">${escapeHtml(o.sport || "")} · ${escapeHtml(o.market || "")} ${escapeHtml(o.outcome || "")}${escapeHtml(lineStr)}</div></td>
              <td data-label="Bookmaker">${escapeHtml(o.bookmaker_label || o.bookmaker || "")}</td>
              <td data-label="Cote / Juste" class="num">${Number(o.book_odds || 0).toFixed(2)} <span style="color:var(--ink-muted);">(${Number(o.fair_odds || 0).toFixed(2)})</span></td>
              <td data-label="Edge brut" class="num val-pos">+${((o.raw_edge || 0) * 100).toFixed(1)} %</td>
              <td data-label="Kelly" class="num">${fmtEur(Number(o.kelly_stake_eur || 0), false, 0)}</td>
              <td data-label="Sources"><span class="mono" style="font-size:0.74rem;">${escapeHtml((o.sharp_sources || []).join(", "))}${o.sharp_age_s != null ? ` · ${o.sharp_age_s}s` : ""}</span></td>
              <td data-label="Verdict"><span class="tag ${badgeCls}">${escapeHtml(o.verdict || "")}</span></td>
            </tr>`;
        })
        .join("");
    }
  }

  // Equity SVG + Journal table
  const curve = Array.isArray(sportsAll.curve) ? sportsAll.curve : [];
  const curveBadge = document.getElementById("live-curve-badge");
  if (curveBadge) {
    curveBadge.textContent = `${(kpis.won || 0) + (kpis.lost || 0)} pari(s) réglé(s)`;
  }
  renderLiveEquitySvg(curve);
  renderLiveBetsTable();
}

function renderLiveBetsTable() {
  const data = state.liveBilan;
  const tbody = document.getElementById("live-bets-tbody");
  if (!tbody || !data) return;

  const filter = state.liveBetFilter;
  const sportsBets = Array.isArray(data.sports_ledger?.all?.bets) ? data.sports_ledger.all.bets : [];
  const userBets = Array.isArray(data.user_bets?.bets) ? data.user_bets.bets : [];
  const turfBets = Array.isArray(data.turf_ledger?.recent_bets) ? data.turf_ledger.recent_bets : [];

  let rows = [];
  if (filter === "real") {
    rows = userBets.map((b) => ({
      date: String(b.created_at || "").slice(0, 10),
      label: b.match_label || "",
      sub: `${b.sport || ""} · ${b.selection || ""}`,
      book: b.bookmaker || "",
      odds: Number(b.odds || 0).toFixed(2),
      stake: fmtEur(Number(b.stake_eur || 0), false, 1),
      clv: "Réel",
      status: b.status || "pending",
      gain: b.profit_eur != null ? fmtEur(Number(b.profit_eur), true, 2) : "En attente",
    }));
  } else if (filter === "turf") {
    rows = turfBets.map((b) => ({
      date: String(b.date || "").slice(0, 10),
      label: `Course ${b.course_id || ""} · #${b.num || "?"} ${b.nom || ""}`,
      sub: `${b.pari || ""} · ${b.fenetre || "T-4"} (${b.mode || "paper"})`,
      book: b.strategie || "",
      odds: b.cote_vue != null ? Number(b.cote_vue).toFixed(2) : "—",
      stake: `${fmtEur(Number(b.mise_eur || 2), false, 0)}`,
      clv: b.ev != null ? fmtRawPct((Number(b.ev) - 1) * 100, true, 1) : "—",
      status: b.regle ? (Number(b.profit_eur || 0) >= 0 ? "won" : "lost") : "pending",
      gain: b.regle && b.profit_eur != null ? fmtEur(Number(b.profit_eur), true, 2) : "Paper",
    }));
  } else {
    const baseSports = filter === "jouer" ? sportsBets.filter((b) => b.verdict === "JOUER") : sportsBets;
    rows = baseSports.map((b) => ({
      date: String(b.created_at || "").slice(0, 10),
      label: `${b.home || ""} – ${b.away || ""}`,
      sub: `${b.sport || ""} · ${b.market || ""} ${b.outcome || ""}${b.line != null ? ` (${b.line})` : ""}`,
      book: `${b.bookmaker_label || b.bookmaker || ""} (${b.verdict || ""})`,
      odds: Number(b.book_odds || 0).toFixed(2),
      stake: `+${((b.raw_edge || 0) * 100).toFixed(1)}% · ${((b.kelly_stake_pct || 0) * 100).toFixed(1)}%`,
      clv: b.clv != null ? fmtPct(Number(b.clv), true, 2) : "—",
      status: b.status || "pending",
      gain:
        b.status === "void"
          ? (b.score_text ? `Remb. (${b.score_text})` : "Remboursé")
          : b.profit_units != null
            ? `${b.profit_units >= 0 ? "+" : ""}${Number(b.profit_units).toFixed(2)} u${b.score_text ? ` · ${b.score_text}` : ""}`
            : "En attente",
    }));
  }

  if (rows.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="color: var(--ink-muted); padding: 1rem 0.75rem; white-space: normal;">
          Aucun pari dans cette catégorie pour le moment (consultez « Historique 7 dépôts » pour les 343 paris audités passés).
        </td>
      </tr>`;
    return;
  }

  tbody.innerHTML = rows
    .slice(0, 50)
    .map((r) => {
      const cls = r.status === "won" ? "val-pos" : r.status === "lost" ? "val-neg" : "";
      return `
        <tr>
          <td data-label="Date" class="mono">${escapeHtml(r.date)}</td>
          <td data-label="Match / Course"><strong>${escapeHtml(r.label)}</strong><div class="mono" style="font-size:0.71rem;color:var(--ink-muted);">${escapeHtml(r.sub)}</div></td>
          <td data-label="Book / Stratégie">${escapeHtml(r.book)}</td>
          <td data-label="Cote" class="num">${escapeHtml(r.odds)}</td>
          <td data-label="Edge / Mise" class="num">${escapeHtml(r.stake)}</td>
          <td data-label="CLV" class="num">${escapeHtml(r.clv)}</td>
          <td data-label="Statut" class="num ${cls}">${escapeHtml(r.gain)}</td>
        </tr>`;
    })
    .join("");
}

function renderHistoricalBilan() {
  if (!state.data?.piliers) return;
  const p = state.data.piliers;
  const p1 = p.P1_value_sports.jouee_60s_kelly_1_8;
  const p2 = p.P2_turf_pmu;
  const p3 = p.P3_props_us;
  const p4 = p.P4_euria_milieux;
  const p56 = p.P5_P6_boosts_lab;

  document.getElementById("hist-kpi-p1-roi").textContent = fmtPct(p1.full.roi);
  document.getElementById("hist-kpi-p1-sub").textContent = `${fmtEur(p1.full.gain)} gain · CLV ${fmtPct(p1.full.clv_match, true, 2)}`;
  document.getElementById("hist-kpi-oos-roi").textContent = fmtPct(p1.oos_post_20_11.roi);
  document.getElementById("hist-kpi-oos-sub").textContent = `${fmtEur(p1.oos_post_20_11.gain)} gain · CLV ${fmtPct(p1.oos_post_20_11.clv_match, true, 2)}`;
  document.getElementById("hist-kpi-p4-roi").textContent = fmtPct(p4.phase_a_stricte_upm.roi_100, true, 2);

  const booksBody = document.getElementById("hist-bookmakers-tbody");
  if (booksBody && p1.par_bookmaker) {
    const entries = Object.entries(p1.par_bookmaker).sort((a, b) => Number(b[1].gain || 0) - Number(a[1].gain || 0));
    booksBody.innerHTML = entries
      .map(
        ([name, r]) => `
        <tr>
          <td data-label="Bookmaker"><strong>${escapeHtml(name)}</strong></td>
          <td data-label="Paris" class="num">${r.n}</td>
          <td data-label="Mises €" class="num">${fmtEur(r.mises, false)}</td>
          <td data-label="Gain €" class="num ${r.gain >= 0 ? "val-pos" : "val-neg"}">${fmtEur(r.gain)}</td>
          <td data-label="ROI" class="num ${r.roi >= 0 ? "val-pos" : "val-neg"}">${fmtPct(r.roi)}</td>
          <td data-label="CLV Match" class="num">${fmtPct(r.clv_match, true, 2)}</td>
          <td data-label="DD Max €" class="num">${fmtEur(r.max_dd_eur, false)}</td>
          <td data-label="Sharpe" class="num">${Number(r.sharpe_annuel || 0).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
        </tr>`
      )
      .join("");
  }

  const pillarsBody = document.getElementById("hist-pillars-tbody");
  if (pillarsBody) {
    const summaryRows = [
      ["P1 · Value Sports ≤60s", "8 064 bruts → 343 joués (05/10 → 08/12/2026)", `${fmtEur(p1.full.gain)} (${fmtPct(p1.full.roi)}) · OOS +22,0 %`, "Actif 60s sur Contabo"],
      ["P2 · Turf PMU INTERNET", "509k partants 2026 + 31k Holdout 24–25", `CG +15,0 % (z 3,7) · CP +10,0 % (z 3,2) · 2026 ${fmtPct(p2.strategies["couple_CG_1.30"].roi_2026)}`, "Porte 1 Paper en cours"],
      ["P3 · Props NBA / NHL", "148 papier (cotes-value) + 16 réglés (props_us)", `CLV +3,23 % papier · ${fmtPct(p3.cotes_lab_props_us.roi)} (${fmtEur(p3.cotes_lab_props_us.gain)})`, "Actif via Contabo US"],
      ["P4 · Milieux Euria Phase A", "19 730 épisodes audités", `Phase A ${fmtPct(p4.phase_a_stricte_upm.roi_100, true, 2)} · Pinnacle 2L ${fmtPct(p4.pinnacle_exact_ev_pos_upm.roi_100, true, 2)}`, "Actif 300s (1 EV/match)"],
      ["P5 · Football EP+2", "regles_speciales cotes-lab + Dixon-Coles", `${fmtPct(p56.cotes_lab_live.regles_speciales.roi)} (n=3) · +1,5 % à +4 % edge`, "Actif Winamax / Betclic"],
      ["P6 · Boosts & Promos", "979 boosts historiques vs 95 couverts/filtrés", `À l'aveugle −6,6 % → Filtrés ${fmtPct(p56.cotes_value_boosts_95.roi)} (${fmtEur(p56.cotes_value_boosts_95.gain)})`, "Couvert arithmétique seul"],
    ];
    pillarsBody.innerHTML = summaryRows
      .map(
        (r) => `
        <tr>
          <td data-label="Pilier"><strong>${escapeHtml(r[0])}</strong></td>
          <td data-label="Échantillon">${escapeHtml(r[1])}</td>
          <td data-label="Résultat net" class="mono">${escapeHtml(r[2])}</td>
          <td data-label="Statut"><span class="tag tag-info">${escapeHtml(r[3])}</span></td>
        </tr>`
      )
      .join("");
  }
}

// ============================================================================
// 11. Liaison des contrôles & Initialisation
// ============================================================================
function wireControls() {
  document.querySelectorAll("[data-page-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      setActivePage(btn.dataset.pageTab);
    });
  });

  document.querySelectorAll("[data-go-page]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (el.tagName === "A") e.preventDefault();
      if (el.dataset.goSubtab) {
        setSubTab(el.dataset.goPage, el.dataset.goSubtab);
      }
      setActivePage(el.dataset.goPage);
    });
  });

  document.querySelectorAll("[data-subtab-group][data-subtab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      setSubTab(btn.dataset.subtabGroup, btn.dataset.subtab);
    });
  });

  window.addEventListener("hashchange", resolveRouteFromLocation);

  document.getElementById("refresh-live-btn")?.addEventListener("click", () => {
    fetchLiveBilan(true);
  });

  document.querySelectorAll("[data-live-bet-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.liveBetFilter = btn.dataset.liveBetFilter;
      document.querySelectorAll("[data-live-bet-filter]").forEach((b) => b.classList.toggle("active", b === btn));
      renderLiveBetsTable();
    });
  });

  document.addEventListener("click", async (ev) => {
    const syncBtn = ev.target.closest("#copy-sync-cmd-btn");
    if (syncBtn) {
      const el = document.getElementById("sync-deploy-cmd");
      if (!el) return;
      await copyTextSafe(el.textContent.trim());
      const prev = syncBtn.textContent;
      syncBtn.textContent = "Copié ✓";
      setTimeout(() => {
        syncBtn.textContent = prev;
      }, 1800);
    }
  });

  document.querySelectorAll("[data-horizon]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.horizon = btn.dataset.horizon;
      state.hoverDayIndex = null;
      document.querySelectorAll("[data-horizon]").forEach((b) => b.classList.toggle("active", b === btn));
      renderFanChart();
      renderPillarBarsAndScaling();
      renderSimulationTable();
    });
  });

  document.getElementById("sim-profile-select")?.addEventListener("change", (e) => {
    state.profile = e.target.value;
    renderPillarBarsAndScaling();
    renderSimulationTable();
  });

  document.getElementById("capital-slider")?.addEventListener("input", (e) => {
    state.capital = Number(e.target.value);
    renderFanChart();
    renderPillarBarsAndScaling();
  });

  document.querySelectorAll("[data-pillar]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activePillar = btn.dataset.pillar;
      document.querySelectorAll("[data-pillar]").forEach((b) => {
        const isOn = b === btn;
        b.classList.toggle("active", isOn);
        b.setAttribute("aria-selected", String(isOn));
      });
      renderPillarDetail();
    });
  });

  document.querySelectorAll("[data-repo-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.repoFilter = btn.dataset.repoFilter;
      document.querySelectorAll("[data-repo-filter]").forEach((b) => b.classList.toggle("active", b === btn));
      renderRepos();
    });
  });

  document.querySelectorAll("[data-push-scenario]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pushScenario = btn.dataset.pushScenario;
      document.querySelectorAll("[data-push-scenario]").forEach((b) => b.classList.toggle("active", b === btn));
      renderPushScenario();
    });
  });

  document.getElementById("copy-deploy-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const cmdEl = document.getElementById("contabo-deploy-cmd");
    if (!cmdEl) return;
    await copyTextSafe(cmdEl.textContent.trim());
    const prev = btn.textContent;
    btn.textContent = "Copié ✓";
    setTimeout(() => {
      btn.textContent = prev;
    }, 1800);
  });

  document.querySelectorAll(".push-action-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const action = pill.dataset.tap;
      document.querySelectorAll(".push-action-pill").forEach((b) => b.classList.toggle("selected", b === pill));
      const fb = document.getElementById("push-tap-feedback");
      if (action === "Plafonné") {
        fb.textContent = "Journalisé « Plafonné » → incrémente le compteur de limitation ANJ (+3 min CLV relevée).";
      } else if (action === "Joué") {
        fb.textContent = "Journalisé « Joué » → trace la cote obtenue vs la clv_jouable (+3 min).";
      } else if (action === "Disparu") {
        fb.textContent = "Journalisé « Disparu » → mesure l'usure de latence du bookmaker.";
      } else {
        fb.textContent = "Journalisé « Refusé » → clôture l'alerte sans engager de mise.";
      }
    });
  });

  document.querySelectorAll("[data-pitfall-cat]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pitfallCat = btn.dataset.pitfallCat;
      document.querySelectorAll("[data-pitfall-cat]").forEach((b) => b.classList.toggle("active", b === btn));
      renderPitfalls();
    });
  });

  document.getElementById("pitfall-search")?.addEventListener("input", (e) => {
    state.pitfallQuery = e.target.value;
    renderPitfalls();
  });
}

async function init() {
  setupThemeToggle();
  setupScrollIndicators();
  setupInfoPopover();
  wireControls();
  resolveRouteFromLocation();
  renderRepos();
  renderPushScenario();
  renderPitfalls();

  const [jsonRes, mdRes, liveRes] = await Promise.allSettled([
    fetch("./data/backtest_1000eur.json").then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    }),
    fetch("./data/PROMPT_ULTIME.md").then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.text();
    }),
    fetchLiveBilan(false),
  ]);

  if (jsonRes.status === "fulfilled") {
    state.data = jsonRes.value;
    renderMastheadStats();
    renderFanChart();
    renderPillarBarsAndScaling();
    renderSimulationTable();
    renderPillarDetail();
    renderCorrelationMatrix();
    renderDay1AndRoadmap();
    renderHistoricalBilan();
  }

  if (mdRes.status === "fulfilled") {
    state.promptText = mdRes.value;
    setupPromptStudio(state.promptText);
  } else {
    setupPromptStudio("Impossible de charger ./data/PROMPT_ULTIME.md depuis cet environnement.");
  }

  void liveRes;
}

init();
