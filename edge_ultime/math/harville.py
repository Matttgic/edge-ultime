"""Harville escompté de Lo & Bacon-Shone (1ʳᵉ place intacte, λ₂=0,76 et λ₃=0,62 conditionnels)."""
from __future__ import annotations

from collections.abc import Sequence

LAMBDA2 = 0.76
LAMBDA3 = 0.62


def harville_place_probs(
    win_probs: Sequence[float],
    places: int = 3,
    l2: float = LAMBDA2,
    l3: float = LAMBDA3,
) -> list[float]:
    """Calcule la probabilité d'être dans les `places` premiers sans biaiser la 1ʳᵉ place.

    Conformément à Lo & Bacon-Shone :
    - rang 1 : probabilité exacte `p_i` (inchangée, aucune puissance appliquée avant le 1er rang) ;
    - rang 2 conditionnel : poids proportionnels à `p_j ** l2` ;
    - rang 3 conditionnel : poids proportionnels à `p_k ** l3`.
    """
    n = len(win_probs)
    if n == 0:
        return []
    clipped = [max(1e-9, float(p)) for p in win_probs]
    s = sum(clipped)
    p = [v / s for v in clipped]

    if places <= 1:
        return [round(v, 8) for v in p]

    w2 = [v**l2 for v in p]
    w2_tot = sum(w2)
    out = list(p)  # P(rang 1 = i) = p[i]

    if places == 2:
        for i in range(n):
            p2_i = 0.0
            for a in range(n):
                if a == i:
                    continue
                denom_a = w2_tot - w2[a]
                if denom_a > 0:
                    p2_i += p[a] * (w2[i] / denom_a)
            out[i] += p2_i
        return [min(1.0, round(v, 8)) for v in out]

    # places >= 3 :exact O(n^3) sûr (nb partants PMU <= 24)
    w3 = [v**l3 for v in p]
    w3_tot = sum(w3)
    for a in range(n):
        pa = p[a]
        denom_2 = w2_tot - w2[a]
        if denom_2 <= 0:
            continue
        for b in range(n):
            if b == a:
                continue
            p_ab = pa * (w2[b] / denom_2)
            out[b] += p_ab  # b termine 2e
            denom_3 = w3_tot - w3[a] - w3[b]
            if denom_3 > 0:
                factor = p_ab / denom_3
                for c in range(n):
                    if c != a and c != b:
                        out[c] += factor * w3[c]  # c termine 3e
    return [min(1.0, round(v, 8)) for v in out]
