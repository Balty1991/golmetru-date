import json
import random
import unittest
from datetime import timedelta

import robot as R
import sanse as S

ACUM = R.utc("2026-12-29T06:00:00Z")


class Fals:
    """Furnizorul, imitat: 40 de meciuri pe zi, cu prețuri scoase dintr-un tabel cunoscut."""
    def __init__(self, acum, scor=None, stare="notstarted", cade=False):
        self.acum, self.scor, self.stare, self.cade = acum, scor, stare, cade

    def pagini(self, cale, date_from, date_to):
        out = []
        for z in range(-1, 6):
            for i in range(40):
                t = ACUM.replace(hour=12) + timedelta(days=z, minutes=i)
                gata = t < self.acum
                out.append({"id": 1000 * (z + 2) + i, "event_date": t.isoformat(), "league_id": i % 9 + 1, "home_team_id": i, "away_team_id": 100 + i, "home_team": f"H{i}", "away_team": f"A{i}",
                            "status": "finished" if gata else self.stare if z == 1 else "notstarted", "home_score": (self.scor or [1, 1])[0] if gata else None,
                            "away_score": (self.scor or [1, 1])[1] if gata else None})
        return out

    def get(self, cale):
        p = cale.split("/")
        if p[0] == "leagues":
            return {"standings": []} if p[2] else {"name": "Liga Portugal Betclic", "country": {"name": "Portugal"}}
        if self.cade:
            raise RuntimeError("cade")
        r = random.Random(p[1])
        q = S.din_tabel(S.tabel(r.uniform(.8, 2.2), r.uniform(.6, 1.8), -.05))

        def pret(x):
            return {b: {"decimal_odds": round(1 / x / 1.05, 3)} for b in ("pinnacle", "a", "b")}
        m = {"1x2": {k: {"outcome": k, "bookmakers": pret(q[v])} for k, v in (("HOME", "1"), ("DRAW", "X"), ("AWAY", "2"))}}
        for ln in S.LINII:
            m[f"over_under_{str(ln).replace('.', '')}"] = {"o": {"outcome": "OVER", "bookmakers": pret(q[f"o{ln}"])}, "u": {"outcome": "UNDER", "bookmakers": pret(1 - q[f"o{ln}"])}}
        return {"markets": m}


class Sanse(unittest.TestCase):
    def test_gaseste_golurile(self):
        for lh, la in ((1.6, 1.1), (0.7, 2.4), (3.0, 0.4)):
            f = S.potriveste(S.din_tabel(S.tabel(lh, la, -0.08)))
            self.assertAlmostEqual(f[0], lh, 1)
            self.assertAlmostEqual(f[1], la, 1)

    def test_marja_scoasa(self):
        p = S.fara_marja({"1": 1.5, "X": 4.2, "2": 6.5})
        self.assertAlmostEqual(sum(p.values()), 1, 6)
        self.assertLess(p["2"], 1 / 6.5)

    def test_preturi_stricate_nu_trec(self):
        self.assertEqual(S.tinte({"1x2": {"1": 1.5, "X": 4.2}, "gg": {"da": 5, "nu": 5}, "o2.5": {"da": 1.1, "nu": 1.2}}), {})
        self.assertIsNone(S.potriveste({"1": .5, "X": .3, "2": .2}))

    def test_principala(self):
        self.assertEqual(S.principala({"o1.5": .81, "1": .55, "u3.5": .69}), ("u3.5", .69))
        self.assertEqual(S.principala({"1": .99, "2": .01, "o1.5": .8}), ("o1.5", .8))

    def test_iesit(self):
        self.assertTrue(S.iesit("o2.5", 2, 1) and S.iesit("1X", 1, 1) and S.iesit("ng", 1, 0) and not S.iesit("gg", 1, 0) and not S.iesit("2", 1, 0))


