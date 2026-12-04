"""Crée exemples/defauts/ : textes à défauts PLANTÉS, dont la bonne réponse est connue (verite.json)."""

import json
from pathlib import Path

DOSSIER = Path(__file__).parent / "exemples" / "defauts"

# Chaque fichier : ses paragraphes, et les défauts attendus (catégorie + extrait).
FICHIERS = {
    "fautes.txt": {
        "paragraphes": [
            "Les élèves ont présenter leurs projets devant le comité.",
            "Ils sont arrivé hier à Lyon.",
            "La reunion a duré deux heures.",
        ],
        "attendus": [
            {"categorie": "faute", "extrait": "ont présenter"},
            {"categorie": "faute", "extrait": "sont arrivé"},
            {"categorie": "faute", "extrait": "reunion"},
        ],
    },
    "manques.txt": {
        "paragraphes": [
            "Le directeur a présenté le bilan de l'année. Il a ensuite annoncé que",
            "Trois raisons expliquent ce choix :",
            "La séance a été levée à 18 h.",
            "Le budget prévu est de 4 500.",
        ],
        "attendus": [
            {"categorie": "manque", "extrait": "annoncé que"},
            {"categorie": "manque", "extrait": "Trois raisons expliquent ce choix"},
            {"categorie": "manque", "extrait": "4 500"},
        ],
    },
    "incoherences.txt": {
        "paragraphes": [
            "La réunion aura lieu le 12 mars à Lyon.",
            "Trente participants sont attendus.",
            "Comme convenu, la réunion du 14 mars a commencé à 9 h, "
            "devant les vingt-cinq participants attendus.",
        ],
        "attendus": [
            {"categorie": "incoherence", "extrait": "14 mars"},
            {"categorie": "incoherence", "extrait": "vingt-cinq participants attendus"},
        ],
    },
    "propre.txt": {
        "paragraphes": [
            "La bibliothèque municipale ouvre ses portes à 9 h et les ferme à 18 h.",
            "Chaque lecteur peut emprunter cinq livres pendant trois semaines.",
            "Les ouvrages rendus en retard sont signalés par un courriel.",
        ],
        "attendus": [],
    },
}


# fautes.txt corrigé, même découpage en paragraphes.
FAUTES_CORRIGE = [
    "Les élèves ont présenté leurs projets devant le comité.",
    "Ils sont arrivés hier à Lyon.",
    "La réunion a duré deux heures.",
]


def main():
    DOSSIER.mkdir(parents=True, exist_ok=True)
    verite = {}
    for nom, contenu in FICHIERS.items():
        # Paragraphes séparés par une ligne vide : un paragraphe = un bloc à la lecture.
        (DOSSIER / nom).write_text("\n\n".join(contenu["paragraphes"]) + "\n", encoding="utf-8")
        verite[nom] = contenu["attendus"]
    (DOSSIER / "verite.json").write_text(json.dumps(verite, ensure_ascii=False, indent=2), encoding="utf-8")
    # Référence pour l'agent corriger : fautes.txt avec ses trois fautes corrigées.
    (DOSSIER / "fautes_corrige.txt").write_text("\n\n".join(FAUTES_CORRIGE) + "\n", encoding="utf-8")

    autres = ["verite.json", "fautes_corrige.txt"]
    print(f"Dossier exemples/defauts/ : {len(FICHIERS) + len(autres)} fichiers créés")
    for nom in sorted(list(FICHIERS) + autres):
        nb = len(verite.get(nom, []))
        print(f"  {nom}" + ("" if nom in autres else f" ({nb} défaut(s) attendu(s))"))


if __name__ == "__main__":
    main()
