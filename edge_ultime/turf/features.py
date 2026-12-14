"""Variables explicatives par partant : musique, carrière, driver/entraîneur, historique du cheval.

Toutes les variables « historiques » n'utilisent que les jours strictement antérieurs
à la course (pas de fuite d'information).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

_TOKEN = re.compile(r"\((\d{2})\)|(\d|[A-Z])([a-z])")
_ECHEC = 12.0  # disqualifié, arrêté, tombé...
_HORS_10 = 11.0  # « 0 » = au-delà de la 9e place


def parse_musique(m: str | float) -> tuple[list[float], int]:
    """Renvoie (positions récentes → anciennes, nb de courses de l'année en cours)."""
    if not isinstance(m, str):
        return [], 0
    pos: list[float] = []
    annee = None
    for an, place, _disc in _TOKEN.findall(m):
        if an:
            if annee is None:
                annee = len(pos)
            continue
        if place.isdigit():
            v = float(place)
            pos.append(_HORS_10 if v == 0 else v)
        else:
            pos.append(_ECHEC)
    return pos, (len(pos) if annee is None else annee)


def musique_features(s: pd.Series) -> pd.DataFrame:
    rows = []
    for m in s.to_numpy():
        pos, annee = parse_musique(m)
        last = pos[:5]
        n = len(last)
        rows.append(
            {
                "mus_n": len(pos),
                "mus_moy": float(np.mean(last)) if n else np.nan,
                "mus_top3": float(np.mean([p <= 3 for p in last])) if n else np.nan,
                "mus_vict": float(np.sum([p == 1 for p in last])) if n else 0.0,
                "mus_faute": float(np.sum([p == _ECHEC for p in last])) if n else 0.0,
                "mus_der": last[0] if n else np.nan,
                "mus_annee": float(annee),
            }
        )
    return pd.DataFrame(rows, index=s.index)


def stats_cumulees(df: pd.DataFrame, cle: str, prefixe: str, a: float = 20.0) -> pd.DataFrame:
    """Taux de victoire / place lissés d'un driver ou entraîneur, jours antérieurs uniquement."""
    ok = df["statut"].eq("PARTANT") & df["div_g"].notna()
    base = df.loc[ok, [cle, "date"]].copy()
    base["v"] = (df.loc[ok, "arrivee"] == 1).astype(float)
    base["t3"] = (df.loc[ok, "arrivee"] <= 3).astype(float)
    base["n"] = 1.0
    jour = base.groupby([cle, "date"], sort=True)[["v", "t3", "n"]].sum()
    cum = jour.groupby(level=0).cumsum() - jour  # strictement avant le jour
    cum = cum.reset_index()
    out = df[[cle, "date"]].merge(cum, on=[cle, "date"], how="left")
    # jour inconnu (pas encore couru ce jour-là) : dernier cumul connu
    if out["n"].isna().any():
        tot = jour.groupby(level=0).cumsum().reset_index()
        tot["date"] = pd.to_datetime(tot["date"]).astype("datetime64[ns]")
        tot = tot.dropna(subset=[cle]).sort_values("date")
        m = out["n"].isna() & out[cle].notna()
        left = out.loc[m, [cle, "date"]].reset_index()
        left["date"] = pd.to_datetime(left["date"]).astype("datetime64[ns]")
        last = pd.merge_asof(
            left.sort_values("date"),
            tot,
            on="date",
            by=cle,
            allow_exact_matches=False,
        ).set_index("index")
        out.loc[m, ["v", "t3", "n"]] = last[["v", "t3", "n"]]
    out = out.fillna({"v": 0.0, "t3": 0.0, "n": 0.0})
    prior_v, prior_t3 = 0.085, 0.25
    res = pd.DataFrame(index=df.index)
    res[f"{prefixe}_n"] = out["n"].to_numpy()
    res[f"{prefixe}_tx"] = ((out["v"] + a * prior_v) / (out["n"] + a)).to_numpy()
    res[f"{prefixe}_t3"] = ((out["t3"] + a * prior_t3) / (out["n"] + a)).to_numpy()
    return res


def historique_cheval(df: pd.DataFrame) -> pd.DataFrame:
    """Jours depuis la dernière course connue, et probabilité de marché à cette course."""
    cols = ["id_cheval", "date", "course_id", "p_mkt", "arrivee"]
    h = df.loc[df["statut"].eq("PARTANT"), cols].copy()
    h["date"] = pd.to_datetime(h["date"])
    h = h.sort_values(["id_cheval", "date", "course_id"])
    g = h.groupby("id_cheval", sort=False)
    h["date_prec"] = g["date"].shift(1)
    h["p_prec"] = g["p_mkt"].shift(1)
    h["arr_prec"] = g["arrivee"].shift(1)
    # deux courses le même jour : on ignore la référence intra-journée
    same = h["date_prec"].eq(h["date"])
    h.loc[same, ["date_prec", "p_prec", "arr_prec"]] = np.nan
    h["jours_repos"] = (h["date"] - h["date_prec"]).dt.days
    out = pd.DataFrame(index=df.index)
    out["jours_repos"] = h["jours_repos"].reindex(df.index)
    out["lp_prec"] = np.log(h["p_prec"].clip(lower=1e-4)).reindex(df.index)
    out["arr_prec"] = h["arr_prec"].reindex(df.index)
    return out


FEATURES = [
    "lp_mkt",
    "lsp",
    "mus_moy",
    "mus_top3",
    "mus_vict",
    "mus_faute",
    "mus_der",
    "mus_annee",
    "tx_vict",
    "tx_place",
    "lgains_course",
    "lgains_annee",
    "age",
    "inedit",
    "drv_tx",
    "drv_t3",
    "ent_tx",
    "ent_t3",
    "driver_change",
    "deferre4",
    "oeilleres_on",
    "avis_pos",
    "avis_neg",
    "recul",
    "poids_rel",
    "corde_rel",
    "ljours_repos",
    "repos_inconnu",
    "lp_prec",
    "prec_inconnu",
]

# Variables connues dès le matin : cote de référence au lieu des pools.
FEATURES_MATIN = ["lp_ref"] + [f for f in FEATURES if f not in ("lp_mkt", "lsp")]

# Modèle de place (régression logistique) : les deux pools + la régularité.
FEATURES_PLACE = [
    "lpp_brut",
    "lq_place",
    "lp_mkt",
    "k3",
    "mus_faute",
    "mus_top3",
    "mus_moy",
    "tx_place",
    "deferre4",
    "drv_t3",
    "ent_t3",
    "inedit",
    "attele",
    "monte",
    "obstacle",
    "lgains_course",
]


def construire(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les variables du modèle. df doit contenir p_mkt (voir probas.completer_mises)."""
    df = df.copy()
    df = df.join(musique_features(df["musique"]))
    df = df.join(stats_cumulees(df, "driver", "drv"))
    df = df.join(stats_cumulees(df, "entraineur", "ent"))
    df = df.join(historique_cheval(df))
    g = df["course_id"]
    nbc = df["nb_courses"].fillna(0)
    df["lp_mkt"] = np.log(df["p_mkt"].clip(lower=1e-4))
    df["lp_ref"] = np.log(df["p_ref"].clip(lower=1e-4)) if "p_ref" in df.columns else df["lp_mkt"]
    sp = (df["mise_p_c"] / df["pool_p"]).where(lambda x: x > 0)
    df["lsp"] = np.log(sp.clip(lower=1e-4)).fillna(df["lp_mkt"])
    df["lq_place"] = np.log((sp * df["k_places"].clip(lower=1)).clip(lower=1e-4, upper=0.999)).fillna(df["lp_mkt"])
    df["k3"] = (df["k_places"] == 3).astype(float)
    if "pp_brut" in df.columns:
        pp = df["pp_brut"].clip(1e-4, 1 - 1e-4)
        df["lpp_brut"] = np.log(pp / (1 - pp)).fillna(0.0)
    df["attele"] = df["discipline"].eq("ATTELE").astype(float)
    df["monte"] = df["discipline"].eq("MONTE").astype(float)
    df["obstacle"] = df["discipline"].isin(["HAIE", "STEEPLECHASE", "CROSS"]).astype(float)
    df["tx_vict"] = (df["nb_victoires"].fillna(0) + 0.5) / (nbc + 5)
    df["tx_place"] = (df["nb_places"].fillna(0) + 1.5) / (nbc + 5)
    df["lgains_course"] = np.log1p(df["gains_carriere"].fillna(0) / 100 / (nbc + 1))
    df["lgains_annee"] = np.log1p(df["gains_annee"].fillna(0) / 100)
    df["inedit"] = df["inedit"].astype(float).fillna(0)
    df["driver_change"] = df["driver_change"].astype(float).fillna(0)
    df["deferre4"] = df["deferre"].eq("DEFERRE_ANTERIEURS_POSTERIEURS").astype(float)
    df["oeilleres_on"] = (~df["oeilleres"].fillna("SANS_OEILLERES").eq("SANS_OEILLERES")).astype(float)
    df["avis_pos"] = df["avis_entraineur"].eq("POSITIF").astype(float)
    df["avis_neg"] = df["avis_entraineur"].eq("NEGATIF").astype(float)
    hd = df["handicap_distance"]
    df["recul"] = ((hd - hd.groupby(g).transform("min")) / 25).fillna(0)
    hp = df["handicap_poids"]
    df["poids_rel"] = ((hp - hp.groupby(g).transform("mean")) / 10).fillna(0)
    nbp = df.groupby(g)["num"].transform("count")
    df["corde_rel"] = (df["place_corde"] / nbp).where(df["discipline"].eq("PLAT"), 0).fillna(0)
    df["repos_inconnu"] = df["jours_repos"].isna().astype(float)
    df["ljours_repos"] = np.log1p(df["jours_repos"].fillna(30))
    df["prec_inconnu"] = df["lp_prec"].isna().astype(float)
    df["lp_prec"] = df["lp_prec"].fillna(df["lp_mkt"])
    for c in ("mus_moy", "mus_der"):
        df[c] = df[c].fillna(8.0)
    df["mus_top3"] = df["mus_top3"].fillna(0.2)
    df["age"] = df["age"].fillna(df["age"].median())
    return df
