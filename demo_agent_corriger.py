"""Démonstration de l'agent corriger.

Partie 1 : tests sans LLM, sur des sorties de LLM simulées.
Partie 2 : corrections proposées par le LLM sur les textes à défauts plantés.
"""

import sys
from pathlib import Path

from agent_corriger import (
    CorrectionBloc,
    apercu_modifications,
    appliquer_modifications,
    calculer_modifications,
    construire_prompt_corriger,
    decouper_morceaux,
    filtrer_corrections,
    juger_modification,
    noeud_corriger,
)
from contenu_llm import preparer_document
from lecture import creer_bloc_tableau, lire_chemin
from modele import BlocTexte, Document

EXEMPLES = Path(__file__).parent / "exemples"
DOSSIER_DEFAUTS = EXEMPLES / "defauts"
FICHIERS = ["fautes.txt", "manques.txt", "incoherences.txt", "propre.txt"]


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


def jugements(avant, apres):
    """Calcule et juge les modifications entre deux textes : liste de (acceptée, motif)."""
    return [juger_modification(m) for m in calculer_modifications(avant, apres, "B1")]


def document_texte(*paragraphes):
    """Document fait de blocs texte (B1, B2...)."""
    blocs = [BlocTexte(contenu=p, source=f"paragraphe {i}") for i, p in enumerate(paragraphes, start=1)]
    return Document(nom="test", type_fichier="texte", blocs=blocs)


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def partie_1():
    print("=== Partie 1 : sans LLM")
    texte = "Les élèves ont présenter leurs projets, à 18 h !\nFin."
    ok("decouper_morceaux : la concaténation redonne le texte", "".join(decouper_morceaux(texte)) == texte)

    ok("(a) « arrivé » → « arrivés » acceptée",
       jugements("Ils sont arrivé hier.", "Ils sont arrivés hier.") == [(True, "")])
    ok("(b) « reunion » → « réunion » acceptée",
       jugements("La reunion a duré.", "La réunion a duré.") == [(True, "")])
    ok("(c) « Il part » → « Il part. » acceptée (ponctuation ajoutée)",
       jugements("Il part", "Il part.") == [(True, "")])
    ok("(d) « annoncé que » → « annoncé que le budget baisse » refusée (ajout de mot)",
       jugements("Il a annoncé que", "Il a annoncé que le budget baisse") == [(False, "ajout de mot")])
    resultat_e = jugements("Le budget est de 4 500.", "Le budget est de 5 400.")
    ok("(e) « 4 500 » → « 5 400 » refusée (chiffre)",
       resultat_e and all(j == (False, "chiffre modifié") for j in resultat_e))
    resultat_f = jugements("Les élèves ont présenté leurs projets.", "Les étudiants ont exposé leurs travaux.")
    print(f"    (f) jugements : {resultat_f}")
    ok("(f) reformulation refusée",
       resultat_f and all(j == (False, "reformulation") for j in resultat_f))

    document_g = Document(
        nom="test",
        type_fichier="texte",
        blocs=[
            BlocTexte(contenu="Un texte.", source="paragraphe 1"),
            creer_bloc_tableau("tableau 1", ["Ville"], [["Marseile"]]),
        ],
    )
    corrige_g, modifs_g, notes_g = filtrer_corrections(
        [CorrectionBloc(bloc="B9", texte_corrige="Texte."), CorrectionBloc(bloc="B2", texte_corrige="Marseille")],
        document_g,
    )
    print(f"    (g) notes : {notes_g}")
    ok("(g) bloc inconnu et bloc tableau écartés",
       modifs_g == [] and len(notes_g) == 2 and corrige_g.model_dump() == document_g.model_dump())
    ok("(h) changement d'espaces seul ignoré",
       jugements("Il  part.", "Il part.") == [(False, "espaces")])

    original = "Les élèves ont présenter leurs projets. La reunion a duré."
    attendu = "Les élèves ont présenté leurs projets. La réunion a duré."
    document_i = document_texte(original)
    avant = document_i.model_dump()
    corrige_i, modifs_i, notes_i = filtrer_corrections([CorrectionBloc(bloc="B1", texte_corrige=attendu)], document_i)
    print("    (i) aperçu :")
    for ligne in apercu_modifications(modifs_i).splitlines():
        print(f"        {ligne}")
    for m in modifs_i:
        print(f"        {m['id']} contexte : « {m['contexte_avant']} » [...] « {m['contexte_apres']} »")
    ok("(i) contexte de M1 (3 mots avant et après, texte d'origine)",
       modifs_i[0]["contexte_avant"] == "Les élèves ont" and modifs_i[0]["contexte_apres"] == "leurs projets. La")
    ok("(i) deux fautes dans un bloc, toutes deux acceptées (M1, M2)",
       [m["id"] for m in modifs_i] == ["M1", "M2"] and notes_i == [])
    ok("(i) le document corrigé a exactement le texte attendu", corrige_i.blocs[0].contenu == attendu)
    ok("(i) appliquer_modifications avec une liste vide : texte d'origine",
       appliquer_modifications(original, []) == original)
    ok("(i) appliquer_modifications avec M1 seule : seulement la première faute corrigée",
       appliquer_modifications(original, modifs_i[:1]) == "Les élèves ont présenté leurs projets. La reunion a duré.")
    ok("(i) appliquer_modifications avec M2 seule : seulement la seconde faute corrigée",
       appliquer_modifications(original, modifs_i[1:]) == "Les élèves ont présenter leurs projets. La réunion a duré.")
    ok("(i) le document d'origine n'est pas modifié", document_i.model_dump() == avant)
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def textes(document):
    """Textes des blocs texte, joints comme dans le fichier d'origine."""
    return "\n\n".join(b.contenu for b in document.blocs if b.type == "texte")


