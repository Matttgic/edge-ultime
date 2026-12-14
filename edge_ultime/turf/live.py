"""Mode réel : relevés pré-course, signaux des stratégies, paper trading, règlement et alertes.

Le pari mutuel paie la cote finale, inconnue au moment de jouer : seul ce journal
« en conditions réelles » mesure l'écart entre l'espérance vue à T-4 min et le rapport payé.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from . import couples, masses
from . import features as ft
from . import normalize as nz
from . import probas, sportinglife
from .backtest import bilan, ev_place_modele, preparer_variables, regler
from .dataset import estimer_trj, preparer
from .model import LogitBinaire, LogitConditionnel
from .pmu import PmuClient
from .store import Store
from .strategies import STRATEGIES, esperances

log = logging.getLogger("turf.live")

PARIS_TZ = ZoneInfo("Europe/Paris")
RELEVES = {"T-30": 30.0, "T-10": 10.0, "T-4": 4.0, "T-2": 2.0, "T-1": 1.0}
# Signaux enregistrés à chaque relevé tardif : le pool se forme dans les dernières minutes
# (8 déc. 2026 : 23 % du pool gagnant final joué à T-4, 41 % à T-1) ; le paper dira lequel tient.
DECISIONS = ("T-4", "T-2", "T-1")
ALERTE = "T-2"  # relevé qui déclenche les alertes (laisse le temps de jouer)
STRATS_LIVE = [s for s in STRATEGIES if not s.nom.startswith("tous_")]
ALERTES_DEFAUT = "couple_CG_1.30,couple_CP_1.30,sp_P_1.05"  # confirmées hors échantillon 2024-25 (pools finaux)


def _version() -> str:
    v = os.environ.get("GITHUB_SHA", "")[:7]
    if v:
        return v
    try:
        import subprocess

        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5,
                              cwd=os.path.dirname(__file__)).stdout.strip()
    except Exception:
        return ""


VERSION = _version()


def now_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------------
# Contexte : modèles entraînés sur l'historique
# --------------------------------------------------------------------------
@dataclass
class Contexte:
    historique: pd.DataFrame
    alpha: float
    trj_g: float
    trj_p: float
    modele: LogitConditionnel | None
    modele_matin: LogitConditionnel | None
    modele_place: LogitBinaire | None = None
    trj_couples: dict | None = None


def aujourdhui() -> date:
    return datetime.now(PARIS_TZ).date()


def contexte(store: Store, jours: int = 400, mise: float = 5.0) -> Contexte:
    from .dataset import charger

    debut = aujourdhui() - timedelta(days=jours)
    hist = charger(store, debut, aujourdhui() - timedelta(days=1))
    if hist.empty:
        log.warning("Pas d'historique : seules les stratégies de marché seront évaluées.")
        return Contexte(hist, 1.0, probas.TRJ_GAGNANT, probas.TRJ_PLACE, None, None)
    trj_g, trj_p = estimer_trj(hist)
    alpha = probas.ajuster_alpha(hist["p_mkt"], hist["gagnant"], hist["course_id"])
    f = preparer_variables(hist, mise)
    mod = LogitConditionnel(ft.FEATURES).fit(f)
    mod_m = LogitConditionnel(ft.FEATURES_MATIN).fit(f)
    mod_p = LogitBinaire(ft.FEATURES_PLACE).fit(f[f["k_places"] > 0])
    # TRJ couplés sur 90 jours : il a changé (0,763 en 2024-25, 0,794 en 2026)
    cpl = store.read_range("couples", aujourdhui() - timedelta(days=90), aujourdhui() - timedelta(days=1))
    trj_c = couples.estimer_trj(cpl) if not cpl.empty else dict(couples.TRJ_DEFAUT)
    log.info("Contexte : %d partants, α=%.3f, trj_g=%.3f, trj_p=%.3f", len(hist), alpha, trj_g, trj_p)
    return Contexte(hist, alpha, trj_g, trj_p, mod, mod_m, mod_p, trj_c)


# --------------------------------------------------------------------------
# Relevé + signaux pour une course
# --------------------------------------------------------------------------
def releve_course(client: PmuClient, d: date, course: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Renvoie (lignes cotes, lignes partants au format historique) à l'instant présent.

    Les mises des couplés publiés sont jointes dans `prep.attrs["couples"]`.
    """
    r, c = course["reunion"], course["course"]
    part = client.participants(d, r, c)
    combi = client.combinaisons(d, r, c)
    ts = now_ms()
    cotes = pd.DataFrame(nz.snapshot_rows(part, combi, course["course_id"], ts, course.get("depart_ts")))
    rows, resume = nz.partants(part, d, r, c, combi, None)
    crow = dict(course)
    crow.update(resume)
    prep = preparer(pd.DataFrame([crow]), pd.DataFrame(rows), resultats=False)
    prep.attrs["couples"] = pd.DataFrame(couples.lignes(combi, None, course["course_id"]), columns=couples.COLONNES)
    try:  # matrice complète du couplé gagnant (dérive T-30 → T-4 → départ)
        prep.attrs["matrice"] = pd.DataFrame(masses.lignes_matrice(client.rapports_probables(d, r, c), course["course_id"]),
                                             columns=masses.COLS_CG)
    except Exception as exc:
        log.warning("Matrice couplé %s : %s", course["course_id"], exc)
    return cotes, prep


