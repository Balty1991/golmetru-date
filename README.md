# Datele Golmetru

Robotul aplicației Golmetru: șanse calculate pentru meciuri de fotbal, fără cote de la case de pariuri. Rulează la fiecare 2 ore și scrie pe ramura `gh-pages`.

- `sanse.py`: calculul. `robot.py`: datele, istoricul și biletele exemplu. `istoric.json`: istoricul calculat ulterior, de dinaintea primei rulări.
- `date/meciuri.json`: `{id, t (UTC), d (ziua în România), l, c, h, a, p (șanse), k (predicția principală), kp, xg, g (scoruri %), s?, hi?, ai?, hh?}`
- `date/rezultate.json`: `{d, h, a, s, l, k, p, w}`. `date/rezumat.json`: `{gen, live_from, only_live, tickets, past (biletele exemplu din zilele trecute), stats}`
- Secret necesar: `GOLMETRU_KEY`, cheia furnizorului de date.
