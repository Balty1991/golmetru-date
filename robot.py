"""Robotul Golmetru: ia meciurile și prețurile de la furnizor, calculează șansele și scrie fișierele aplicației.

    GOLMETRU_KEY=… python3 robot.py <dosar public>

În <dosar public>/date: meciuri.json, rezultate.json, rezumat.json (forma lor e în README). În <dosar public>/stare.json: predicțiile salvate,
rezultatele echipelor și biletele exemplu ale zilei. Predicția unui meci se mai schimbă doar până la start. Folosește doar biblioteca standard."""
from __future__ import annotations

import collections
import json
import math
import os
import random
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import sanse as S

API = "https://sports.bzzoiro.com/api/v2/"
RO = ZoneInfo("Europe/Bucharest")
INAINTE, FORMA_ZILE, ZILE = 5, 75, 14
W_REF = 0.75             # cât contează casa de referință față de mediana tuturor
MIN_VIU = 300            # de la atâtea predicții salvate înainte de start, istoricul le arată doar pe ele
TOP = ("Champions League", "Premier League", "La Liga", "Serie A", "Bundesliga", "Ligue 1", "Europa League", "Conference League", "Liga Portugal", "Eredivisie", "Championship", "Scottish Premiership", "Segunda División",
       "Ligue 2", "Serie B", "Saudi Pro League", "League One", "League Two")
# Sponsorii din numele ligilor care sunt case de pariuri nu au ce căuta în aplicație.
# Regula generală prinde cuvintele cu „bet” la început sau la sfârșit; restul sunt cele fără „bet” în nume.
CASE = re.compile(r"\b(Sky ?Bet|Admiral ?Bet|Te Apuesto|William Hill|Paddy Power|Casa Pariurilor|bet\w*|\w+bet|Stoiximan|Unibet|Bwin|Fortuna|Tipsport|Tipico|Ladbrokes|Winamax|Winmasters|Mozzart|Parimatch|"
                  r"SportPesa|Caliente|Codere|LeoVegas|PokerStars|888 ?sport|Lvbet|Stake)\b", re.I)
PIETE = {"1x2": ("1x2", {"1": "1", "HOME": "1", "X": "X", "DRAW": "X", "2": "2", "AWAY": "2"}), "btts": ("gg", {"YES": "da", "NO": "nu"}),
         **{f"over_under_{str(x).replace('.', '')}": (f"o{x}", {"OVER": "da", "UNDER": "nu"}) for x in S.LINII}}


