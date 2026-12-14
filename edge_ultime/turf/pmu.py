"""Client minimal de l'API publique « turfinfo » du PMU.

Endpoints utilisés (spécialisation INTERNET = pools de pmu.fr) :
- programme du jour : réunions, courses, heures, ordre d'arrivée ;
- participants : chevaux, drivers/jockeys, musique, cotes (référence et directe) ;
- combinaisons : mises totales par cheval des pools e-Simple gagnant / e-Simple placé ;
- rapports-definitifs : dividendes officiels payés.

L'API n'est pas documentée publiquement : chaque lecture est défensive.
Une réponse 204 signifie « pas (encore) de données ».
"""

from __future__ import annotations

import threading
import time
from datetime import date

import requests

BASE_URL = "https://online.turfinfo.api.pmu.fr/rest/client/1/programme"
USER_AGENT = "turf-collecteur/0.1 (+recherche personnelle)"


def date_pmu(d: date) -> str:
    return d.strftime("%d%m%Y")


class PmuError(RuntimeError):
    pass


class PmuClient:
    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: float = 30.0,
        min_interval: float = 0.12,
        retries: int = 4,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.min_interval = min_interval
        self.retries = retries
        self._local = threading.local()
        self._lock = threading.Lock()
        self._last = 0.0
        self.requests_count = 0

    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
            self._local.session = s
        return s

    def _throttle(self) -> None:
        with self._lock:
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def get(self, path: str, params: dict | None = None):
        url = f"{self.base_url}/{path.lstrip('/')}"
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            self._throttle()
            try:
                r = self._session().get(url, params=params, timeout=self.timeout)
                self.requests_count += 1
            except requests.RequestException as exc:  # réseau, timeout
                last_error = exc
            else:
                if r.status_code == 204 or r.status_code == 404:
                    return None
                if r.status_code == 200:
                    if not r.content:
                        return None
                    try:
                        return r.json()
                    except ValueError as exc:
                        last_error = exc
                elif r.status_code in (429, 500, 502, 503, 504):
                    last_error = PmuError(f"HTTP {r.status_code} sur {url}")
                    retry_after = r.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        time.sleep(min(int(retry_after), 60))
                else:
                    raise PmuError(f"HTTP {r.status_code} sur {url}")
            time.sleep(min(2 ** attempt, 20))
        raise PmuError(f"Échec après {self.retries + 1} tentatives : {url} ({last_error})")

    # --- endpoints -------------------------------------------------------
    def programme(self, d: date):
        return self.get(date_pmu(d))

    def participants(self, d: date, reunion: int, course: int):
        return self.get(f"{date_pmu(d)}/R{reunion}/C{course}/participants", {"specialisation": "INTERNET"})

    def combinaisons(self, d: date, reunion: int, course: int):
        return self.get(f"{date_pmu(d)}/R{reunion}/C{course}/combinaisons", {"specialisation": "INTERNET"})

    def rapports_definitifs(self, d: date, reunion: int, course: int):
        return self.get(
            f"{date_pmu(d)}/R{reunion}/C{course}/rapports-definitifs", {"specialisation": "INTERNET"}
        )

    def participants_offline(self, d: date, reunion: int, course: int):
        """Cotes des points de vente (masse « OFFLINE », séparée de la masse internet et ≈ 6 fois plus grosse)."""
        return self.get(f"{date_pmu(d)}/R{reunion}/C{course}/participants", {"specialisation": "OFFLINE"})

    def combinaisons_offline(self, d: date, reunion: int, course: int):
        return self.get(f"{date_pmu(d)}/R{reunion}/C{course}/combinaisons", {"specialisation": "OFFLINE"})

    def rapports_probables(self, d: date, reunion: int, course: int, pari: str = "E_COUPLE_GAGNANT"):
        """Rapports probables de toutes les combinaisons d'un pari (ex. les 120 paires du couplé gagnant)."""
        return self.get(f"{date_pmu(d)}/R{reunion}/C{course}/rapports/{pari}", {"specialisation": "INTERNET"})
