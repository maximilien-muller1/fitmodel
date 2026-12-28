"""Nettoyage de toute la collection : lit `raw`, écrit `clean` (lot 3).

Rejouable à volonté sans re-scraper (D3) : chaque modèle est réécrit en entier (replace + upsert sur model_id),
donc corriger une règle de nettoyage puis relancer met tous les documents à jour, sans doublon.

Lancement : `uv run python -m fitmodel_scraper.clean` (dossier scraper/), ou le service `cleaner` de Docker Compose.
Code de sortie 1 si au moins une fiche n'a pas pu être nettoyée ou a été refusée par le schéma de `clean`.
"""

import sys
from collections import Counter

from pymongo import ReplaceOne
from pymongo.errors import BulkWriteError

from fitmodel_scraper.cleaning import clean_document, is_model
from fitmodel_scraper.storage import CLEAN, RAW, get_database, prepare_database

# Nombre de documents envoyés à MongoDB en une seule requête (bulk) : beaucoup plus rapide qu'un par un
BATCH_SIZE = 500


def write_batch(collection, docs, failures):
    """Écrit un paquet de documents nettoyés ; ceux refusés par le schéma sont ajoutés à `failures`.

    Renvoie le nombre de documents écrits (créés ou remplacés).
    """
    if not docs:
        return 0
    # Remplacement complet + upsert : un champ devenu absent disparaît aussi de clean, et pas de doublon
    operations = [ReplaceOne({"model_id": doc["model_id"]}, doc, upsert=True) for doc in docs]
    try:
        # ordered=False : un document refusé n'empêche pas l'écriture des autres
        result = collection.bulk_write(operations, ordered=False)
        return result.upserted_count + result.matched_count
    except BulkWriteError as error:
        details = error.details
        for write_error in details["writeErrors"]:
            # "index" = position de l'opération refusée dans le paquet
            failures.append((docs[write_error["index"]]["model_id"], write_error["errmsg"]))
        return details["nUpserted"] + details["nMatched"]


def main() -> int:
    client, db = get_database()
    prepare_database(db)
    raw, clean = db[RAW], db[CLEAN]

    total = raw.count_documents({})
    if total == 0:
        print("Attention : la collection raw est vide (lancer d'abord la collecte)")

    written = 0
    failures: list[tuple[str, str]] = []
    missing = Counter()  # nombre de fiches par champ manquant, pour repérer un changement du site
    not_models = []  # dépôts écartés : ce ne sont pas des modèles (voir is_model)
    batch = []
    for raw_doc in raw.find():
        if not is_model(raw_doc):
            not_models.append(raw_doc["model_id"])
            continue
        try:
            doc = clean_document(raw_doc)
        except (KeyError, TypeError, ValueError) as error:  # document raw incomplet ou inattendu
            failures.append((raw_doc.get("model_id", str(raw_doc["_id"])), f"{type(error).__name__}: {error}"))
            continue
        missing.update(doc["missing_fields"])
        batch.append(doc)
        if len(batch) >= BATCH_SIZE:
            written += write_batch(clean, batch, failures)
            batch = []
    written += write_batch(clean, batch, failures)
    # Un dépôt écarté a pu être écrit dans clean par une version précédente du nettoyage : on l'en retire
    clean.delete_many({"model_id": {"$in": not_models}})

    print(f"{written}/{total} fiches nettoyées dans '{CLEAN}', {len(failures)} en échec")
    print(f"  écartés, pas des modèles (0 paramètre) : {len(not_models)}")
    for field, count in sorted(missing.items()):
        print(f"  champ absent : {field} = {count}")
    for model_id, reason in failures[:5]:
        print(f"  échec : {model_id} : {reason[:300]}")
    client.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
