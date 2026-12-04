"""Démonstration des deux graphes LangGraph.

Partie 1 : sans LLM (règle de routage, flux complets avec des nœuds bidons, dessins).
Partie 2 : avec les vrais agents, la validation de l'utilisateur étant simulée.
"""

import sys
from pathlib import Path

from agent_corriger import CorrectionBloc, filtrer_corrections
from graphes import (
    apres_lire,
    construire_graphe_finaliser,
    construire_graphe_proposer,
    tache_suivante,
    validation_en_attente,
)
from lecture import lire_chemin

RACINE = Path(__file__).parent
EXEMPLES = RACINE / "exemples"


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def routeur_bidon(taches, taches_apres):
    """Routeur fixe : renvoie toujours les mêmes tâches."""
    def noeud(etat):
        return {"taches": taches, "taches_apres": taches_apres, "raison": "bidon",
                "chemin": list(etat.get("chemin", [])) + ["routeur"]}
    return noeud


def agent_bidon(nom, resultat=None, echec=False):
    """Agent fixe : ajoute son nom au chemin (ou nom:echec) et renvoie un résultat fixe."""
    def noeud(etat):
        etape = f"{nom}:echec" if echec else nom
        return {**(resultat or {}), "chemin": list(etat.get("chemin", [])) + [etape]}
    return noeud


def corriger_bidon(etat):
    """Corriger fixe : propose une vraie modification (« arrivé » -> « arrivés »), calculée par le code."""
    document = etat["document"]
    corrige, modifications, notes = filtrer_corrections(
        [CorrectionBloc(bloc="B1", texte_corrige="Ils sont arrivés hier.")], document)
    return {"document_corrige": corrige, "modifications": modifications, "notes_correction": notes,
            "chemin": list(etat.get("chemin", [])) + ["corriger"]}


def noeuds_bidons(taches, taches_apres, corriger=corriger_bidon, **autres):
    noeuds = {
        "routeur": routeur_bidon(taches, taches_apres),
        "analyser": agent_bidon("analyser", {"analyse": {"nature": "bidon"}}),
        "verifier": agent_bidon("verifier", {"problemes": []}),
        "corriger": corriger,
        "structurer": agent_bidon("structurer", {"structure": {"sections": []}}),
        "synthetiser": agent_bidon("synthetiser", {"synthese": {"resume": "bidon"}}),
    }
    noeuds.update(autres)
    return noeuds


def tests_tache_suivante():
    base = {"taches": ["analyser", "verifier"], "taches_apres": []}
    ok("tache_suivante : rien de fait -> analyser", tache_suivante({**base, "taches_faites": []}) == "analyser")
    ok("tache_suivante : analyser fait -> verifier", tache_suivante({**base, "taches_faites": ["analyser"]}) == "verifier")
    ok("tache_suivante : les deux faits -> FIN", tache_suivante({**base, "taches_faites": ["analyser", "verifier"]}) == "FIN")

    corr = {"taches": ["corriger"], "taches_apres": ["synthetiser"], "taches_faites": ["corriger"]}
    ok("tache_suivante : corriger fait, modifications, ids_valides absent -> VALIDATION",
       tache_suivante({**corr, "modifications": [{"id": "M1"}]}) == "VALIDATION")
    ok("tache_suivante : modifications vides -> synthetiser", tache_suivante({**corr, "modifications": []}) == "synthetiser")
    ok("tache_suivante : modifications None -> synthetiser", tache_suivante({**corr, "modifications": None}) == "synthetiser")
    ok("tache_suivante : ids_valides = [M1] -> synthetiser",
       tache_suivante({**corr, "modifications": [{"id": "M1"}], "ids_valides": ["M1"]}) == "synthetiser")
    ok("tache_suivante : ids_valides = [] (validé « rien ») -> synthetiser",
       tache_suivante({**corr, "modifications": [{"id": "M1"}], "ids_valides": []}) == "synthetiser")
    ok("tache_suivante : synthetiser faite -> FIN",
       tache_suivante({**corr, "taches_faites": ["corriger", "synthetiser"], "modifications": [{"id": "M1"}],
                       "ids_valides": ["M1"]}) == "FIN")
    ok("apres_lire : erreur -> ERREUR", apres_lire({"erreur": "illisible"}) == "ERREUR")
    ok("apres_lire : sans erreur -> ROUTEUR", apres_lire({"erreur": None}) == "ROUTEUR")
    ok("validation_en_attente : vrai", validation_en_attente({**corr, "modifications": [{"id": "M1"}]}))
    ok("validation_en_attente : faux après validation",
       not validation_en_attente({**corr, "modifications": [{"id": "M1"}], "ids_valides": ["M1"]}))


