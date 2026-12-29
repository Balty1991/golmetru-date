"""Jurnalul predicțiilor: ce am spus, înainte de start. Doar se adaugă rânduri, pe ramura ``arhiva``, care nu se rescrie niciodată.

Rulare: ``python3 arhiva.py out arhiva``. Un rând nou apare doar când predicția unui meci din următoarele 36 de ore e nouă sau s-a schimbat.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

ORE = 36


def ultimele(dosar: Path) -> Dict[int, List[Any]]:
    """Ultimul rând al fiecărui meci, din cele mai noi 4 zile de jurnal (un meci intră cu cel mult 36 de ore înainte)."""
    out: Dict[int, List[Any]] = {}
    for f in sorted(dosar.glob("*/*.jsonl"))[-4:]:
        for r in f.read_text(encoding="utf-8").splitlines():
            x = json.loads(r)
            out[x["id"]] = [x["t"], x["k"], x["p"]]
    return out


def adauga(stare: Dict[str, Any], dosar: Path, acum: datetime) -> int:
    f = "%Y-%m-%dT%H:%M:%SZ"
    at, pana, stiute, noi = acum.strftime(f), (acum + timedelta(hours=ORE)).strftime(f), ultimele(dosar), []
    for i, p in sorted(stare["pred"].items(), key=lambda x: (x[1]["t"], int(x[0]))):
        if at < p["t"] <= pana and "s" not in p and stiute.get(int(i)) != [p["t"], p["k"], p["kp"]]:
            noi.append({"scris": at, "id": int(i), "t": p["t"], "h": p["h"], "a": p["a"], "k": p["k"], "p": p["kp"]})
    if noi:
        cale = dosar / at[:7] / f"{at[:10]}.jsonl"
        cale.parent.mkdir(parents=True, exist_ok=True)
        with cale.open("a", encoding="utf-8") as g:
            g.writelines(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in noi)
    return len(noi)


if __name__ == "__main__":
    n = adauga(json.loads((Path(sys.argv[1]) / "stare.json").read_text(encoding="utf-8")), Path(sys.argv[2]), datetime.now(timezone.utc))
    print(f"Jurnal: {n} rânduri noi.")
