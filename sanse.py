"""Șansele unui meci, calculate din prețurile pieței: scoatem marja, apoi găsim golurile așteptate care se potrivesc cel mai bine cu toate piețele deodată."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

LINII = (1.5, 2.5, 3.5)
N = 9                    # scoruri 0–8 pentru fiecare echipă
LO, HI = 0.50, 0.75      # predicția principală: șansa cea mai mare din interval
Preturi = Dict[str, Dict[str, float]]


def fara_marja(o: Dict[str, float]) -> Dict[str, float]:
    """Metoda puterii: p = (1/cotă)^k, cu suma 1. Scoate mai multă marjă de la surprize, ca în realitate."""
    q = {i: 1 / x for i, x in o.items()}
    lo, hi = 0.5, 2.0
    for _ in range(40):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if sum(x ** k for x in q.values()) > 1 else (lo, k)
    s = sum(x ** lo for x in q.values())
    return {i: x ** lo / s for i, x in q.items()}


def tinte(p: Preturi) -> Dict[str, float]:
    """{'1x2': {'1','X','2'}, 'gg': {'da','nu'}, 'o2.5': {'da','nu'}…} → șansele pieței."""
    t: Dict[str, float] = {}
    for piata, o in p.items():
        o = {i: x for i, x in o.items() if x and x > 1.0}
        if len(o) != (3 if piata == "1x2" else 2) or not 0.97 < sum(1 / x for x in o.values()) < 1.25:
            continue
        f = fara_marja(o)
        t.update(f if piata == "1x2" else {piata: f["da"]})
    return t


def tabel(lh: float, la: float, ro: float) -> List[List[float]]:
    """Șansa fiecărui scor: Poisson, cu corecția Dixon–Coles la 0–0, 1–0, 0–1 și 1–1."""
    ph = [math.exp(-lh) * lh ** i / math.factorial(i) for i in range(N)]
    pa = [math.exp(-la) * la ** i / math.factorial(i) for i in range(N)]
    g = [[x * y for y in pa] for x in ph]
    g[0][0] *= max(0.0, 1 - lh * la * ro)
    g[0][1] *= max(0.0, 1 + lh * ro)
    g[1][0] *= max(0.0, 1 + la * ro)
    g[1][1] *= max(0.0, 1 - ro)
    s = sum(map(sum, g))
    return [[x / s for x in r] for r in g]


def din_tabel(g: List[List[float]]) -> Dict[str, float]:
    q = dict.fromkeys(("1", "X", "2", "gg", *(f"o{x}" for x in LINII)), 0.0)
    for i, r in enumerate(g):
        for j, x in enumerate(r):
            q["1" if i > j else "X" if i == j else "2"] += x
            if i and j:
                q["gg"] += x
            for ln in LINII:
                if i + j > ln:
                    q[f"o{ln}"] += x
    return q


def potriveste(t: Dict[str, float]) -> Optional[Tuple[float, float, float]]:
    """(goluri gazde, goluri oaspeți, corecția) cele mai apropiate de șansele pieței (Gauss–Newton). Cere 1X2 și cel puțin o linie de goluri."""
    if "1" not in t or not any(k[0] == "o" for k in t):
        return None
    chei = list(t)

    def r(v):
        q = din_tabel(tabel(math.exp(v[0]), math.exp(v[1]), v[2]))
        return [(q[k] - t[k]) / math.sqrt(t[k] * (1 - t[k])) for k in chei] + [0.15 * (v[2] + 0.05)]
    v = [math.log(1.45) + 0.8 * (t["1"] - t["2"]), math.log(1.45) - 0.8 * (t["1"] - t["2"]), -0.05]
    e = r(v)
    for _ in range(12):
        J = []
        for i in range(3):
            w = v[:]
            w[i] += 1e-4
            J.append([(a - b) / 1e-4 for a, b in zip(r(w), e)])
        A = [[sum(a * b for a, b in zip(J[i], J[j])) + (1e-6 if i == j else 0) for j in range(3)] for i in range(3)]
        d = _rezolva(A, [-sum(a * b for a, b in zip(J[i], e)) for i in range(3)])
        pas = 1.0
        while pas > 0.05:
            w = [min(1.8, max(-2.5, v[0] + pas * d[0])), min(1.8, max(-2.5, v[1] + pas * d[1])), min(0.15, max(-0.25, v[2] + pas * d[2]))]
            f = r(w)
            if sum(x * x for x in f) < sum(x * x for x in e):
                break
            pas /= 2
        else:
            break
        gata = sum(x * x for x in e) - sum(x * x for x in f) < 1e-10
        v, e = w, f
        if gata:
            break
    return math.exp(v[0]), math.exp(v[1]), v[2]


def _rezolva(A: List[List[float]], b: List[float]) -> List[float]:
    M = [r[:] + [x] for r, x in zip(A, b)]
    n = len(b)
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(M[k][i]))
        M[i], M[p] = M[p], M[i]
        for k in range(i + 1, n):
            f = M[k][i] / M[i][i]
            M[k] = [x - f * y for x, y in zip(M[k], M[i])]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (M[i][n] - sum(M[i][k] * x[k] for k in range(i + 1, n))) / M[i][i]
    return x


def optiuni(q: Dict[str, float]) -> Dict[str, float]:
    r = {"1": q["1"], "2": q["2"], "1X": q["1"] + q["X"], "X2": q["X"] + q["2"], "gg": q["gg"], "ng": 1 - q["gg"]}
    for ln in LINII:
        r.update({f"o{ln}": q[f"o{ln}"], f"u{ln}": 1 - q[f"o{ln}"]})
    return r


def principala(r: Dict[str, float]) -> Tuple[str, float]:
    c = {k: v for k, v in r.items() if LO <= v <= HI}
    k = max(c, key=c.get) if c else min((k for k in r if r[k] > HI), key=r.get)
    return k, r[k]


def iesit(k: str, h: int, a: int) -> bool:
    if k[0] in "ou":
        return (h + a > float(k[1:])) == (k[0] == "o")
    return {"1": h > a, "2": a > h, "1X": h >= a, "X2": a >= h, "gg": h > 0 and a > 0, "ng": not (h > 0 and a > 0)}[k]