class Robot(unittest.TestCase):
    def test_doua_rulari(self):
        st = {}
        d = R.ruleaza(Fals(ACUM), st, [], ACUM)
        self.assertEqual(len(d["meciuri"]), 240)                 # ieri nu are predicție salvată
        self.assertIsNone(d["rezumat"]["stats"])
        self.assertEqual(d["meciuri"][0]["l"], "Liga Portugal")
        self.assertEqual(len(d["rezumat"]["tickets"]), 3)
        azi = {x["id"]: (x["k"], x["kp"]) for x in d["meciuri"] if x["d"] == "2026-12-29"}
        st = json.loads(json.dumps(st))
        # seara: meciurile de azi s-au jucat, cele de mâine sunt amânate
        e = R.ruleaza(Fals(ACUM + timedelta(hours=15), [2, 1], "postponed"), st, [], ACUM + timedelta(hours=15))
        self.assertEqual({x["id"]: (x["k"], x["kp"]) for x in e["meciuri"] if x["d"] == "2026-12-29"}, azi)
        self.assertFalse([x for x in e["meciuri"] if x["d"] == "2026-12-30"])
        self.assertEqual(e["rezumat"]["stats"]["all"]["n"], 40)
        self.assertEqual({y["w"] for y in e["rezultate"]} <= {0, 1}, True)
        self.assertTrue(e["rezumat"]["tickets"][0] == d["rezumat"]["tickets"][0])

    def test_biletele_raman(self):
        st = {}
        d = R.ruleaza(Fals(ACUM), st, [], ACUM)
        self.assertEqual(d["rezumat"]["past"], [])
        for zile in (1, 2, 5):
            st = json.loads(json.dumps(st))
            la = ACUM + timedelta(days=zile)
            e = R.ruleaza(Fals(la, [2, 1]), st, [], la)
        p = [x for x in e["rezumat"]["past"] if x["d"] == "2026-12-29"]
        self.assertEqual([[[y["i"], y["k"]] for y in x["l"]] for x in reversed(p)], [x["legs"] for x in d["rezumat"]["tickets"]])
        self.assertTrue(all(y["s"] == [2, 1] and 0.5 < y["p"] < 0.8 for x in p for y in x["l"]))

    def test_un_meci_stricat_nu_opreste_robotul(self):
        class Stricat(Fals):
            def pagini(self, cale, date_from, date_to):
                e = super().pagini(cale, date_from, date_to)
                for i in (45, *range(self.multe)):
                    e[i]["event_date"] = "stricat"
                e[46] = "nu e meci"
                return e

            def get(self, cale):
                if cale == "events/2010/odds/comparison/":
                    return {"markets": {"1x2": {"x": "nu e preț"}}}
                return super().get(cale)
        f = Stricat(ACUM)
        f.multe = 0
        self.assertEqual(len(R.ruleaza(f, {}, [], ACUM)["meciuri"]), 237)
        f.multe = 200
        with self.assertRaises(RuntimeError):
            R.ruleaza(f, {}, [], ACUM)

    def test_nume_de_case(self):
        for n, x in (("Superbet", ""), ("Betclic", ""), ("Superbet Liga", "Liga"), ("Liga BetPlay", "Liga"), ("Liga 1 Te Apuesto", "Liga 1"), ("Sky Bet Championship", "Championship"),
                     ("Bundesliga", "Bundesliga"), ("La Liga", "La Liga"), ("Veikkausliiga", "Veikkausliiga"), ("Ekstraklasa", "Ekstraklasa")):
            self.assertEqual(R.nume_liga(n), x)
        st = {"ligi": {"1": ["Superbet", "Romania"]}}
        self.assertIn("Romania", {m["l"] for m in R.ruleaza(Fals(ACUM), st, [], ACUM)["meciuri"]})

    def test_jurnalul_doar_creste(self):
        import tempfile
        import arhiva as A
        st = {}
        R.ruleaza(Fals(ACUM), st, [], ACUM)
        with tempfile.TemporaryDirectory() as d:
            d = R.Path(d)
            n = A.adauga(st, d, ACUM)
            self.assertGreater(n, 0)
            self.assertEqual(A.adauga(st, d, ACUM), 0)
            f, = d.glob("*/*.jsonl")
            vechi = f.read_text(encoding="utf-8")
            r = [json.loads(x) for x in vechi.splitlines()]
            self.assertTrue(all(x["scris"] < x["t"] for x in r))
            st["pred"][str(r[0]["id"])]["kp"] = .123
            self.assertEqual(A.adauga(st, d, ACUM), 1)
            self.assertTrue(f.read_text(encoding="utf-8").startswith(vechi))

    def test_istoricul_real(self):
        h = json.loads((R.Path(R.__file__).parent / "istoric.json").read_text(encoding="utf-8"))
        self.assertEqual(len({(y["d"], y["h"], y["a"]) for y in h}), len(h))
        self.assertTrue(all(y["w"] == int(S.iesit(y["k"], *y["s"])) and S.LO <= y["p"] <= S.HI for y in h))
        self.assertLess(abs(sum(y["p"] - y["w"] for y in h) / len(h)), .03)

    def test_istoricul_vechi_pana_la_prima_rulare(self):
        v = [{"d": d, "h": "a", "a": "b", "s": [1, 0], "l": "", "k": "1", "p": .7, "w": 1} for d in ("2026-12-29", "2026-12-28")]
        self.assertEqual(R.ruleaza(Fals(ACUM), {}, v, ACUM)["rezumat"]["stats"]["all"]["n"], 1)

    def test_fara_preturi_nu_scrie(self):
        with self.assertRaises(RuntimeError):
            R.ruleaza(Fals(ACUM, cade=True), {}, [], ACUM)


if __name__ == "__main__":
    unittest.main()
