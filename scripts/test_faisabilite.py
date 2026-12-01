# Test de faisabilité : pour chaque site candidat, vérifie robots.txt, status, taille du HTML et nombre de liens.
import requests                                         # pour les requêtes HTTP
from urllib.robotparser import RobotFileParser          # module standard qui lit et interprète un robots.txt
from urllib.parse import urlparse                       # pour extraire le domaine d'une URL
from bs4 import BeautifulSoup                           # pour parser le HTML

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"  # un UA de navigateur

candidates = [                                                                     # une page par source à tester
    "https://huggingface.co/models?pipeline_tag=summarization&sort=downloads",     # idée principale : liste des modèles de résumé
    "https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3",                   # idée principale : une page de modèle (model card)
    "https://arxiv.org/list/cs.CL/recent",                                         # plan B : publications récentes en NLP
    "https://proceedings.neurips.cc/paper_files/paper/2024",                       # plan B : actes NeurIPS 2024
]

for url in candidates:                                  # on teste chaque site un par un
    domain = f"{urlparse(url).scheme}://{urlparse(url).netloc}"   # ex : https://huggingface.co
    rp = RobotFileParser(domain + "/robots.txt")        # prépare la lecture du robots.txt du site
    try:                                                # le robots.txt peut être inaccessible : on protège l'appel
        rp.read()                                       # télécharge et interprète le robots.txt
        allowed = rp.can_fetch(UA, url)                 # True si cette page est autorisée pour notre User-Agent
    except Exception:                                   # en cas de problème de lecture…
        allowed = "?"                                   # …on note "inconnu"
    try:                                                # la requête elle-même peut échouer (timeout, DNS…)
        r = requests.get(url, headers={"User-Agent": UA}, timeout=15)   # UNE seule requête par site : on reste poli
        soup = BeautifulSoup(r.text, "html.parser")     # on parse la page reçue
        title = soup.title.get_text(strip=True)[:45] if soup.title else ""   # titre de la page (repère une page de blocage)
        n_links = len(soup.find_all("a", href=True))    # nombre de liens : quasi 0 = page générée en JavaScript ou bloquée
        print(f"{urlparse(url).netloc + urlparse(url).path[:25]:55} robots={allowed!s:5} status={r.status_code} html={len(r.text):>8} liens={n_links:>4} titre='{title}'")  # résumé par site
    except requests.exceptions.RequestException as e:   # erreur réseau
        print(f"{urlparse(url).netloc:55} ERREUR : {e}")    # on affiche l'erreur et on passe au site suivant

import re                                                                       # pour reconnaître un lien de modèle avec une expression régulière

for page in [0, 1]:                                                             # on teste les 2 premières pages de la liste
    url = f"https://huggingface.co/models?pipeline_tag=summarization&sort=downloads&p={page}"   # ?p= : le numéro de page
    soup = BeautifulSoup(requests.get(url, headers={"User-Agent": UA}, timeout=15).text, "html.parser")   # télécharge et parse la page
    hrefs = [a["href"] for a in soup.find_all("a", href=True)]                  # tous les liens de la page
    models = [h for h in hrefs if re.fullmatch(r"/[\w.-]+/[\w.-]+", h)          # un lien de modèle a la forme /organisation/nom…
              and not h.startswith(("/docs", "/spaces", "/datasets", "/blog"))] # …en excluant les sections du site qui ont la même forme
    print(f"page {page} : {len(models)} modèles, ex : {models[:3]}")            # combien de modèles, et les 3 premiers

card = BeautifulSoup(requests.get("https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3",   # une fiche de modèle
                     headers={"User-Agent": UA}, timeout=15).text, "html.parser")
print(card.get_text(" ", strip=True)[2000:2400])                                # un extrait du texte : la model card est-elle bien là ?