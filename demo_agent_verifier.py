"""Démonstration de l'agent vérifier.

Partie 1 : tests sans LLM des contrôles faits par le code.
Partie 2 : vérification des textes à défauts plantés, mesure du rappel et de la précision
(aucun seuil de réussite : on mesure seulement), puis le scan dégradé.
"""

import json
import sys
from pathlib import Path

from agent_verifier import (
    Probleme,
    construire_prompt_verifier,
    filtrer_problemes,
    noeud_verifier,
    normaliser_espaces,
    trouver_bloc,
)
from contenu_llm import preparer_document
from lecture import creer_bloc_tableau, lire_chemin
from modele import BlocImage, BlocTexte, Document

EXEMPLES = Path(__file__).parent / "exemples"
DOSSIER_DEFAUTS = EXEMPLES / "defauts"
FICHIERS_DEFAUTS = ["fautes.txt", "manques.txt", "incoherences.txt", "propre.txt"]


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def document_de_test():
    """B1 texte, B2 texte OCR, B3 tableau, B4 image avec texte lu."""
    return Document(
        nom="test",
        type_fichier="texte",
        blocs=[
            BlocTexte(contenu="Les élèves ont présenter leurs projets.", source="paragraphe 1"),
            BlocTexte(contenu="Le comité s'est réuni\nà Lyon.", source="page 2 (OCR)", confiance=40),
            creer_bloc_tableau("tableau 1", ["Ville"], [["Marseille"], ["Nantes"]]),
            BlocImage(nom="affiche.png", texte_lu="Entrée libre sur l'image", confiance=80,
                      source="image", octets=b"x"),
        ],
    )


def partie_1():
    print("=== Partie 1 : sans LLM")
    ok("normaliser_espaces", normaliser_espaces("  a \n\n b\t  c ") == "a b c")

    doc = document_de_test()
    ok("trouver_bloc : extrait dans le bloc cité", trouver_bloc("ont présenter", doc, "B1") == "B1")
    ok("trouver_bloc : extrait dans un seul autre bloc (identifiant corrigé)",
       trouver_bloc("réuni à Lyon", doc, "B1") == "B2")
    ok("trouver_bloc : extrait absent", trouver_bloc("n'existe pas", doc, "B1") is None)
    ok("trouver_bloc : extrait de moins de 3 caractères", trouver_bloc(" ab ", doc, "B1") is None)
    ok("trouver_bloc : extrait seulement dans un tableau", trouver_bloc("Marseille", doc, "B3") is None)
    ok("trouver_bloc : apostrophe changée refusée", trouver_bloc("s’est réuni", doc, "B2") is None)
    ok("trouver_bloc : accent changé refusé", trouver_bloc("eleves", doc, "B1") is None)

    bruts = [
        Probleme(categorie="faute", bloc="B2", extrait="réuni à Lyon", explication="Au mauvais bloc."),
        Probleme(categorie="faute", bloc="B1", extrait="ont présenter", explication="Infinitif fautif."),
        Probleme(categorie="faute", bloc="[B1]", extrait="ont  présenter", explication="Doublon."),
        Probleme(categorie="faute", bloc="B4", extrait="réuni à Lyon", explication="Mauvais bloc cité."),
        Probleme(categorie="faute", bloc="B1", extrait="texte inventé", explication="Absent."),
        Probleme(categorie="faute", bloc="B1", extrait="Le", explication="Trop court."),
        Probleme(categorie="incoherence", bloc="B3", extrait="Marseille", explication="Dans un tableau."),
        Probleme(categorie="manque", bloc="B4", extrait="sur l'image", explication="Phrase inachevée."),
    ]
    problemes, notes = filtrer_problemes(bruts, doc)
    resume = [(p["id"], p["categorie"], p["bloc"], p["extrait"]) for p in problemes]
    print(f"    résultat : {resume}")
    ok("filtrer : problèmes valides numérotés dans l'ordre de lecture", resume == [
        ("P1", "faute", "B1", "ont présenter"),
        ("P2", "faute", "B2", "réuni à Lyon"),
        ("P3", "manque", "B4", "sur l'image"),
    ])
    print(f"    notes : {notes}")
    ok("filtrer : une note par écarté (doublon, absent, trop court, tableau)", notes == [
        "écarté : « ont présenter » : doublon",
        "écarté : « réuni à Lyon » : doublon",
        "écarté : « texte inventé » : extrait introuvable dans le document",
        "écarté : « Le » : extrait introuvable dans le document",
        "écarté : « Marseille » : extrait introuvable dans le document",
    ])
    ok("filtrer : ocr True pour un BlocTexte avec confiance", problemes[1]["ocr"] is True)
    ok("filtrer : ocr False pour un texte lu directement", problemes[0]["ocr"] is False)
    ok("filtrer : ocr True pour une image avec texte lu", problemes[2]["ocr"] is True)
    ok("filtrer : question par défaut pour un manque", problemes[2]["question"] == "Que faut-il ajouter ici ?")
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def correspond(extrait_a, extrait_b):
    """Deux extraits correspondent si, normalisés, l'un contient l'autre."""
    a, b = normaliser_espaces(extrait_a), normaliser_espaces(extrait_b)
    return a in b or b in a


