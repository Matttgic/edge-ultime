"""Rapports Markdown (backtest et paper trading)."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from .backtest import ResultatWF, bilan, roi_par_cote
from .couples import DESCRIPTIONS as DESCRIPTIONS_COUPLES
from .couples import SEUILS as SEUILS_COUPLES
from .strategies import PAR_NOM


def _md(df: pd.DataFrame, index: bool = False) -> str:
    if df is None or df.empty:
        return "_(vide)_\n"
    d = df.reset_index() if index else df
    cols = [str(c) for c in d.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in d.iterrows():
        vals = []
        for v in r.to_numpy():
            if isinstance(v, float):
                vals.append("" if np.isnan(v) else f"{v:.4g}" if abs(v) < 1000 else f"{v:,.0f}".replace(",", " "))
            else:
                vals.append(str(v))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"


def _pct(x: float) -> str:
    return "" if pd.isna(x) else f"{x * 100:+.1f} %"


def rapport_backtest(wf: ResultatWF, bets: pd.DataFrame, mise: float) -> str:
    pred = wf.predictions
    b = bilan(bets)
    b["description"] = b["strategie"].map(lambda n: PAR_NOM[n].description if n in PAR_NOM else "")
    b["optimiste"] = b["strategie"].map(lambda n: "oui" if (n in PAR_NOM and PAR_NOM[n].optimiste) or n in SEUILS_COUPLES else "")
    vue = b[["strategie", "pari", "paris", "paris_par_jour", "reussite", "rapport_moyen", "profit", "roi", "ic95", "z",
             "roi_1re_moitie", "roi_2e_moitie", "mois_positifs", "drawdown_max", "ev_moyenne", "optimiste"]].copy()
    for c in ("roi", "ic95", "roi_1re_moitie", "roi_2e_moitie"):
        vue[c] = vue[c].map(_pct)
    ll = wf.vraisemblance.copy()
    tot = ll.drop(columns=["mois"]).mul(ll["courses"], axis=0).sum() / ll["courses"].sum()
    tot["courses"] = ll["courses"].sum()
    ll.loc[len(ll)] = {"mois": "TOTAL", **tot.to_dict()}
    params = pd.DataFrame(wf.params).T
    principales = ["favori_P", "drz_P_1.10", "drz_P_fav", "modele_G_1.05", "placemod_P_1.10", "placemod_P_fav"]
    par_disc = (
        bets[bets["strategie"].isin(principales)]
        .groupby(["strategie", "discipline"])
        .agg(paris=("gain", "size"), roi=("gain", "mean"))
        .reset_index()
    )
    par_disc["roi"] = par_disc["roi"].map(_pct)
    sel = bets[bets["strategie"].isin(principales)].copy()
    sel["tranche"] = pd.cut(
        sel["cote"], [1, 3, 6, 11, 21, 1000], right=False, labels=["1-3", "3-6", "6-11", "11-21", "21+"]
    )
    par_cote = sel.pivot_table(index="tranche", columns="strategie", values="gain", aggfunc="mean", observed=False).map(_pct)
    nb_cote = sel.pivot_table(index="tranche", columns="strategie", values="gain", aggfunc="size", observed=False)
    par_cote = par_cote.astype(str) + " (" + nb_cote.fillna(0).astype(int).astype(str) + ")"
    coefs = wf.coefficients.round(4).to_frame("coef") if wf.coefficients is not None else pd.DataFrame()
    coefs_p = wf.coefficients_place.round(4).to_frame("coef") if wf.coefficients_place is not None else pd.DataFrame()

    out = [
        f"# Backtest walk-forward — {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- Période testée : {wf.mois[0]} → {wf.mois[-1]} ({pred['course_id'].nunique()} courses, {len(pred)} partants)",
        f"- Chaque mois est prédit avec des paramètres appris uniquement sur les mois précédents.",
        f"- Mise simulée pour l'impact sur le pool : {mise:g} € par pari (0 = aucun impact).",
        "- ROI = profit / mises, mises de 1 € ; IC95 = ±1,96 écart-type de la moyenne ; z = ROI / écart-type.",
        "- **Attention** : les espérances sont calculées sur les pools *finaux*. En réel on joue ~4 min avant,",
        "  avec des pools incomplets : seul le paper trading mesure cet écart.",
        "",
        "## Stratégies",
        "",
        _md(vue),
        "## Biais favori-outsider (tous partants, cote finale)",
        "",
        _md(roi_par_cote(pred), index=True),
        "## Qualité des probabilités (log-vraisemblance moyenne, plus haut = mieux)",
        "",
        "Colonnes marche → modele_matin : vainqueur. Colonnes place_* : être placé (log-loss binaire).",
        "",
        _md(ll.round(4)),
        "## Paramètres appris par mois",
        "",
        _md(params, index=True),
        "## ROI par tranche de cote finale (nombre de paris)",
        "",
        _md(par_cote, index=True),
        "## ROI par discipline (stratégies principales)",
        "",
        _md(par_disc),
        "## Coefficients du modèle (dernier mois, échelle d'origine)",
        "",
        _md(coefs, index=True),
        "## Coefficients du modèle de place",
        "",
        _md(coefs_p, index=True),
        "## Descriptions",
        "",
        *[f"- `{s}` : {PAR_NOM[s].description}" for s in b["strategie"] if s in PAR_NOM],
        *[f"- `{s}` : {DESCRIPTIONS_COUPLES[s]}" for s in b["strategie"] if s in DESCRIPTIONS_COUPLES],
        "",
    ]
    return "\n".join(out)


def rapport_paper(b: pd.DataFrame, paper: pd.DataFrame) -> str:
    out = [f"# Paper trading — {datetime.now():%Y-%m-%d %H:%M}", ""]
    if b.empty:
        out.append("Aucun signal réglé pour l'instant.")
        return "\n".join(out)
    vue = b.copy()
    for c in ("roi", "ic95", "roi_1re_moitie", "roi_2e_moitie"):
        vue[c] = vue[c].map(_pct)
    out += [
        "Signaux émis ~4 min avant le départ, réglés aux rapports définitifs (mise de référence incluse).",
        "",
        _md(vue.drop(columns=["ev_moyenne"])),
    ]
    if not paper.empty and "cote_finale" in paper.columns:
        p = paper[paper["regle"].fillna(False).astype(bool)].copy()
        if not p.empty:
            p["derive"] = p["cote_finale"] / p["cote_vue"] - 1
            d = p.groupby("strategie")["derive"].agg(["count", "mean", "median"]).round(3)
            out += ["## Dérive de cote entre le signal et l'arrivée", "", _md(d, index=True)]
    return "\n".join(out)