def signaux_course(prep: pd.DataFrame, ctx: Contexte, mise: float) -> pd.DataFrame:
    if prep.empty or prep["pool_g"].isna().all():
        return pd.DataFrame()
    cpl = prep.attrs.get("couples")
    sl = prep.attrs.get("sl")
    df = prep.sort_values(["course_id", "num"]).reset_index(drop=True)
    df["p_cal"] = probas.puissance(df["p_mkt"], df["course_id"], ctx.alpha)
    df = esperances(df, "p_mkt", "brut", probas.TRJ_GAGNANT, probas.TRJ_PLACE, mise)
    if ctx.modele is not None:
        # Variables historiques (driver, entraîneur, cheval) : seul le passé utile est joint.
        h = ctx.historique
        h = h[
            h["date"].lt(df["date"].iloc[0])
            & (h["driver"].isin(df["driver"]) | h["entraineur"].isin(df["entraineur"]) | h["id_cheval"].isin(df["id_cheval"]))
        ]
        ids = set(df["course_id"])
        f = ft.construire(pd.concat([h, df], ignore_index=True))
        f = f[f["course_id"].isin(ids)].sort_values(["course_id", "num"]).reset_index(drop=True)
        df["p_mod"] = ctx.modele.predict(f).to_numpy()
        df["p_matin"] = ctx.modele_matin.predict(f).to_numpy()
        df["ev_g_matin"] = df["p_matin"] * df["cote_ref"]
        if ctx.modele_place is not None:
            df["pp_pm"] = ctx.modele_place.predict(f).where(f["k_places"] > 0).to_numpy()
            df["ev_p_pm"] = ev_place_modele(df, df["pp_pm"])
    df = esperances(df, "p_cal", "cal", ctx.trj_g, ctx.trj_p, mise)
    if "p_mod" in df.columns:
        df = esperances(df, "p_mod", "mod", ctx.trj_g, ctx.trj_p, mise)
    if sl is not None and not sl.empty:
        df = sportinglife.ajouter_sp(df, sl, ctx.trj_g, ctx.trj_p, mise)
        if "p_sp" not in df.columns or df["p_sp"].isna().all():
            log.warning("%s : cotes britanniques non exploitables (partant sans cote ou noms discordants)", df["course_id"].iloc[0])
    out = []
    for s in STRATS_LIVE:
        try:
            m = s.selection(df).fillna(False).astype(bool)
        except KeyError:
            continue
        if s.pari == "P":
            m &= df["k_places"] > 0
        for _, row in df[m].iterrows():
            out.append(
                {
                    "strategie": s.nom,
                    "pari": s.pari,
                    "course_id": row["course_id"],
                    "num": int(row["num"]),
                    "nom": row["nom"],
                    "cote_vue": row["cote"],
                    "cote_ref": row["cote_ref"],
                    "p_mkt": round(float(row["p_mkt"]), 4),
                    "p_mod": round(float(row["p_mod"]), 4) if "p_mod" in row and pd.notna(row["p_mod"]) else np.nan,
                    "sp_vue": row["sp"] if "sp" in row and pd.notna(row["sp"]) else np.nan,
                    "ev": round(float(row[s.ev]), 4) if s.ev and pd.notna(row.get(s.ev)) else np.nan,
                    "mise_g_vue": row["mise_g_c"],
                    "mise_p_vue": row["mise_p_c"],
                    "pool_g_vue": row["pool_g"],
                    "pool_p_vue": row["pool_p"],
                }
            )
    if "p_mod" in df.columns and cpl is not None and not cpl.empty:
        ev = couples.esperances(df, cpl, "p_mod", mise, ctx.trj_couples)
        for nom, (pari, seuil) in couples.SEUILS.items():
            for _, row in ev[(ev["pari"] == pari) & (ev["ev"] >= seuil)].iterrows():
                out.append({"strategie": nom, "pari": pari, "course_id": row["course_id"], "num": -1,
                            "nom": row["combi"], "cote_vue": round(float(row["rapport_estime"]), 2),
                            "p_mod": round(float(row["proba"]), 4), "ev": round(float(row["ev"]), 4)})
        mat = prep.attrs.get("matrice")
        if mat is not None and not mat.empty:  # paires hors top 12 (paper seulement : volume trop élevé pour des alertes)
            trj = (ctx.trj_couples or couples.TRJ_DEFAUT)["CG"]
            evm = couples.esperances_matrice(df, mat, "p_mod", mise, trj, exclure=cpl[cpl["pari"] == "CG"])
            for nom, (seuil, rmax) in couples.MATRICE.items():
                for _, row in evm[(evm["ev"] >= seuil) & (evm["rapport_probable"] <= rmax)].iterrows():
                    out.append({"strategie": nom, "pari": "CG", "course_id": row["course_id"], "num": -1,
                                "nom": row["combi"], "cote_vue": round(float(row["rapport_estime"]), 2),
                                "p_mod": round(float(row["proba"]), 4), "ev": round(float(row["ev"]), 4)})
    return pd.DataFrame(out)