def afficher_problemes(resultat):
    """Affiche les problèmes, les notes et le chemin."""
    problemes = resultat["problemes"]
    if problemes is None:
        print("  ÉCHEC de la vérification")
    elif not problemes:
        print("  aucun problème signalé")
    for p in problemes or []:
        print(f"  {p['id']} [{p['categorie']}] {p['bloc']} « {p['extrait']} » (ocr : {p['ocr']})")
        print(f"     explication : {p['explication']}")
        if p["question"]:
            print(f"     question    : {p['question']}")
    print(f"  notes  : {resultat['notes_verification'] or 'aucune'}")
    print(f"  chemin : {resultat['chemin']}")


def mesurer(problemes, attendus):
    """Compare aux défauts attendus. Renvoie (nb trouvés, nb problèmes attendus)."""
    problemes = problemes or []
    nb_trouves = 0
    for attendu in attendus:
        trouves = [p for p in problemes if correspond(p["extrait"], attendu["extrait"])]
        if trouves:
            nb_trouves += 1
            bonne = any(p["categorie"] == attendu["categorie"] for p in trouves)
            etat_categorie = "bonne catégorie" if bonne else f"catégorie {trouves[0]['categorie']} au lieu de {attendu['categorie']}"
            print(f"  attendu « {attendu['extrait']} » : trouvé ({etat_categorie})")
        else:
            print(f"  attendu « {attendu['extrait']} » : manqué")
    nb_justes = 0
    for p in problemes:
        juste = any(correspond(p["extrait"], a["extrait"]) for a in attendus)
        nb_justes += juste
        print(f"  {p['id']} : {'attendu' if juste else 'en trop'}")
    return nb_trouves, nb_justes


def pourcentage(numerateur, denominateur):
    return "n/a" if denominateur == 0 else f"{100 * numerateur / denominateur:.0f} %"


def partie_2():
    print("=== Partie 2 : avec le LLM")
    verite = json.loads((DOSSIER_DEFAUTS / "verite.json").read_text(encoding="utf-8"))
    texte, _ = preparer_document(lire_chemin(DOSSIER_DEFAUTS / "manques.txt"))
    print("--- Prompt complet envoyé (manques.txt)")
    print(construire_prompt_verifier(texte))
    print("--- Fin du prompt")
    print()

    total_attendus = total_trouves = total_rapportes = total_justes = 0
    for nom in FICHIERS_DEFAUTS:
        print(f"--- {nom}")
        document = lire_chemin(DOSSIER_DEFAUTS / nom)
        avant = document.model_dump()
        resultat = noeud_verifier({"document": document, "chemin": []})
        afficher_problemes(resultat)
        ok("document identique avant et après", document.model_dump() == avant)
        attendus = verite[nom]
        nb_trouves, nb_justes = mesurer(resultat["problemes"], attendus)
        nb_rapportes = len(resultat["problemes"] or [])
        print(f"  rappel : {pourcentage(nb_trouves, len(attendus))} ({nb_trouves}/{len(attendus)}) | "
              f"précision : {pourcentage(nb_justes, nb_rapportes)} ({nb_justes}/{nb_rapportes})")
        if nom != "propre.txt":
            total_attendus += len(attendus)
            total_trouves += nb_trouves
            total_rapportes += nb_rapportes
            total_justes += nb_justes
        print()
    print(f"=== Total (hors propre.txt) : rappel {pourcentage(total_trouves, total_attendus)} "
          f"({total_trouves}/{total_attendus}) | précision {pourcentage(total_justes, total_rapportes)} "
          f"({total_justes}/{total_rapportes})")
    print()

    print("--- images/scan_degrade.png")
    document = lire_chemin(EXEMPLES / "images" / "scan_degrade.png")
    afficher_problemes(noeud_verifier({"document": document, "chemin": []}))


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    partie_2()


if __name__ == "__main__":
    main()