def tests_flux():
    texte = "Ils sont arrivé hier."

    # F1 : corriger avec modifications -> arrêt à la validation.
    g1 = construire_graphe_proposer(noeuds_bidons(["corriger"], ["synthetiser"]))
    etat = g1.invoke({"demande": "corrige et résume", "texte_colle": texte})
    print(f"    F1 chemin : {etat['chemin']}")
    ok("F1 : lire, routeur, corriger, validation, puis arrêt",
       etat["chemin"] == ["lire", "routeur", "corriger", "validation"] and validation_en_attente(etat))

    # F2 : graphe 2 sur l'état obtenu, avec la validation.
    g2 = construire_graphe_finaliser(noeuds_bidons(["corriger"], ["synthetiser"]))
    etat2 = g2.invoke({**etat, "ids_valides": ["M1"]})
    print(f"    F2 chemin : {etat2['chemin']}")
    ok("F2 : ... appliquer puis synthetiser",
       etat2["chemin"] == ["lire", "routeur", "corriger", "validation", "appliquer", "synthetiser"])
    ok("F2 : le document de travail contient la correction validée",
       etat2["document_travail"].blocs[0].contenu == "Ils sont arrivés hier."
       and etat2["document"].blocs[0].contenu == texte)

    # F3 : corriger sans modification -> pas de validation, synthetiser dans le graphe 1.
    sans_modif = agent_bidon("corriger", {"modifications": []})
    g1 = construire_graphe_proposer(noeuds_bidons(["corriger"], ["synthetiser"], corriger=sans_modif))
    etat = g1.invoke({"demande": "corrige et résume", "texte_colle": texte})
    print(f"    F3 chemin : {etat['chemin']}")
    ok("F3 : pas de validation, le graphe 1 enchaîne sur synthetiser",
       etat["chemin"] == ["lire", "routeur", "corriger", "synthetiser"] and not validation_en_attente(etat))

    # F4 : rapport complet.
    noeuds = noeuds_bidons(["analyser", "verifier", "corriger"], ["structurer", "synthetiser"])
    etat = construire_graphe_proposer(noeuds).invoke({"demande": "rapport complet", "texte_colle": texte})
    etat2 = construire_graphe_finaliser(noeuds).invoke({**etat, "ids_valides": ["M1"]})
    print(f"    F4 chemins : {etat['chemin']} / {etat2['chemin'][len(etat['chemin']):]}")
    ok("F4 : graphe 1 jusqu'à la validation",
       etat["chemin"] == ["lire", "routeur", "analyser", "verifier", "corriger", "validation"])
    ok("F4 : graphe 2 appliquer, structurer, synthetiser",
       etat2["chemin"][len(etat["chemin"]):] == ["appliquer", "structurer", "synthetiser"])

    # F5 : erreur de lecture -> le routeur n'est jamais appelé.
    appels = []
    def routeur_espion(etat):
        appels.append("routeur")
        return routeur_bidon(["analyser"], [])(etat)
    etat = construire_graphe_proposer(noeuds_bidons([], [], routeur=routeur_espion)).invoke(
        {"demande": "analyse", "texte_colle": ""})
    print(f"    F5 erreur : {etat.get('erreur')}")
    ok("F5 : chemin [lire], erreur renseignée, routeur jamais appelé",
       etat["chemin"] == ["lire"] and etat.get("erreur") and appels == [])

    # F6 : un nœud en échec compte comme fait.
    noeuds = noeuds_bidons(["analyser", "verifier"], [], analyser=agent_bidon("analyser", {"analyse": None}, echec=True))
    etat = construire_graphe_proposer(noeuds).invoke({"demande": "analyse et vérifie", "texte_colle": texte})
    print(f"    F6 chemin : {etat['chemin']}")
    ok("F6 : analyser en échec compte comme faite, le graphe continue",
       etat["chemin"] == ["lire", "routeur", "analyser:echec", "verifier"]
       and etat["taches_faites"] == ["analyser", "verifier"])