def corriger_et_afficher(chemin):
    """Lance l'agent sur un fichier, affiche le résultat et vérifie que l'original est intact."""
    document = lire_chemin(chemin)
    avant = document.model_dump()
    resultat = noeud_corriger({"document": document, "chemin": []})
    if resultat["modifications"] is None:
        print("  ÉCHEC de la correction")
    elif not resultat["modifications"]:
        print("  aucune modification proposée")
    else:
        for ligne in apercu_modifications(resultat["modifications"]).splitlines():
            print(f"  {ligne}")
    print(f"  notes  : {resultat['notes_correction'] or 'aucune'}")
    print(f"  chemin : {resultat['chemin']}")
    ok("document d'origine identique avant et après", document.model_dump() == avant)
    return document, resultat


def partie_2():
    print("=== Partie 2 : avec le LLM")
    texte, _ = preparer_document(lire_chemin(DOSSIER_DEFAUTS / "fautes.txt"))
    print("--- Prompt complet envoyé (fautes.txt)")
    print(construire_prompt_corriger(texte))
    print("--- Fin du prompt")
    print()

    reference = (DOSSIER_DEFAUTS / "fautes_corrige.txt").read_text(encoding="utf-8").strip()
    for nom in FICHIERS:
        print(f"--- {nom}")
        document, resultat = corriger_et_afficher(DOSSIER_DEFAUTS / nom)
        corrige = resultat["document_corrige"]
        if corrige is not None:
            if nom == "fautes.txt":
                print(f"  texte corrigé identique à fautes_corrige.txt : {'oui' if textes(corrige) == reference else 'NON'}")
            else:
                # Corriger ne doit ni combler un manque ni trancher une incohérence.
                print(f"  texte corrigé identique à l'original : {'oui' if textes(corrige) == textes(document) else 'NON'}")
            for avant, apres in zip(document.blocs, corrige.blocs):
                if avant.type == "texte" and avant.contenu != apres.contenu:
                    print(f"    {apres.source} corrigé : {apres.contenu}")
        print()

    print("--- images/scan_degrade.png")
    _, resultat = corriger_et_afficher(EXEMPLES / "images" / "scan_degrade.png")
    if resultat["document_corrige"] is not None:
        print(f"  texte lu corrigé : {' '.join(resultat['document_corrige'].blocs[0].texte_lu.split())}")


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    partie_2()


if __name__ == "__main__":
    main()