# --------------------------------------------------------------------------
# Alertes Telegram (optionnelles)
# --------------------------------------------------------------------------
def alerter(sig: pd.DataFrame, course: dict) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat or sig.empty:
        return
    voulues = set(filter(None, (os.environ.get("TURF_ALERTES") or ALERTES_DEFAUT).split(",")))
    sig = sig[sig["strategie"].isin(voulues)]
    if sig.empty:
        return
    lignes = [
        f"🏇 R{course['reunion']}C{course['course']} {course.get('hippodrome', '')} — départ {str(course.get('depart', ''))[11:16]}"
    ]
    for _, s in sig.iterrows():
        typ = {"G": "GAGNANT", "P": "PLACÉ", "CG": "COUPLÉ GAGNANT", "CP": "COUPLÉ PLACÉ"}.get(s["pari"], s["pari"])
        cheval = f"{s['nom']}" if s["pari"] in couples.PARTS else f"n°{s['num']} {s['nom']}"
        lignes.append(f"• {typ} {cheval} (cote {s['cote_vue']}) EV {s['ev']:.2f} [{s['strategie']}]")
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": "\n".join(lignes)},
            timeout=15,
        )
    except requests.RequestException as exc:
        log.warning("Telegram : %s", exc)


# --------------------------------------------------------------------------
# Boucle de veille
# --------------------------------------------------------------------------
def _deja_faits(store: Store, d: date) -> set[tuple[str, str]]:
    old = store.read("cotes", d)
    if old is None or old.empty or "releve" not in old.columns:
        return set()
    return set(zip(old["course_id"], old["releve"]))


