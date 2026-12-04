"""Démonstration des agents structurer et synthétiser.

Partie 1 : tests sans LLM des contrôles faits par le code.
Partie 2 : structure et synthèse avec le LLM, mesurées sur un rapport dont la vérité est connue.
"""

import json
import sys
from pathlib import Path

from agent_structurer import Section, construire_prompt_structurer, construire_structure, noeud_structurer
from agent_synthetiser import (
    PointCle,
    Synthese,
    construire_prompt_synthetiser,
    controler_synthese,
    limiter_extrait,
    noeud_synthetiser,
    trouver_bloc_synthese,
)
from contenu_llm import preparer_document, textes_par_bloc
from controle_sortie import nombres_du_texte, nombres_inventes
from lecture import lire_chemin
from modele import BlocTexte, Document
from travail import document_de_travail

EXEMPLES = Path(__file__).parent / "exemples"
RAPPORT = EXEMPLES / "longs" / "rapport.txt"
AUTRES = ["exemple.docx", "exemple.csv", "images/cercle_rouge.png", "defauts/manques.txt"]


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


def document_texte(*paragraphes):
    blocs = [BlocTexte(contenu=p, source=f"paragraphe {i}") for i, p in enumerate(paragraphes, start=1)]
    return Document(nom="test", type_fichier="texte", blocs=blocs)


def sections(*paires):
    return [Section(titre=t, premier_bloc=b) for t, b in paires]


