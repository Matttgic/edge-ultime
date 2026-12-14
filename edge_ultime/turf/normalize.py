"""Transformation des réponses JSON du PMU en lignes plates (courses, partants, cotes)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

POOL_GAGNANT = "E_SIMPLE_GAGNANT"
POOL_PLACE = "E_SIMPLE_PLACE"

NAN = float("nan")


def course_id(d: date, reunion: int, course: int) -> str:
    return f"{d.isoformat()}_R{reunion}C{course}"


def _ms_to_iso(ms: int | None, offset_ms: int | None) -> str | None:
    if ms is None:
        return None
    tz = timezone(timedelta(milliseconds=offset_ms or 0))
    return datetime.fromtimestamp(ms / 1000, tz).isoformat(timespec="minutes")


def _get(d: dict | None, *path, default=None):
    cur: Any = d
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return default
        cur = cur[p]
    return cur


def _arrivee_str(ordre) -> str:
    """[[4],[16],[12]] -> '4-16-12' ; ex aequo : '4=7-12'."""
    if not ordre:
        return ""
    return "-".join("=".join(str(n) for n in pos) for pos in ordre)


# --------------------------------------------------------------------------
# Programme
# --------------------------------------------------------------------------
def courses_du_programme(prog: dict, d: date) -> list[dict]:
    """Une ligne par course du programme (toutes réunions, tous pays)."""
    rows = []
    for reu in _get(prog, "programme", "reunions", default=[]) or []:
        quinte = {
            (_get(p, "course", "numReunion"), _get(p, "course", "numOrdre"))
            for p in reu.get("parisEvenement", []) or []
            if str(p.get("codePari", "")).endswith("QUINTE_PLUS")
        }
        for c in reu.get("courses", []) or []:
            r, n = c.get("numReunion"), c.get("numOrdre")
            paris = {p.get("codePari") for p in c.get("paris", []) or []}
            incidents = ";".join(
                f"{i.get('type')}:{','.join(str(x) for x in i.get('numeroParticipants', []))}"
                for i in c.get("incidents", []) or []
            )
            rows.append(
                {
                    "course_id": course_id(d, r, n),
                    "date": d.isoformat(),
                    "reunion": r,
                    "course": n,
                    "libelle": c.get("libelle"),
                    "pays": _get(reu, "pays", "code"),
                    "hippodrome_code": _get(c, "hippodrome", "codeHippodrome") or _get(reu, "hippodrome", "code"),
                    "hippodrome": _get(c, "hippodrome", "libelleCourt") or _get(reu, "hippodrome", "libelleCourt"),
                    "nature": reu.get("nature"),
                    "audience": reu.get("audience"),
                    "depart": _ms_to_iso(c.get("heureDepart"), c.get("timezoneOffset")),
                    "depart_ts": c.get("heureDepart"),
                    "discipline": c.get("discipline"),
                    "specialite": c.get("specialite"),
                    "categorie": c.get("categorieParticularite"),
                    "condition_sexe": c.get("conditionSexe"),
                    "condition_age": c.get("conditionAge"),
                    "distance": c.get("distance"),
                    "montant_prix": c.get("montantPrix"),
                    "corde": c.get("corde"),
                    "parcours": c.get("parcours"),
                    "type_piste": c.get("typePiste"),
                    "penetrometre": _get(c, "penetrometre", "intitule"),
                    "nb_declares": c.get("nombreDeclaresPartants"),
                    "statut": c.get("statut"),
                    "arrivee": _arrivee_str(c.get("ordreArrivee")),
                    "incidents": incidents,
                    "quinte": (r, n) in quinte,
                    "offre_sg": POOL_GAGNANT in paris,
                    "offre_sp": POOL_PLACE in paris,
                }
            )
    return rows


def course_terminee(row: dict) -> bool:
    return bool(row.get("arrivee")) or str(row.get("statut", "")).startswith("ARRIVEE")


# --------------------------------------------------------------------------
# Combinaisons (mises par cheval) et rapports définitifs
# --------------------------------------------------------------------------
def pools(combi: dict | None) -> dict[str, dict]:
    """{pariType: {"total": €, "ts": ms, "mises": {num: €}}} pour les simples."""
    out: dict[str, dict] = {}
    for bloc in _get(combi, "combinaisons", default=[]) or []:
        t = bloc.get("pariType")
        if t not in (POOL_GAGNANT, POOL_PLACE):
            continue
        mises = {}
        for c in bloc.get("listeCombinaisons", []) or []:
            nums = c.get("combinaison") or []
            if len(nums) == 1 and c.get("totalEnjeu") is not None:
                mises[int(nums[0])] = c["totalEnjeu"] / 100.0
        total = bloc.get("totalEnjeu")
        out[t] = {
            "total": total / 100.0 if total is not None else NAN,
            "ts": bloc.get("updateTime"),
            "mises": mises,
        }
    return out


def dividendes(rapports: list | None) -> dict[str, dict]:
    """{pariType: {"rembourse": bool, "div": {num: € pour 1 €}, "nb": int}} pour les simples."""
    out: dict[str, dict] = {}
    for bloc in rapports or []:
        t = bloc.get("typePari")
        if t not in (POOL_GAGNANT, POOL_PLACE):
            continue
        div: dict[int, float] = {}
        for r in bloc.get("rapports", []) or []:
            comb = str(r.get("combinaison", "")).strip()
            v = r.get("dividendePourUnEuro")
            if v is None:
                base = bloc.get("miseBase") or 100
                v = (r.get("dividende") or 0) * 100 / base
            for part in comb.replace("=", "-").split("-"):
                if part.strip().isdigit():
                    div[int(part)] = v / 100.0
        out[t] = {"rembourse": bool(bloc.get("rembourse")), "div": div, "nb": len(bloc.get("rapports") or [])}
    return out


# --------------------------------------------------------------------------
# Partants
# --------------------------------------------------------------------------
def partants(
    part: dict | None,
    d: date,
    reunion: int,
    course: int,
    combi: dict | None = None,
    rapports: list | None = None,
) -> tuple[list[dict], dict]:
    """Lignes partants + résumé course (pools, nombre de partants, places payées)."""
    cid = course_id(d, reunion, course)
    pl = pools(combi)
    dv = dividendes(rapports)
    pg, pp = pl.get(POOL_GAGNANT, {}), pl.get(POOL_PLACE, {})
    dg, dp = dv.get(POOL_GAGNANT), dv.get(POOL_PLACE)
    rows = []
    for p in _get(part, "participants", default=[]) or []:
        num = p.get("numPmu")
        partant = p.get("statut") == "PARTANT"
        direct = p.get("dernierRapportDirect") or {}
        ref = p.get("dernierRapportReference") or {}
        gains = p.get("gainsParticipant") or {}
        div_g = div_p = NAN
        if partant and dg is not None:
            div_g = dg["div"].get(num, 0.0)
        if partant and dp is not None:
            div_p = dp["div"].get(num, 0.0)
        rows.append(
            {
                "course_id": cid,
                "date": d.isoformat(),
                "reunion": reunion,
                "course": course,
                "num": num,
                "nom": p.get("nom"),
                "id_cheval": p.get("idCheval"),
                "statut": p.get("statut"),
                "age": p.get("age"),
                "sexe": p.get("sexe"),
                "race": p.get("race"),
                "driver": p.get("driver"),
                "entraineur": p.get("entraineur"),
                "proprietaire": p.get("proprietaire"),
                "driver_change": p.get("driverChange"),
                "oeilleres": p.get("oeilleres"),
                "deferre": p.get("deferre"),
                "place_corde": p.get("placeCorde"),
                "handicap_distance": p.get("handicapDistance"),
                "handicap_poids": p.get("handicapPoids"),
                "poids_monte": p.get("poidsConditionMonte"),
                "handicap_valeur": p.get("handicapValeur"),
                "musique": p.get("musique"),
                "nb_courses": p.get("nombreCourses"),
                "nb_victoires": p.get("nombreVictoires"),
                "nb_places": p.get("nombrePlaces"),
                "nb_2e": p.get("nombrePlacesSecond"),
                "nb_3e": p.get("nombrePlacesTroisieme"),
                "gains_carriere": _get(gains, "gainsCarriere"),
                "gains_annee": _get(gains, "gainsAnneeEnCours"),
                "gains_annee_prec": _get(gains, "gainsAnneePrecedente"),
                "inedit": p.get("indicateurInedit"),
                "avis_entraineur": p.get("avisEntraineur"),
                "jument_pleine": p.get("jumentPleine"),
                "supplement": p.get("supplement"),
                "pays_entrainement": p.get("paysEntrainement"),
                "cote_ref": ref.get("rapport"),
                "cote_ref_ts": ref.get("dateRapport"),
                "cote": direct.get("rapport"),
                "cote_ts": direct.get("dateRapport"),
                "favori": direct.get("favoris"),
                "tendance": direct.get("nombreIndicateurTendance"),
                "mise_g": pg.get("mises", {}).get(num, NAN) if partant else NAN,
                "mise_p": pp.get("mises", {}).get(num, NAN) if partant else NAN,
                "arrivee": p.get("ordreArrivee"),
                "incident": p.get("incident"),
                "temps": p.get("tempsObtenu"),
                "red_km": p.get("reductionKilometrique"),
                "ecart_prec": _get(p, "distanceChevalPrecedent", "libelleCourt"),
                "div_g": div_g,
                "div_p": div_p,
            }
        )
    resume = {
        "nb_partants": sum(1 for r in rows if r["statut"] == "PARTANT"),
        "pool_g": pg.get("total", NAN),
        "pool_p": pp.get("total", NAN),
        "pool_ts": pg.get("ts") or pp.get("ts"),
        "nb_places_payees": len(dp["div"]) if dp else None,
        "rembourse_g": dg["rembourse"] if dg else None,
        "rembourse_p": dp["rembourse"] if dp else None,
        "resultats": bool(dg or dp),
    }
    return rows, resume


def snapshot_rows(part: dict | None, combi: dict | None, cid: str, ts_ms: int, depart_ts: int | None) -> list[dict]:
    """Relevé pré-course : cote affichée + mises gagnant/placé par cheval."""
    pl = pools(combi)
    pg, pp = pl.get(POOL_GAGNANT, {}), pl.get(POOL_PLACE, {})
    minutes = (depart_ts - ts_ms) / 60000 if depart_ts else NAN
    rows = []
    for p in _get(part, "participants", default=[]) or []:
        num = p.get("numPmu")
        direct = p.get("dernierRapportDirect") or {}
        rows.append(
            {
                "course_id": cid,
                "ts": ts_ms,
                "minutes_avant": round(minutes, 2),
                "num": num,
                "statut": p.get("statut"),
                "cote": direct.get("rapport"),
                "cote_ts": direct.get("dateRapport"),
                "cote_ref": (p.get("dernierRapportReference") or {}).get("rapport"),
                "mise_g": pg.get("mises", {}).get(num, NAN),
                "mise_p": pp.get("mises", {}).get(num, NAN),
                "pool_g": pg.get("total", NAN),
                "pool_p": pp.get("total", NAN),
                "pool_ts": pg.get("ts"),
            }
        )
    return rows