class Api:
    def __init__(self, key: str):
        self.key, self.cereri = key, 0

    def get(self, cale: str, **p: Any) -> Any:
        url = cale if cale.startswith(API) else API + cale + ("?" + urlencode(p) if p else "")
        for i in range(4):
            self.cereri += 1
            try:
                rq = urllib.request.Request(url, headers={"Authorization": f"Token {self.key}", "Accept": "application/json", "User-Agent": "golmetru/1.0"})
                with urllib.request.urlopen(rq, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code not in (429, 500, 502, 503, 504) or i == 3:
                    raise RuntimeError(f"{cale.split('?')[0]}: HTTP {e.code}") from None
                time.sleep(min(20, float(e.headers.get("Retry-After") or 2 ** i)))
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if i == 3:
                    raise RuntimeError(f"{cale.split('?')[0]}: rețea") from None
                time.sleep(2 ** i)

    def pagini(self, cale: str, **p: Any) -> List[Dict[str, Any]]:
        out, js = [], self.get(cale, limit=200, **p)
        for _ in range(80):
            out += (js or {}).get("results") or []
            if not (js or {}).get("next"):
                break
            nxt = js["next"].replace("http://", "https://", 1)
            if not nxt.startswith(API):
                raise RuntimeError("pagina următoare e pe alt domeniu")
            js = self.get(nxt)
        return out


def utc(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def meci(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Meciul din răspunsul furnizorului, redus la ce folosim."""
    def nume(x):
        return x.get("name") if isinstance(x, dict) else x

    def nr(plat, obiect):
        return e.get(plat) if e.get(plat) is not None else (e.get(obiect) or {}).get("id") if isinstance(e.get(obiect), dict) else e.get(plat)
    if not (e.get("id") and e.get("event_date") and nume(e.get("home_team")) and nume(e.get("away_team"))):
        return None
    st, s = str(e.get("status") or "").lower(), (e.get("home_score"), e.get("away_score"))
    return {"id": e["id"], "t": iso(utc(e["event_date"])), "lid": nr("league_id", "league"), "hid": nr("home_team_id", "home_team"), "aid": nr("away_team_id", "away_team"),
            "h": nume(e["home_team"]), "a": nume(e["away_team"]), "st": st, "s": [int(x) for x in s] if st == "finished" and None not in s else None,
            "hh": [[str(r.get("date"))[:10], r.get("home"), r.get("away"), r.get("score")] for r in ((e.get("head_to_head") or {}).get("recent_matches") or [])[:4]
                   if r.get("score")]}


def tinte(js: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Șansele pieței dintr-o comparație de prețuri: casa de referință, amestecată cu mediana celorlalte."""
    ref: S.Preturi = {}
    med: S.Preturi = {}
    for mk, outs in ((js or {}).get("markets") or {}).items():
        if mk not in PIETE or not isinstance(outs, dict):
            continue
        k, nume = PIETE[mk]
        for o in outs.values():
            i = nume.get(str(o.get("outcome") or "").strip().upper())
            b = {c: v["decimal_odds"] for c, v in (o.get("bookmakers") or {}).items() if v and isinstance(v.get("decimal_odds"), (int, float)) and v["decimal_odds"] > 1}
            if i and len(b) >= 2:
                med.setdefault(k, {})[i] = statistics.median(b.values())
            if i and "pinnacle" in b:
                ref.setdefault(k, {})[i] = b["pinnacle"]
    return amestec(S.tinte(ref), S.tinte(med))


def amestec(r: Dict[str, float], m: Dict[str, float]) -> Dict[str, float]:
    t = {k: W_REF * r[k] + (1 - W_REF) * m[k] if k in r and k in m else r.get(k, m.get(k)) for k in {**m, **r}}
    if "1" in t:
        s = t["1"] + t["X"] + t["2"]
        t.update({k: t[k] / s for k in "1X2"})
    return t


def forma(rez: List[list], echipa: int, inainte: str) -> Optional[Dict[str, Any]]:
    """Ultimele 10 meciuri din orice competiție: rez = [data, id gazde, id oaspeți, goluri, goluri, id meci]."""
    r = sorted((x for x in rez if echipa in (x[1], x[2]) and x[0] < inainte), key=lambda x: (x[0], x[5]), reverse=True)[:10]
    if echipa is None or len(r) < 3:
        return None
    g = [(x[3], x[4]) if x[1] == echipa else (x[4], x[3]) for x in r]
    return {"f": "".join("W" if a > b else "D" if a == b else "L" for a, b in g[:6]), "gf": sum(a for a, _ in g), "ga": sum(b for _, b in g), "n": len(g)}


def clasament(js: Any) -> Dict[int, Dict[str, Any]]:
    rows = list((js or {}).get("standings") or (js or {}).get("results") or [])
    if not rows and isinstance((js or {}).get("groups"), dict):
        rows = [r for g in js["groups"].values() if isinstance(g, list) for r in g]
    rows = [r for r in rows if isinstance(r, dict)]
    return {r["team_id"]: {"pos": r["position"], "pt": r.get("pts") if r.get("pts") is not None else r.get("points")} for r in rows if r.get("team_id") and r.get("position")}


def fel(k: str) -> str:
    return "gol" if k[0] in "ou" else "gg" if k in ("gg", "ng") else "win" if k in ("1", "2") else "np"


def nume_liga(n: str) -> str:
    return re.sub(r"\s{2,}", " ", CASE.sub("", n)).strip(" -–|·")


def exemplu(ms: List[Dict[str, Any]], zile: List[str], lo: float, hi: float, n: int, samanta: str, folosite: set, acum: str) -> Optional[List[list]]:
    """Un bilet exemplu cu cota corectă între lo și hi: ligi mari, piețe amestecate, meciuri nefolosite la celelalte exemple."""
    rnd, best = random.Random(samanta), None
    pool = {x["id"]: (x, [(k, v) for k, v in S.optiuni(x["p"]).items() if 0.56 <= v <= 0.74]) for x in ms if x["d"] in zile and x["id"] not in folosite and x["t"] > acum}
    pool = {i: v for i, v in pool.items() if v[1]}
    if len(pool) < n:
        return None
    rang = {i: TOP.index(x["l"]) if x["l"] in TOP else 40 for i, (x, _) in pool.items()}
    for _ in range(8000):
        s = [(pool[i][0], *rnd.choice(pool[i][1])) for i in rnd.sample(list(pool), n)]
        if not lo <= 1 / math.prod(v for *_, v in s) <= hi:
            continue
        lg, mk = collections.Counter(x["l"] for x, *_ in s), collections.Counter(fel(k) for _, k, _ in s)
        nota = -sum(rang[x["id"]] for x, *_ in s) / n - 3 * max(0, max(lg.values()) - 2) - 2 * max(0, max(mk.values()) - math.ceil(n / 2)) - (5 if len(mk) < 2 else 0)
        if best is None or nota > best[0]:
            best = (nota, s)
    if not best:
        return None
    folosite.update(x["id"] for x, *_ in best[1])
    return [[x["id"], k] for x, k, _ in sorted(best[1], key=lambda z: z[0]["t"])]


def bilete(ms: List[Dict[str, Any]], stare: Dict[str, Any], azi, acum: str) -> List[Dict[str, Any]]:
    """Exemplele zilei: alese o dată, la prima rulare din zi, apoi nu se mai schimbă."""
    if stare["bilete"].get("d") != azi.isoformat():
        zi, folosite, out = [(azi + timedelta(days=i)).isoformat() for i in range(5)], set(), []
        for zile, lo, hi, c in ((zi[:1], 9.2, 11, 5), (zi[1:4], 9.2, 11, 5), (zi, 45, 56, 9)):
            legs = exemplu(ms, zile, lo, hi, c, f"{zile[0]}|{zile[-1]}|{hi}", folosite, acum)
            if legs:
                out.append({"legs": legs})
        stare["bilete"] = {"d": azi.isoformat(), "l": out}
    ok = {x["id"] for x in ms}
    return [b for b in stare["bilete"]["l"] if all(i in ok for i, _ in b["legs"])]


def arhiveaza(stare: Dict[str, Any], azi) -> List[Dict[str, Any]]:
    """Biletele exemplu din zilele trecute, cu scorul fiecărui meci: rămân toate, ieșite sau nu. Aplicația le primește pe ultimele 60."""
    b = stare["bilete"]
    if b.get("d") and b["d"] != azi.isoformat() and not any(x["d"] == b["d"] for x in stare["bilete_vechi"]):
        for x in b["l"]:
            legs = [(stare["pred"].get(str(i)), k) for i, k in x["legs"]]
            stare["bilete_vechi"].append({"d": b["d"], "l": [{"i": i, "k": k, "t": p["t"], "h": p["h"], "a": p["a"], "p": round(S.optiuni(p["p"])[k], 3)}
                                                             for (i, _), (p, k) in zip(x["legs"], legs) if p and "p" in p]})
    for x in stare["bilete_vechi"]:
        for y in x["l"]:
            s = (stare["pred"].get(str(y["i"])) or {}).get("s")
            if s and "s" not in y:
                y["s"] = s
    return [x for x in reversed(stare["bilete_vechi"][-60:]) if x["l"]]


def _sum(x: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"n": len(x), "p": round(sum(y["p"] for y in x) / len(x), 4), "w": sum(y["w"] for y in x)}


def statistici(h: List[Dict[str, Any]]) -> Dict[str, Any]:
    zile = collections.defaultdict(list)
    for y in h:
        zile[y["d"]].append(y)
    b = [(n, [y for y in h if lo <= y["p"] < hi]) for n, lo, hi in (("50–60%", .5, .6), ("60–65%", .6, .65), ("65–70%", .65, .7), ("70–75%", .7, .76))]
    k = [(g, [y for y in h if fel(y["k"]) == g]) for g in ("gol", "np", "win", "gg")]
    return {"from": h[-1]["d"], "to": h[0]["d"], "all": _sum(h), "b": [{"x": n, **_sum(x)} for n, x in b if x], "k": [{"x": n, **_sum(x)} for n, x in k if x],
            "days": [{"d": d, **_sum(zile[d])} for d in sorted(zile, reverse=True)[:ZILE]]}


def zi_ro(t: str) -> str:
    return utc(t).astimezone(RO).date().isoformat()


def citeste(evs: List[Any]) -> Dict[int, Dict[str, Any]]:
    """Meciurile bune, după id. Unul stricat se sare; dacă sunt stricate peste jumătate, ceva s-a schimbat la furnizor și nu scriem nimic."""
    out, rele = {}, 0
    for e in evs:
        try:
            m = meci(e)
        except Exception as x:
            rele += 1
            print(f"::warning::meci stricat ({e.get('id') if isinstance(e, dict) else '?'}): {type(x).__name__}")
            continue
        if m:
            out[m["id"]] = m
    if rele > len(evs) / 2:
        raise RuntimeError(f"{rele} din {len(evs)} meciuri sunt stricate")
    return out


def ruleaza(api: Any, stare: Dict[str, Any], vechi: List[Dict[str, Any]], acum: datetime) -> Dict[str, Any]:
    """Întoarce cele trei fișiere și aduce ``stare`` la zi. ``vechi`` = istoricul calculat ulterior, de dinainte de prima rulare."""
    for k, v in (("pred", {}), ("rez", []), ("bilete", {}), ("bilete_vechi", []), ("ligi", {})):
        stare.setdefault(k, v)
    at, azi = iso(acum), acum.astimezone(RO).date()
    stare.setdefault("din", at)
    inceput = azi - timedelta(days=4 if stare["rez"] else FORMA_ZILE)
    ev = citeste(api.pagini("events/", date_from=inceput.isoformat(), date_to=(azi + timedelta(days=INAINTE + 1)).isoformat()))
    if not ev:
        raise RuntimeError("furnizorul nu a trimis niciun meci")
    # rezultatele echipelor, pentru formă
    rez = {r[5]: r for r in stare["rez"]}
    rez.update({m["id"]: [m["t"][:10], m["hid"], m["aid"], *m["s"], m["id"]] for m in ev.values() if m["s"]})
    limita = (azi - timedelta(days=FORMA_ZILE)).isoformat()
    stare["rez"] = sorted((r for r in rez.values() if r[0] >= limita), key=lambda r: (r[0], r[5]))
    # scorul predicțiilor salvate; meciurile anulate ies
    for i, p in list(stare["pred"].items()):
        m = ev.get(int(i))
        if m and m["s"]:
            p["s"] = m["s"]
        elif m and m["st"] in ("postponed", "cancelled", "canceled", "abandoned"):
            del stare["pred"][i]
        elif "s" not in p and p["t"] < iso(acum - timedelta(days=4)):
            del stare["pred"][i]
    zile = {(azi + timedelta(days=o)).isoformat() for o in range(-1, INAINTE + 1)}
    alese = [m for m in ev.values() if zi_ro(m["t"]) in zile and m["st"] not in ("postponed", "cancelled", "canceled", "abandoned", "unresolved")]
    noi = [m for m in alese if m["t"] > at and m["st"] != "finished"]

    def pret(m):
        try:
            return m["id"], tinte(api.get(f"events/{m['id']}/odds/comparison/"))
        except Exception as e:  # prețuri lipsă sau stricate: meciul rămâne cu ultima predicție
            return m["id"], e
    with ThreadPoolExecutor(6) as ex:
        T = dict(ex.map(pret, noi))
    rele = [e for e in T.values() if isinstance(e, Exception)]
    if noi and len(rele) > len(noi) / 2:
        raise RuntimeError(f"prea multe prețuri lipsă ({len(rele)} din {len(noi)}): {rele[0]}")
    for m in noi:
        t = T[m["id"]]
        try:
            f = None if isinstance(t, Exception) else S.potriveste(t)
        except (ArithmeticError, ValueError):
            f = None
        if f:
            g = S.tabel(*f)
            q = S.din_tabel(g)
            k, p = S.principala(S.optiuni(q))
            stare["pred"][str(m["id"])] = {"t": m["t"], "k": k, "kp": round(p, 3), "p": {i: round(v, 3) for i, v in q.items()}, "xg": round(f[0] + f[1], 2),
                                           "g": [[round(v * 100, 1) for v in r[:5]] for r in g[:5]], "h": m["h"], "a": m["a"], "l": m["lid"]}
        elif str(m["id"]) in stare["pred"]:
            stare["pred"][str(m["id"])]["t"] = m["t"]   # fără preț acum: rămâne ultima predicție
    cu = [m for m in alese if str(m["id"]) in stare["pred"]]
    ligi = {m["lid"] for m in cu if m["lid"]}

    def liga(i):
        try:
            if str(i) not in stare["ligi"]:
                js = api.get(f"leagues/{i}/") or {}
                tara = js.get("country")
                stare["ligi"][str(i)] = [js.get("name") or "", (tara.get("name") if isinstance(tara, dict) else tara) or ""]
            return i, clasament(api.get(f"leagues/{i}/standings/"))
        except Exception:
            return i, {}
    with ThreadPoolExecutor(6) as ex:
        C = dict(ex.map(liga, ligi))
    # curățat la fiecare rulare: lista caselor poate crește; o ligă rămasă fără nume ia numele țării
    for v in stare["ligi"].values():
        v[0] = nume_liga(v[0]) or v[1]
    ms = []
    for m in sorted(cu, key=lambda x: (x["t"], x["id"])):
        s, (ln, tara) = stare["pred"][str(m["id"])], stare["ligi"].get(str(m["lid"]), ["", ""])
        x = {"id": m["id"], "t": m["t"], "d": zi_ro(m["t"]), "l": ln, "c": tara, "h": m["h"], "a": m["a"], **{k: s[k] for k in ("p", "k", "kp", "xg", "g")}}
        if m["s"]:
            x["s"] = m["s"]
        for lit, e in (("hi", m["hid"]), ("ai", m["aid"])):
            z = {**(forma(stare["rez"], e, m["t"][:10]) or {}), **C.get(m["lid"], {}).get(e, {})}
            if z:
                x[lit] = z
        if m["hh"]:
            x["hh"] = m["hh"]
        ms.append(x)
    viu = [{"d": zi_ro(p["t"]), "h": p["h"], "a": p["a"], "s": p["s"], "l": stare["ligi"].get(str(p["l"]), [""])[0], "k": p["k"], "p": p["kp"],
            "w": int(S.iesit(p["k"], *p["s"]))} for p in sorted(stare["pred"].values(), key=lambda p: p["t"], reverse=True) if "s" in p and S.LO <= p["kp"] <= S.HI]
    doar_viu = len(viu) >= MIN_VIU
    h = viu if doar_viu else viu + [y for y in vechi if y["d"] < zi_ro(stare["din"])]
    st = statistici(h) if h else None
    if st:
        st["live"] = _sum(viu) if viu else {"n": 0, "p": 0, "w": 0}   # doar cele salvate înainte de start
    trecute = arhiveaza(stare, azi)
    # predicțiile vechi păstrează doar ce trebuie istoricului
    for p in stare["pred"].values():
        if zi_ro(p["t"]) < min(zile):
            for k in ("p", "g", "xg"):
                p.pop(k, None)
    ultimele = {z["d"] for z in st["days"]} if st else set()
    return {"meciuri": ms, "rezultate": [y for y in h if y["d"] in ultimele],
            "rezumat": {"gen": at, "live_from": stare["din"], "only_live": doar_viu, "tickets": bilete(ms, stare, azi, at), "past": trecute, "stats": st}}


def scrie(f: Path, d: Any) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> int:
    key = os.environ.get("GOLMETRU_KEY", "").strip()
    if not key:
        print("Lipsește secretul GOLMETRU_KEY (cheia furnizorului de date).")
        return 1
    out, aici = Path(sys.argv[1]), Path(__file__).parent
    fs, api, t0 = out / "stare.json", Api(key), time.time()
    stare = json.loads(fs.read_text(encoding="utf-8")) if fs.exists() else {}
    d = ruleaza(api, stare, json.loads((aici / "istoric.json").read_text(encoding="utf-8")), datetime.now(timezone.utc))
    for n, x in d.items():
        scrie(out / "date" / f"{n}.json", x)
    scrie(fs, stare)
    print(f"{len(d['meciuri'])} meciuri, {len(d['rezultate'])} rezultate, {len(d['rezumat']['tickets'])} bilete, {api.cereri} cereri, {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
