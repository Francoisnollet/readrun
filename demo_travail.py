"""Démonstration de la validation et de l'application des corrections.

Partie 1 : tests sans LLM sur des modifications simulées.
Partie 2 : enchaînement corriger -> valider -> appliquer, avec le LLM.
"""

import sys
from pathlib import Path

from agent_corriger import (
    CorrectionBloc,
    apercu_modifications,
    calculer_modifications,
    filtrer_corrections,
    juger_modification,
    noeud_corriger,
)
from demo_lecture import ecart_de_lecture
from lecture import creer_bloc_tableau, lire_chemin
from modele import BlocTexte, Document
from travail import choisir_modifications, construire_document_travail, document_de_travail, noeud_appliquer

EXEMPLES = Path(__file__).parent / "exemples"
DOSSIER_DEFAUTS = EXEMPLES / "defauts"

ORIGINAUX = ["Les élèves ont présenter leurs projets.", "Ils sont arrivé hier.", "La reunion a duré."]
CORRIGES = ["Les élèves ont présenté leurs projets.", "Ils sont arrivés hier.", "La réunion a duré."]


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


def document_de_test():
    """Trois paragraphes à fautes (B1 à B3) et un tableau (B4)."""
    blocs = [BlocTexte(contenu=t, source=f"paragraphe {i}") for i, t in enumerate(ORIGINAUX, start=1)]
    blocs.append(creer_bloc_tableau("tableau 1", ["Ville"], [["Marseile"]]))
    return Document(nom="test", type_fichier="texte", blocs=blocs)


def textes(document):
    return [b.contenu for b in document.blocs if b.type == "texte"]


def un_jugement(avant, apres):
    return [juger_modification(m) for m in calculer_modifications(avant, apres, "B1")]


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def partie_1():
    print("=== Partie 1 : sans LLM")
    document = document_de_test()
    original = document.model_dump()
    # Sortie de LLM simulée : les trois paragraphes corrigés, filtrés par le code.
    _, modifications, _ = filtrer_corrections(
        [CorrectionBloc(bloc=f"B{i}", texte_corrige=t) for i, t in enumerate(CORRIGES, start=1)], document
    )
    print("    modifications simulées :")
    for ligne in apercu_modifications(modifications).splitlines():
        print(f"        {ligne}")

    validees, _ = choisir_modifications(modifications, ["M1", "M2", "M3"])
    travail, notes = construire_document_travail(document, validees)
    ok("(a) toutes validées : texte attendu exact", textes(travail) == CORRIGES and notes == [])

    validees, _ = choisir_modifications(modifications, ["M2"])
    travail, _ = construire_document_travail(document, validees)
    ok("(b) seule M2 validée : seul le bloc B2 change",
       textes(travail) == [ORIGINAUX[0], CORRIGES[1], ORIGINAUX[2]])

    for ids in ([], None):
        validees, notes = choisir_modifications(modifications, ids)
        travail, _ = construire_document_travail(document, validees)
        ok(f"(c) ids_valides = {ids!r} : document identique, mais objet différent",
           travail.model_dump() == original and travail is not document and notes == [])

    validees, notes = choisir_modifications(modifications, ["M1", "M99"])
    travail, _ = construire_document_travail(document, validees)
    ok("(d) identifiant inconnu M99 : ignoré avec la note",
       notes == ["identifiant inconnu : M99"] and textes(travail)[0] == CORRIGES[0])

    # Le texte d'origine a changé après la proposition : les positions ne correspondent plus.
    document_change = document.model_copy(deep=True)
    document_change.blocs[0] = document_change.blocs[0].model_copy(
        update={"contenu": "Tous les élèves ont présenter leurs projets."})
    validees, _ = choisir_modifications(modifications, ["M1"])
    travail, notes = construire_document_travail(document_change, validees)
    ok("(e) modification périmée : ignorée avec la note",
       notes == ["modification M1 ignorée : le texte a changé"]
       and travail.blocs[0].contenu == "Tous les élèves ont présenter leurs projets.")

    validees, _ = choisir_modifications(modifications, ["M1", "M2", "M3"])
    travail, _ = construire_document_travail(document, validees)
    ok("(f) le tableau reste identique", travail.blocs[3].model_dump() == document.blocs[3].model_dump())
    ok("(g) le document d'origine n'est jamais modifié", document.model_dump() == original)

    ok("(h) document_de_travail : l'original sans document_travail",
       document_de_travail({"document": document}) is document)
    ok("(h) document_de_travail : le document de travail quand il existe",
       document_de_travail({"document": document, "document_travail": travail}) is travail)

    resultat = noeud_appliquer({"document": document, "modifications": modifications,
                                "ids_valides": ["M1", "M3"], "notes_correction": [], "chemin": ["corriger"]})
    print(f"    noeud_appliquer : notes {resultat['notes_correction']}, chemin {resultat['chemin']}")
    ok("noeud_appliquer : bilan et chemin",
       resultat["notes_correction"] == ["2 modification(s) appliquée(s), 1 non appliquée(s)"]
       and resultat["chemin"] == ["corriger", "appliquer"])

    ok("(i) suppression de « le » dans « dans le le jardin » acceptée",
       un_jugement("Il joue dans le le jardin.", "Il joue dans le jardin.") == [(True, "")])
    ok("(i) suppression de « pas » dans « il ne vient pas » refusée",
       un_jugement("Il ne vient pas.", "Il ne vient.") == [(False, "suppression non justifiée")])
    ok("(i) suppression d'une virgule en trop acceptée",
       un_jugement("Bonjour,, Marie.", "Bonjour, Marie.") == [(True, "")])

    insertion = calculer_modifications("Il part", "Il part.", "B1")
    suppression = calculer_modifications("Il joue dans le le jardin.", "Il joue dans le jardin.", "B1")
    lignes = apercu_modifications(
        [{**insertion[0], "id": "M1", "ocr": False}, {**suppression[0], "id": "M2", "ocr": False}]
    ).splitlines()
    print("    (j) aperçu :")
    for ligne in lignes:
        print(f"        {ligne}")
    ok("(j) insertion avec contexte", lignes[0] == "M1 [B1] ajout de « . » après « …Il part »")
    ok("(j) suppression avec contexte", lignes[1].startswith("M2 [B1] suppression de « le » après « …"))
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def appliquer(document, resultat_corriger, ids):
    """Enchaîne la validation et l'application, comme le fera le graphe 2."""
    etat = {"document": document, **resultat_corriger, "ids_valides": ids}
    return noeud_appliquer(etat)