def dessiner(titre, graphe):
    """Affiche le dessin ASCII s'il tient en moins de 120 colonnes ; sinon le code Mermaid."""
    print(f"--- {titre}")
    try:
        dessin = graphe.get_graph().draw_ascii()
    except ValueError as erreur:
        # grandalf échoue parfois sur les graphes très connectés (« no intersection found »).
        print(f"(dessin ASCII impossible : {erreur.__class__.__name__} dans grandalf ; code Mermaid ci-dessous)")
        print(graphe.get_graph().draw_mermaid())
        return
    largeur = max(len(ligne) for ligne in dessin.splitlines())
    if largeur < 120:
        print(dessin)
        print(f"(largeur du dessin : {largeur} colonnes)")
    else:
        print(f"(dessin ASCII trop large : {largeur} colonnes ; code Mermaid ci-dessous)")
        print(graphe.get_graph().draw_mermaid())


def dessins():
    proposer = construire_graphe_proposer()
    finaliser = construire_graphe_finaliser()
    ok("les deux graphes se compilent", proposer is not None and finaliser is not None)
    dessiner("Graphe 1 (proposer)", proposer)
    dessiner("Graphe 2 (finaliser)", finaliser)
    (RACINE / "graphe_proposer.mmd").write_text(proposer.get_graph().draw_mermaid(), encoding="utf-8")
    (RACINE / "graphe_finaliser.mmd").write_text(finaliser.get_graph().draw_mermaid(), encoding="utf-8")
    print("Code Mermaid écrit dans graphe_proposer.mmd et graphe_finaliser.mmd")


def partie_1():
    print("=== Partie 1 : sans LLM")
    tests_tache_suivante()
    tests_flux()
    dessins()
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def executer(demande, source):
    """Lance le graphe 1 depuis un état NEUF, puis le graphe 2 si une validation est attendue.

    La validation de l'utilisateur est simulée : tous les identifiants proposés sont validés.
    """
    etat = construire_graphe_proposer().invoke({"demande": demande, **source})
    print(f"  taches : {etat.get('taches')} | taches_apres : {etat.get('taches_apres')}")
    print(f"  chemin graphe 1 : {etat['chemin']}")
    if etat.get("erreur"):
        print(f"  erreur : {etat['erreur']}")
        return etat, None
    en_attente = validation_en_attente(etat)
    print(f"  validation en attente : {'oui' if en_attente else 'non'}")
    if not en_attente:
        return etat, None
    ids = [m["id"] for m in etat["modifications"]]
    print(f"  validation simulée : {ids}")
    final = construire_graphe_finaliser().invoke({**etat, "ids_valides": ids})
    print(f"  chemin graphe 2 : {final['chemin'][len(etat['chemin']):]}")
    return etat, final


def textes(document):
    return "\n\n".join(b.contenu for b in document.blocs if b.type == "texte")


def verifier_original(etat, chemin_fichier):
    """Le document d'origine de l'état est identique à une lecture neuve du fichier."""
    ok("document d'origine identique avant et après",
       etat["document"].model_dump() == lire_chemin(chemin_fichier).model_dump())


def afficher_synthese(etat):
    synthese = etat.get("synthese")
    if synthese is None:
        print("  synthèse : aucune")
        return
    print(f"  synthèse (résumé) : {synthese['resume']}")


def scenario(numero, demande, relatif):
    chemin = EXEMPLES / relatif
    print(f"--- Scénario {numero} : « {demande} » sur {relatif}")
    etat, final = executer(demande, {"chemin_fichier": str(chemin)})
    return etat, final, chemin