def veiller(
    client: PmuClient,
    store: Store,
    duree_min: float,
    mise: float = 5.0,
    pause_s: float = 20.0,
    d: date | None = None,
) -> dict:
    """Surveille les courses du jour pendant `duree_min` minutes (ou jusqu'à la dernière course)."""
    d = d or aujourdhui()
    fin = time.monotonic() + duree_min * 60
    ctx = contexte(store, mise=mise)
    faits = _deja_faits(store, d)
    prog_t, courses = 0.0, []
    slc, sl_jour, sl_t = sportinglife.SportingLife(), [], 0.0
    n_rel = n_sig = 0
    termine = False
    while time.monotonic() < fin:
        if time.monotonic() - prog_t > 900 or not courses:
            try:
                courses = [c for c in nz.courses_du_programme(client.programme(d) or {}, d) if c.get("offre_sg")]
                prog_t = time.monotonic()
            except Exception as exc:
                log.warning("Programme : %s", exc)
                if not courses:
                    time.sleep(pause_s)
                    continue
        t = now_ms()
        a_venir = [c for c in courses if c.get("depart_ts") and c["depart_ts"] > t - 60_000 and not nz.course_terminee(c)]
        if not a_venir:
            log.info("Plus aucune course à venir aujourd'hui.")
            termine = True
            break
        for c in a_venir:
            mins = (c["depart_ts"] - t) / 60000
            for label, cible in RELEVES.items():
                if (c["course_id"], label) in faits or not (cible - 3.0 < mins <= cible):
                    continue
                try:
                    cotes, prep = releve_course(client, d, c)
                except Exception as exc:
                    log.warning("Relevé %s %s : %s", c["course_id"], label, exc)
                    continue
                cotes["releve"] = label
                store.append("cotes", d, cotes)
                for nom_table, attr in (("cotes_couples", "couples"), ("cotes_cg", "matrice")):
                    x = prep.attrs.get(attr)
                    if x is not None and not x.empty:
                        store.append(nom_table, d, x.drop(columns=["div"], errors="ignore").assign(releve=label, ts=now_ms()))
                faits.add((c["course_id"], label))
                n_rel += 1
                if label in DECISIONS:
                    if c.get("pays") in sportinglife.PAYS:  # cote britannique en direct
                        try:
                            if time.monotonic() - sl_t > 1800 or not sl_jour:
                                sl_jour, sl_t = slc.courses(d, live=True), time.monotonic()
                            prep.attrs["sl"] = sportinglife.cotes_live(slc, d, sl_jour, c)
                        except Exception as exc:
                            log.warning("Sporting Life %s : %s", c["course_id"], exc)
                    try:
                        sig = signaux_course(prep, ctx, mise)
                    except Exception as exc:
                        log.exception("Signaux %s : %s", c["course_id"], exc)
                        sig = pd.DataFrame()
                    if not sig.empty:
                        sig.insert(0, "ts", now_ms())
                        sig.insert(1, "minutes_avant", round(mins, 2))
                        sig.insert(2, "date", d.isoformat())
                        sig["mise_ref"] = mise
                        sig["version"] = VERSION
                        sig["releve"] = label
                        store.append("paper", d, sig)
                        n_sig += len(sig)
                        if label == ALERTE:
                            alerter(sig, c)
                log.info("%s %s (%.1f min) : relevé ok", c["course_id"], label, mins)
        time.sleep(pause_s)
    return {"date": d.isoformat(), "releves": n_rel, "signaux": n_sig, "termine": termine}