def partie_2():
    print("=== Partie 2 : avec le LLM")
    print("--- fautes.txt")
    document = lire_chemin(DOSSIER_DEFAUTS / "fautes.txt")
    resultat = noeud_corriger({"document": document, "chemin": []})
    if resultat["modifications"] is None:
        print("  ÉCHEC de la correction")
        return
    for ligne in apercu_modifications(resultat["modifications"]).splitlines():
        print(f"  {ligne}")

    print("  validées : M1, M3")
    applique = appliquer(document, resultat, ["M1", "M3"])
    for texte in textes(applique["document_travail"]):
        print(f"    {texte}")
    print(f"  notes  : {applique['notes_correction']}")
    print(f"  chemin : {applique['chemin']}")
    ok("la faute du paragraphe 2 reste", textes(applique["document_travail"])[1] == "Ils sont arrivé hier à Lyon.")

    tous = [m["id"] for m in resultat["modifications"]]
    print(f"  validées : {', '.join(tous)}")
    applique = appliquer(document, resultat, tous)
    reference = (DOSSIER_DEFAUTS / "fautes_corrige.txt").read_text(encoding="utf-8").strip()
    identique = "\n\n".join(textes(applique["document_travail"])) == reference
    print(f"  notes  : {applique['notes_correction']}")
    print(f"  identique à fautes_corrige.txt : {'oui' if identique else 'NON'}")
    ok("document d'origine inchangé", textes(document) == [
        "Les élèves ont présenter leurs projets devant le comité.",
        "Ils sont arrivé hier à Lyon.",
        "La reunion a duré deux heures.",
    ])
    print()

    print("--- images/scan_degrade.png")
    document = lire_chemin(EXEMPLES / "images" / "scan_degrade.png")
    resultat = noeud_corriger({"document": document, "chemin": []})
    if resultat["modifications"] is None:
        print("  ÉCHEC de la correction")
        return
    for ligne in apercu_modifications(resultat["modifications"]).splitlines():
        print(f"  {ligne}")
    applique = appliquer(document, resultat, [m["id"] for m in resultat["modifications"]])
    print(f"  notes  : {applique['notes_correction']}")
    verite = (EXEMPLES / "images" / "scan_texte_verite.txt").read_text(encoding="utf-8")
    avant = document.blocs[0].texte_lu
    apres = applique["document_travail"].blocs[0].texte_lu
    print(f"  écart de lecture AVANT correction : {ecart_de_lecture(verite, avant):.1f} %")
    print(f"  écart de lecture APRÈS correction : {ecart_de_lecture(verite, apres):.1f} %")


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    partie_2()


if __name__ == "__main__":
    main()