def chaque_bloc_une_fois(structure, ids):
    tous = [b for s in structure["sections"] for b in s["blocs"]]
    return tous == ids


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def partie_1():
    print("=== Partie 1 : sans LLM")
    ok("nombres_du_texte(« 4 500 euros ») = {4500}", nombres_du_texte("4 500 euros") == {"4500"})
    ok("nombres_du_texte(« 12,5 % ») = {12.5}", nombres_du_texte("12,5 %") == {"12.5"})
    ok("nombres_du_texte(« 10 15 ») = deux nombres", nombres_du_texte("10 15") == {"10", "15"})
    ok("nombres_du_texte(« 18 h 30 ») = {18, 30}", nombres_du_texte("18 h 30") == {"18", "30"})
    source = "Le budget prévu est de 4 500 euros."
    ok("nombres_inventes : « 5 400 » absent -> signalé", nombres_inventes("Budget : 5 400 euros.", source) == ["5400"])
    ok("nombres_inventes : « 4500 » présent -> non signalé", nombres_inventes("Budget : 4500 euros.", source) == [])
    ok("nombres_inventes : « 4 500 » présent -> non signalé", nombres_inventes("Budget : 4 500 euros.", source) == [])

    ids = ["B1", "B2", "B3", "B4", "B5"]
    textes = {"B1": "Contexte.", "B2": "Suite du contexte.", "B3": "Activités.",
              "B4": "Bilan 2024.", "B5": "Perspectives pour 2025."}
    s = construire_structure(sections(("Contexte", "B1"), ("Activités", "B3"), ("Perspectives", "B5")), ids, textes)
    ok("structure : cas normal",
       s["sections"] == [{"titre": "Contexte", "blocs": ["B1", "B2"]},
                         {"titre": "Activités", "blocs": ["B3", "B4"]},
                         {"titre": "Perspectives", "blocs": ["B5"]}] and s["notes"] == [])
    s = construire_structure(sections(("Contexte", "B1"), ("Inconnue", "B9"), ("Suite", "B3")), ids, textes)
    ok("structure : identifiant inconnu ignoré",
       [x["titre"] for x in s["sections"]] == ["Contexte", "Suite"] and "1 section(s) ignorée(s) : bloc inconnu" in s["notes"])
    s = construire_structure(sections(("Contexte", "B1"), ("Suite", "B3"), ("Doublon", "B3")), ids, textes)
    ok("structure : doublon de premier bloc (la première gardée)",
       [x["titre"] for x in s["sections"]] == ["Contexte", "Suite"] and chaque_bloc_une_fois(s, ids))
    s = construire_structure(sections(("Activités", "B3")), ids, textes)
    print(f"    notes : {s['notes']}")
    ok("structure : première section absente de B1 -> « Début du document » ajoutée",
       s["sections"][0] == {"titre": "Début du document", "blocs": ["B1", "B2"]})
    s = construire_structure([], ids, textes)
    ok("structure : liste vide -> une seule section « Document »",
       s["sections"] == [{"titre": "Document", "blocs": ids}])
    s = construire_structure(sections(("Contexte", "B1"), ("Bilan 2023", "B3"), ("Bilan 2024", "B4")), ids, textes)
    ok("structure : titre avec un nombre inventé -> « Partie 2 »",
       [x["titre"] for x in s["sections"]] == ["Contexte", "Partie 2", "Bilan 2024"])
    s = construire_structure(sections(("C", "B4"), ("A", "B1"), ("B", "B2"), ("X", "B7")), ids, textes)
    ok("structure : chaque bloc dans une seule section, dans l'ordre", chaque_bloc_une_fois(s, ids))
    # (c) Le nombre d'un titre doit venir des blocs de SA partie (2025 n'est que dans B5).
    s = construire_structure(sections(("Contexte", "B1"), ("Projets 2025", "B3")), ids, textes)
    ok("(c) « Projets 2025 » sur B3-B5 (2025 dans B5) : gardé",
       [x["titre"] for x in s["sections"]] == ["Contexte", "Projets 2025"])
    s = construire_structure(sections(("Contexte", "B1"), ("Projets 2025", "B3"), ("Fin", "B5")), ids, textes)
    ok("(c) « Projets 2025 » sur B3-B4 (sans 2025) : « Partie 2 »",
       [x["titre"] for x in s["sections"]] == ["Contexte", "Partie 2", "Fin"])

    document = document_texte("Le budget prévu est de 4 500 euros.", "La fête a réuni 600 personnes.")
    synthese = Synthese(
        resume="Le budget est de 5 400 euros.",
        points_cles=[
            PointCle(texte="Le budget est de 4 500 euros.", bloc="B1", extrait="budget prévu est de 4 500 euros"),
            PointCle(texte="La fête a eu lieu.", bloc="B2", extrait="une fête inventée"),
            PointCle(texte="La fête a réuni 700 personnes.", bloc="B2", extrait="réuni 600 personnes"),
        ],
    )
    resume_ok, nombres, points, notes = controler_synthese(synthese, textes_par_bloc(document))
    print(f"    notes : {notes}")
    ok("synthèse : un point valide gardé", [p["bloc"] for p in points] == ["B1"])
    ok("synthèse : extrait introuvable écarté", "écarté : « La fête a eu lieu. » : extrait introuvable dans le document" in notes)
    ok("synthèse : point avec un nombre inventé écarté", "écarté : « La fête a réuni 700 personnes. » : nombre(s) absent(s) du bloc cité B2 : 700" in notes)
    ok("synthèse : résumé avec un nombre inventé signalé", not resume_ok and nombres == ["5400"])

    rapport = document_texte(
        "L'association comptait 230 adhérents.",
        "Le jardin a accueilli 48 familles.",
        "Le budget s'est élevé à 12 500 euros, financé à 40 % et à 60 % par la mairie.",
    )
    textes_rapport = textes_par_bloc(rapport)
    _, _, points, notes = controler_synthese(Synthese(resume="Bilan.", points_cles=[
        PointCle(texte="Le jardin a accueilli 230 familles.", bloc="B2", extrait="accueilli 48 familles"),
    ]), textes_rapport)
    ok("(a) « 230 familles » citant un bloc sans 230 : écarté (230 est pourtant dans B1)",
       points == [] and notes == ["écarté : « Le jardin a accueilli 230 familles. » : nombre(s) absent(s) du bloc cité B2 : 230"])
    _, _, points, _ = controler_synthese(Synthese(resume="Bilan.", points_cles=[
        PointCle(texte="Budget de 12 500 euros, 40 % et 60 %.", bloc="B3", extrait="Le budget s'est élevé à 12 500 euros"),
    ]), textes_rapport)
    ok("(b) « 12 500 euros, 40 % et 60 % » citant son bloc : gardé", [p["bloc"] for p in points] == ["B3"])

    csv = lire_chemin(EXEMPLES / "exemple.csv")
    textes_csv = textes_par_bloc(csv)
    ok("(d) extrait pris dans le profil d'un tableau : accepté",
       trouver_bloc_synthese("Âge : entier, 1 vide(s)", textes_csv, "B1") == "B1")
    ok("(d) extrait inconnu : refusé", trouver_bloc_synthese("Salaire : décimal", textes_csv, "B1") is None)

    bloc_long = "Le budget de l'année s'est élevé à 12 500 euros, financé par les cotisations."
    extrait_12 = "Le budget de l'année s'est élevé à 12 500 euros, financé par"
    limite = limiter_extrait(extrait_12)
    print(f"    (e) {len(extrait_12.split())} mots -> « {limite} » ({len(limite.split())} mots)")
    ok("(e) limiter_extrait : 12 mots -> 10 mots, sous-chaîne exacte du bloc",
       len(extrait_12.split()) == 12 and len(limite.split()) == 10 and limite in bloc_long)

    ok("(f) textes_par_bloc : un tableau donne son profil",
       textes_csv["B1"].startswith("Tableau « exemple.csv »"))
    ok("(f) textes_par_bloc : jamais ses lignes (Hélène, Gérardmer absents)",
       "Hélène" not in textes_csv["B1"] and "Gérardmer" not in textes_csv["B1"])
    ok("prompt synthétiser : phrase des nombres à éviter",
       "Ces nombres ne sont pas dans le document : 5400. Réécris le résumé sans eux."
       in construire_prompt_synthetiser("<document></document>", ["5400"]))

    original = document_texte("Ils sont arrivé hier.")
    travail = document_texte("Ils sont arrivés hier.")
    texte, _ = preparer_document(document_de_travail({"document": original, "document_travail": travail}))
    ok("le texte préparé pour les agents est celui du document de travail",
       "sont arrivés hier" in texte and "sont arrivé hier" not in texte)
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def afficher_structure(structure):
    if structure is None:
        print("  structure : ÉCHEC")
        return
    print("  structure :")
    for section in structure["sections"]:
        print(f"    - {section['titre']} : {', '.join(section['blocs'])}")
    print(f"  notes de structure : {structure['notes'] or 'aucune'}")


