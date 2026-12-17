#!/usr/bin/env python3
"""Met à jour les taux affichés dans index.html à partir de la page officielle de Multi-Prêts.

Garde-fous : on ne modifie rien si la page est illisible, si on ne trouve pas
exactement 5 taux plausibles, si la province affichée n'est pas le Québec, ou si un
taux a bougé de plus de 1,5 point par rapport à l'affichage actuel.
Utilisation : python3 scripts/update_rates.py [--source fichier.html] [--target index.html]
"""
import re, sys, os, argparse, datetime, urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Toronto")  # heure du Québec, le serveur de GitHub est en UTC

URL = "https://www.multi-prets.com/fr/courtier-hypothecaire-pier-marc-raymond/options-hypothecaires/nos-taux/"
LABELS = ["1 an fixe", "3 ans fixe", "5 ans fixe", "7 ans fixe", "5 ans variable"]
MOIS = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"]
MAX_ECART = 1.5

def fetch(source):
    if source:
        return open(source, encoding="utf-8").read()
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (compatible; piermarcraymond.ca rate check)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def parse(html):
    # La province par défaut doit être le Québec.
    m = re.search(r'<select[^>]*>(.*?)</select>', html, re.S)
    if m:
        tags = re.findall(r'<option\b[^>]*>', m.group(1))
        qc = [t for t in tags if re.search(r'value=["\']qc["\']', t)]
        if not qc or not re.search(r'\bselected\b', qc[0]):
            raise ValueError("la province affichée n'est pas le Québec")
    vals = re.findall(r'<h3[^>]*animate-percentage[^>]*>\s*(\d{1,2}(?:\.\d{1,2})?)\s*%\s*</h3>', html)
    if len(vals) < 5:
        raise ValueError(f"{len(vals)} taux trouvés au lieu de 5")
    rates = [float(v) for v in vals[:5]]
    if not all(2.0 <= r <= 10.0 for r in rates):
        raise ValueError(f"taux hors de la plage plausible : {rates}")
    return rates

def fr(x):
    return f"{x:.2f}".replace(".", ",") + "\u00a0%"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source"); ap.add_argument("--target", default="index.html")
    ap.add_argument("--today", help="AAAA-MM-JJ, pour les tests")
    a = ap.parse_args()
    try:
        rates = parse(fetch(a.source))
    except Exception as e:
        print(f"ECHEC, rien n'est modifié : {e}"); sys.exit(1)

    targets = [a.target]
    extra = os.path.join(os.path.dirname(os.path.abspath(a.target)), "taux", "index.html")
    if os.path.exists(extra):
        targets.append(extra)
    page = open(a.target, encoding="utf-8").read()
    old = [float(x.replace(",", ".")) for x in re.findall(r'<div class="rate"><b>(\d,\d{2})[\s\u00a0]%</b>', page)]
    if len(old) == 5 and any(abs(n - o) > MAX_ECART for n, o in zip(rates, old)):
        print(f"ECHEC, écart suspect (avant {old}, maintenant {rates}), vérification humaine requise"); sys.exit(1)

    today = datetime.date.fromisoformat(a.today) if a.today else datetime.datetime.now(TZ).date()
    grid = "<!--RATES-START-->\n" + "\n".join(
        f'    <div class="rate"><b>{fr(r)}</b><span>{l}</span></div>' for r, l in zip(rates, LABELS)) + "\n  <!--RATES-END-->"
    date_txt = f"{today.day}\u00a0{MOIS[today.month-1]} {today.year}"
    changed = False
    for path in targets:
        src = open(path, encoding="utf-8").read()
        new = re.sub(r"<!--RATES-START-->.*?<!--RATES-END-->", lambda m: grid, src, flags=re.S)
        new = re.sub(r'(<span id="taux-date" data-iso=")[^"]*(">)[^<]*(</span>)',
                     lambda m: f'{m.group(1)}{today.isoformat()}{m.group(2)}{date_txt}{m.group(3)}', new)
        if new != src:
            open(path, "w", encoding="utf-8").write(new)
            changed = True
    if not changed:
        print("Aucun changement."); return
    if len(old) == 5 and old != rates:
        # Journal des changements, pour apprendre à quelle heure Multi-Prêts met ses taux à jour.
        log = os.path.join(os.path.dirname(os.path.abspath(a.target)), "data", "rates-log.csv")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        nouveau = not os.path.exists(log)
        with open(log, "a", encoding="utf-8") as f:
            if nouveau:
                f.write("detecte_utc,avant,apres\n")
            f.write(f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M},{'|'.join(map(str, old))},{'|'.join(map(str, rates))}\n")
        historique(log, os.path.join(os.path.dirname(os.path.abspath(a.target)), "taux", "index.html"))
    print(f"Taux mis à jour au {date_txt} : {rates}")

def historique(log, page):
    """Réécrit le tableau des 12 derniers changements dans la page des taux."""
    if not (os.path.exists(log) and os.path.exists(page)):
        return
    # Une seule ligne par jour (heure du Québec) : si les taux changent deux fois
    # le même jour, seule la dernière valeur de la journée est affichée.
    # Le journal CSV, lui, garde tous les changements.
    jours = {}
    for l in open(log, encoding="utf-8").read().strip().splitlines()[1:]:
        d, _, ap = l.split(",")
        utc = datetime.datetime.strptime(d, "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
        jours[utc.astimezone(TZ).date()] = ap
    rows = ""
    for jour in sorted(jours, reverse=True)[:12]:
        v = [f"{float(x):.2f}".replace(".", ",") for x in jours[jour].split("|")]
        rows += f"<tr><td>{jour.day}\u00a0{MOIS[jour.month - 1]} {jour.year}</td>" + "".join(f"<td>{x}\u00a0%</td>" for x in v) + "</tr>\n"
    html = open(page, encoding="utf-8").read()
    bloc = "<!--HIST-START-->\n" + rows + "<!--HIST-END-->"
    html = re.sub(r"<!--HIST-START-->.*?<!--HIST-END-->", lambda m: bloc, html, flags=re.S)
    open(page, "w", encoding="utf-8").write(html)

main()