def partie_2():
    print("=== Partie 2 : avec le LLM")
    reference = (EXEMPLES / "defauts" / "fautes_corrige.txt").read_text(encoding="utf-8").strip()

    etat, final, chemin = scenario(1, "Corrige les fautes", "defauts/fautes.txt")
    if final:
        print(f"  texte de travail identique à fautes_corrige.txt : "
              f"{'oui' if textes(final['document_travail']) == reference else 'NON'}")
        verifier_original(final, chemin)
    print()

    etat, final, chemin = scenario(2, "Corrige et fais une synthèse", "defauts/fautes.txt")
    if final:
        print(f"  synthèse produite par le graphe 2 : {'oui' if 'synthetiser' in final['chemin'][len(etat['chemin']):] else 'NON'}")
        print(f"  document de travail corrigé : {'oui' if textes(final['document_travail']) == reference else 'NON'}")
        afficher_synthese(final)
        verifier_original(final, chemin)
    print()

    etat, final, chemin = scenario(3, "Génère un rapport complet", "defauts/fautes.txt")
    resultat = final or etat
    presents = {cle: resultat.get(cle) is not None for cle in
                ["analyse", "problemes", "modifications", "structure", "synthese"]}
    print(f"  résultats présents : {presents}")
    if resultat.get("problemes") is not None:
        print(f"  problèmes : {[(p['id'], p['extrait']) for p in resultat['problemes']]}")
    if resultat.get("structure"):
        print(f"  structure : {[(s['titre'], s['blocs']) for s in resultat['structure']['sections']]}")
    afficher_synthese(resultat)
    verifier_original(resultat, chemin)
    print()

    etat, final, chemin = scenario(4, "peux-tu structurer et vérifier stp ?", "longs/rapport.txt")
    print(f"  pas de graphe 2 : {'oui' if final is None else 'NON'}")
    print(f"  problèmes : {len(etat['problemes']) if etat.get('problemes') is not None else 'échec'}")
    if etat.get("structure"):
        print(f"  structure : {[(s['titre'], s['blocs'][0]) for s in etat['structure']['sections']]}")
    verifier_original(etat, chemin)
    print()

    etat, final, chemin = scenario(5, "Corrige les fautes", "defauts/propre.txt")
    print(f"  modifications : {etat.get('modifications')}")
    verifier_original(etat, chemin)
    print()

    etat, final, chemin = scenario(6, "Corrige et fais une synthèse", "defauts/propre.txt")
    print(f"  synthèse produite dans le graphe 1 : {'oui' if 'synthetiser' in etat['chemin'] else 'NON'}")
    afficher_synthese(etat)
    verifier_original(etat, chemin)
    print()

    etat, final, chemin = scenario(7, "Quelle est la capitale de la France ?", "exemple.docx")
    print(f"  raison : {etat.get('raison')}")
    print(f"  analyse (sujet) : {(etat.get('analyse') or {}).get('sujet')}")
    verifier_original(etat, chemin)
    print()

    print("--- Scénario 8a : texte collé vide")
    etat, _ = executer("Analyse ce texte", {"texte_colle": ""})
    ok("erreur sans appel au LLM (chemin [lire])", etat["chemin"] == ["lire"] and etat.get("erreur"))
    print("--- Scénario 8b : fichier .xls")
    etat, _ = executer("Analyse ce fichier", {"nom_fichier": "tableau.xls", "octets": b"contenu"})
    ok("erreur sans appel au LLM (chemin [lire])", etat["chemin"] == ["lire"] and etat.get("erreur"))
    print()

    print("--- Scénario 9 : relance (scénario 1 deux fois, depuis un état neuf)")
    for essai in (1, 2):
        print(f"  exécution {essai}")
        etat, final, chemin = scenario(9, "Corrige les fautes", "defauts/fautes.txt")
        ok("l'état du graphe 1 ne contient pas de validation précédente",
           etat.get("ids_valides") is None and "appliquer" not in etat["chemin"])
        if final:
            print(f"  texte de travail identique à fautes_corrige.txt : "
                  f"{'oui' if textes(final['document_travail']) == reference else 'NON'}")
            verifier_original(final, chemin)


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    partie_1()
    # --sans-llm : seulement la partie 1 (aucun appel au LLM).
    if "--sans-llm" not in sys.argv:
        partie_2()


if __name__ == "__main__":
    main()
