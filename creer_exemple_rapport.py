"""Crée exemples/longs/rapport.txt (rapport annuel, 12 paragraphes, sans défaut) et sa vérité attendue."""

import json
from pathlib import Path

DOSSIER = Path(__file__).parent / "exemples" / "longs"

PARAGRAPHES = [
    # B1 à B3 : le contexte
    "L'association Vivre ensemble à Bellevue rassemble les habitants du quartier depuis sa création en 2009.",
    "Son objectif est de créer du lien entre les générations et de rendre le quartier plus agréable à vivre.",
    "Ce rapport présente le bilan de l'année 2024, approuvé par le conseil d'administration en janvier 2025.",
    # B4 à B8 : les activités de l'année
    "Au 31 décembre 2024, l'association comptait 230 adhérents, contre 195 adhérents un an plus tôt.",
    "Le jardin partagé a accueilli 48 familles. La récolte a atteint 320 kilogrammes de légumes, partagés entre les participants.",
    "La fête de quartier du 22 juin 2024 a réuni environ 600 personnes sur la place du marché.",
    "Le budget de l'année s'est élevé à 12 500 euros, financé à 40 % par les cotisations et à 60 % par une subvention de la mairie.",
    "Les ateliers d'aide aux devoirs ont eu lieu chaque mercredi, avec 25 élèves inscrits et 8 bénévoles.",
    # B9 à B12 : les perspectives
    "Pour l'année prochaine, le conseil d'administration souhaite ouvrir un atelier de réparation de vélos.",
    "Un second jardin pourrait voir le jour sur un terrain proposé par la mairie, si le projet est validé.",
    "L'association veut aussi renforcer sa communication grâce à une lettre d'information mensuelle.",
    "Enfin, tous les habitants sont invités à rejoindre les bénévoles pour faire vivre ces projets.",
]

VERITE = {
    "parties": [
        {"theme": "Contexte de l'association", "premier_bloc": "B1"},
        {"theme": "Activités de l'année", "premier_bloc": "B4"},
        {"theme": "Perspectives", "premier_bloc": "B9"},
    ],
    # Chaque fait est écrit EXACTEMENT comme dans le texte.
    "faits_cles": ["230 adhérents", "48 familles", "600 personnes", "12 500 euros", "25 élèves"],
}


def main():
    DOSSIER.mkdir(parents=True, exist_ok=True)
    texte = "\n\n".join(PARAGRAPHES) + "\n"
    # Contrôle : chaque fait clé existe mot pour mot dans le texte.
    for fait in VERITE["faits_cles"]:
        assert fait in texte, fait
    (DOSSIER / "rapport.txt").write_text(texte, encoding="utf-8")
    (DOSSIER / "verite_rapport.json").write_text(json.dumps(VERITE, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Dossier exemples/longs/ : 2 fichiers créés")
    print(f"  rapport.txt ({len(PARAGRAPHES)} paragraphes)")
    print(f"  verite_rapport.json ({len(VERITE['parties'])} parties, {len(VERITE['faits_cles'])} faits clés)")


if __name__ == "__main__":
    main()
