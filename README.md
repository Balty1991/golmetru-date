# Datele Golmetru

Robotul aplicației Golmetru: șanse calculate pentru meciuri de fotbal, din prețurile de pe piață și golurile așteptate. Nu publică prețuri sau nume de case. Rulează cam la 2 ore și scrie pe ramura `gh-pages`.

- `sanse.py`: calculul. `robot.py`: datele, istoricul și biletele exemplu. `istoric.json`: istoricul calculat ulterior, de dinaintea primei rulări.
- `date/meciuri.json`: `{id, t (UTC), d (ziua în România), l, c, h, a, p (șanse), k (predicția principală), kp, xg, g (scoruri %), s?, hi?, ai?, hh?}`
- `date/rezultate.json`: `{d, h, a, s, l, k, p, w}`. `date/rezumat.json`: `{gen, live_from, only_live, tickets, past (biletele exemplu din zilele trecute), stats}`
- Ramura `arhiva`: jurnalul predicțiilor, scris de `arhiva.py`. Un fișier pe zi, câte un rând `{scris, id, t, h, a, k, p}` când predicția unui meci din următoarele 36 de ore e nouă sau se schimbă. Doar se adaugă; istoricul ei din Git arată ce am spus înainte de start.
- Secret necesar: `GOLMETRU_KEY`, cheia furnizorului de date.