def afficher_synthese(synthese):
    if synthese is None:
        print("  synthèse : ÉCHEC")
        return
    print(f"  résumé : {synthese['resume']}")
    print("  points clés :")
    for point in synthese["points_cles"]:
        print(f"    - {point['texte']} [{point['bloc']} « {point['extrait']} »]")
    print(f"  notes de synthèse : {synthese['notes'] or 'aucune'}")


def lancer(document):
    """Lance les deux agents sur l'état {document} et vérifie que le document n'a pas changé."""
    avant = document.model_dump()
    etat = {"document": document, "chemin": []}
    structure = noeud_structurer(etat)
    synthese = noeud_synthetiser(etat)
    afficher_structure(structure["structure"])
    afficher_synthese(synthese["synthese"])
    print(f"  chemins : {structure['chemin']} / {synthese['chemin']}")
    ok("document identique avant et après", document.model_dump() == avant)
    return structure["structure"], synthese["synthese"]


def ecart_de_bloc(obtenu, attendu):
    ecart = abs(int(obtenu[1:]) - int(attendu[1:]))
    return "exact" if ecart == 0 else "à ±1 bloc" if ecart == 1 else "écart"


def mesurer_rapport(structure, synthese, verite):
    if structure is not None:
        nb_parties = len(structure["sections"])
        trop_fine = " -> découpe trop fine" if nb_parties > 5 else ""
        print(f"  nombre de parties obtenues : {nb_parties} (attendu : {len(verite['parties'])}){trop_fine}")
        debuts = [s["blocs"][0] for s in structure["sections"]]
        for partie in verite["parties"]:
            # Le début obtenu le plus proche du début attendu.
            proche = min(debuts, key=lambda b: abs(int(b[1:]) - int(partie["premier_bloc"][1:])))
            print(f"  partie attendue « {partie['theme']} » ({partie['premier_bloc']}) : "
                  f"début obtenu {proche} -> {ecart_de_bloc(proche, partie['premier_bloc'])}")
    if synthese is not None:
        print(f"  essais de synthèse : {synthese['essais']}")
        if synthese["nombres_signales"]:
            reussite = "réussite du second essai" if synthese["resume"] is not None else "échec du second essai"
            print(f"  nombres signalés comme inventés : {synthese['nombres_signales']} ({reussite})")
        else:
            print("  nombres signalés comme inventés : aucun")
        texte = (synthese["resume"] or "") + " " + " ".join(p["texte"] for p in synthese["points_cles"])
        nombres = nombres_du_texte(texte)
        couverts = [f for f in verite["faits_cles"] if nombres_du_texte(f) <= nombres]
        print(f"  faits clés couverts : {len(couverts)}/{len(verite['faits_cles'])} {couverts}")


def partie_2():
    print("=== Partie 2 : avec le LLM")
    verite = json.loads((EXEMPLES / "longs" / "verite_rapport.json").read_text(encoding="utf-8"))
    rapport = lire_chemin(RAPPORT)
    texte, _ = preparer_document(rapport)
    print("--- Prompt complet envoyé à structurer (rapport.txt)")
    print(construire_prompt_structurer(texte))
    print("--- Fin du prompt")
    print()
    print("--- Prompt complet envoyé à synthétiser (rapport.txt)")
    print(construire_prompt_synthetiser(texte))
    print("--- Fin du prompt")
    print()

    print("--- longs/rapport.txt")
    structure, synthese = lancer(rapport)
    mesurer_rapport(structure, synthese, verite)
    print()

    for nom in AUTRES:
        print(f"--- {nom}")
        lancer(lire_chemin(EXEMPLES / nom))
        print()


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    partie_2()


if __name__ == "__main__":
    main()
