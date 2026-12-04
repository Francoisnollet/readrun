"""Démonstration du routeur.

Partie 1 : tests sans LLM (planification et lecture de réponse).
Partie 2 : le routeur appelle le LLM sur quelques demandes.
"""

import sys
from pathlib import Path

from lecture import lire_chemin
from routeur import (
    construire_prompt_routeur,
    decrire_document,
    lire_reponse_routeur,
    noeud_routeur,
    planifier_taches,
)

DOCUMENT_TEST = Path(__file__).parent / "exemples" / "exemple.docx"

DEMANDES = [
    "Corrige les fautes",
    "Corrige et fais une synthèse",
    "Génère un rapport complet",
    "peux-tu structurer et vérifier stp ?",
    "Que contient ce fichier ?",
    "Quelle est la capitale de la France ?",
]


def verifier(libelle, obtenu, attendu):
    """assert avec affichage : OK si le résultat est celui attendu."""
    assert obtenu == attendu, f"{libelle} : obtenu {obtenu!r}, attendu {attendu!r}"
    print(f"OK  {libelle}")


def partie_1():
    """Tests sans LLM : le code décide, quelle que soit la proposition."""
    print("=== Partie 1 : sans LLM")
    verifier(
        "planifier(synthetiser, corriger, xyz, corriger)",
        planifier_taches(["synthetiser", "corriger", "xyz", "corriger"]),
        (["corriger"], ["synthetiser"], False),
    )
    verifier(
        "planifier(structurer, verifier)",
        planifier_taches(["structurer", "verifier"]),
        (["verifier", "structurer"], [], False),
    )
    verifier(
        "planifier(les cinq tâches)",
        planifier_taches(["analyser", "verifier", "corriger", "structurer", "synthetiser"]),
        (["analyser", "verifier", "corriger"], ["structurer", "synthetiser"], False),
    )
    verifier("planifier([])", planifier_taches([]), (["analyser"], [], True))
    verifier("planifier(None)", planifier_taches(None), (["analyser"], [], True))

    verifier(
        "lire_reponse : JSON propre",
        lire_reponse_routeur('{"taches": ["corriger"], "raison": "Demande de correction."}'),
        (["corriger"], "Demande de correction."),
    )
    verifier(
        "lire_reponse : JSON dans un bloc de code Markdown",
        lire_reponse_routeur('```json\n{"taches": ["verifier"], "raison": "Vérification."}\n```'),
        (["verifier"], "Vérification."),
    )
    verifier(
        "lire_reponse : texte sans JSON",
        lire_reponse_routeur("Je pense qu'il faut corriger le document."),
        (None, ""),
    )
    verifier("lire_reponse : chaîne vide", lire_reponse_routeur(""), (None, ""))
    print()


def partie_2():
    """Le routeur appelle le LLM ; le document n'est décrit que par sa nature."""
    print("=== Partie 2 : avec le LLM")
    document = lire_chemin(DOCUMENT_TEST)
    print("--- Prompt complet envoyé au routeur (première demande)")
    print(construire_prompt_routeur(DEMANDES[0], decrire_document(document)))
    print("--- Fin du prompt")
    print()
    for demande in DEMANDES:
        resultat = noeud_routeur({"demande": demande, "document": document, "chemin": []})
        print(f"Demande : {demande}")
        print(f"  taches       : {resultat['taches']}")
        print(f"  taches_apres : {resultat['taches_apres']}")
        print(f"  raison       : {resultat['raison']}")
        print(f"  chemin       : {resultat['chemin']}")
        print()


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    partie_2()


if __name__ == "__main__":
    main()