# --------------------------------------------------------------------------
# Règlement du paper trading et bilan
# --------------------------------------------------------------------------
def regler_paper(store: Store, d: date) -> pd.DataFrame | None:
    paper = store.read("paper", d)
    part = store.read("partants", d)
    courses = store.read("courses", d)
    if paper is None or paper.empty or part is None or courses is None:
        return None
    fin = preparer(courses, part, resultats=True)
    fin["_somme_places"] = fin["mise_p_c"].where(fin["div_p"] > 0, 0.0).groupby(fin["course_id"]).transform("sum")
    keep = ["course_id", "num", "cote", "div_g", "div_p", "pool_g", "pool_p", "mise_g_c", "mise_p_c", "_somme_places", "mois", "discipline"]
    base = paper.drop(columns=[c for c in ("cote_finale", "retour", "gain", "regle", "mois", "discipline") if c in paper.columns])
    m = base.merge(fin[keep], on=["course_id", "num"], how="left")
    retour = pd.Series(np.nan, index=m.index)
    for pari in ("G", "P"):
        sel = m["pari"].eq(pari) & m["div_g"].notna()
        if sel.any():
            mise = float(m.loc[sel, "mise_ref"].iloc[0]) if "mise_ref" in m.columns else 0.0
            retour[sel] = regler(m[sel], pari, mise).to_numpy()
    cpl_sel = m["pari"].isin(list(couples.PARTS))
    if cpl_sel.any():
        np_ = set(zip(part.loc[part["statut"].ne("PARTANT"), "course_id"], part.loc[part["statut"].ne("PARTANT"), "num"].astype(int)))
        retour[cpl_sel] = _regler_couples(m[cpl_sel], courses, store.read("couples", d), np_)
    m["cote_finale"] = m["cote"]
    m["retour"] = retour
    m["gain"] = m["retour"] - 1
    m["regle"] = m["retour"].notna()
    out = m.drop(columns=["cote", "div_g", "div_p", "pool_g", "pool_p", "mise_g_c", "mise_p_c", "_somme_places"])
    store.write("paper", d, out)
    return out


def _positions(arrivee: str | None) -> list[set[int]]:
    """« 4=7-12-3 » → [{4, 7}, {12}, {3}] (ex æquo groupés)."""
    out = []
    for grp in str(arrivee or "").split("-"):
        nums = {int(x) for x in grp.split("=") if x.strip().isdigit()}
        if nums:
            out.append(nums)
    return out


def _dans_les(pos: list[set[int]], k: int) -> set[int]:
    """Chevaux pouvant occuper les k premières places (ex æquo inclus)."""
    out: set[int] = set()
    for g in pos:
        if len(out) >= k:
            break
        out |= g
    return out


def _regler_couples(sig: pd.DataFrame, courses: pd.DataFrame, cpl: pd.DataFrame | None,
                    non_partants: set[tuple[str, int]] | None = None) -> np.ndarray:
    """Retour pour 1 € d'un couplé joué (impact de la mise inclus), comme le backtest.

    Gagnant si le rapport définitif est > 0 (table `couples`, qui contient tous les combinés gagnants) ;
    non-partant dans la paire → remboursé ; NaN si l'arrivée n'est pas connue ou le gain indécidable.
    """
    arr = courses.set_index("course_id")["arrivee"].to_dict()
    pub = {} if cpl is None else {(r.course_id, r.pari, r.combi): r for r in cpl.itertuples(index=False)}
    trj = couples.estimer_trj(cpl) if cpl is not None and not cpl.empty else dict(couples.TRJ_DEFAUT)
    np_ = non_partants or set()
    out = []
    for r in sig.itertuples(index=False):
        mise = float(getattr(r, "mise_ref", 0.0) or 0.0)
        paire = {int(x) for x in str(r.nom).split("-")}
        if any((r.course_id, n) in np_ for n in paire):
            out.append(1.0)
            continue
        pos = _positions(arr.get(r.course_id))
        if len(pos) < 2:
            out.append(np.nan)
            continue
        c = pub.get((r.course_id, r.pari, r.nom))
        if c is not None:
            out.append(couples.retour(r.pari, c.div, c.mise, c.total, mise, trj[r.pari]))
            continue
        possibles = _dans_les(pos, 2 if r.pari == "CG" else 3)
        out.append(0.0 if not paire <= possibles else np.nan)  # gagnant sans rapport publié : indécidable
    return np.array(out, dtype=float)


def bilan_paper(store: Store) -> pd.DataFrame:
    p = store.read_range("paper")
    if p.empty or "regle" not in p.columns:
        return pd.DataFrame()
    p = p[p["regle"].fillna(False).astype(bool)].copy()
    if p.empty:
        return pd.DataFrame()
    p["mois"] = p["date"].str[:7]
    p["cote"] = p["cote_vue"]
    if "releve" in p.columns:  # une ligne par stratégie et par relevé de décision
        p["releve"] = p["releve"].fillna("T-4")
        p["strategie"] = p["strategie"] + " @" + p["releve"]
    return bilan(p)
