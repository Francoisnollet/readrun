"""Les deux graphes LangGraph de readrun.

Graphe 1 (proposer) : lire -> routeur -> tâches demandées ; il s'arrête à la
validation si « corriger » a proposé des modifications. Il ne modifie rien.
Graphe 2 (finaliser) : appliquer les modifications validées, puis structurer
et synthétiser sur le document validé, s'ils sont demandés.
L'export n'est pas un nœud : c'est un bouton de l'interface.
"""

from langgraph.graph import END, START, StateGraph

from agent_analyser import noeud_analyser
from agent_corriger import noeud_corriger
from agent_structurer import noeud_structurer
from agent_synthetiser import noeud_synthetiser
from agent_verifier import noeud_verifier
from etat import EtatReadrun
from lecture import a_du_texte_exploitable, lire_chemin, lire_fichier, lire_texte_colle, message_sans_texte
from routeur import noeud_routeur
from travail import noeud_appliquer

TACHES_GRAPHE_1 = ["analyser", "verifier", "corriger", "structurer", "synthetiser"]
TACHES_GRAPHE_2 = ["structurer", "synthetiser"]


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def lire_source(etat):
    """Lit la source fournie dans l'état. Lève ValueError si elle manque ou est illisible."""
    if etat.get("chemin_fichier"):
        return lire_chemin(etat["chemin_fichier"])
    if etat.get("nom_fichier") and etat.get("octets") is not None:
        return lire_fichier(etat["nom_fichier"], etat["octets"])
    if "texte_colle" in etat:
        return lire_texte_colle(etat["texte_colle"])
    raise ValueError("Aucun document fourni : importe un fichier ou colle un texte.")


def noeud_lire(etat):
    """Nœud : lit le document s'il ne l'est pas déjà. Aucun appel au LLM."""
    chemin = list(etat.get("chemin", [])) + ["lire"]
    document = etat.get("document")
    if document is None:
        try:
            document = lire_source(etat)
        except ValueError as erreur:
            return {"erreur": str(erreur), "chemin": chemin}
    # Sans aucun texte (ex. un scan illisible : image sans texte lu), aucune tâche n'a
    # de sens : on s'arrête ici, sans appeler le routeur ni le LLM.
    if not a_du_texte_exploitable(document):
        return {"document": document, "erreur": message_sans_texte(document), "chemin": chemin}
    return {"document": document, "erreur": None, "chemin": chemin}


def apres_lire(etat):
    """Routage après la lecture : un seul mot."""
    return "ERREUR" if etat.get("erreur") else "ROUTEUR"


# ---------------------------------------------------------------------------
# Choix de la tâche suivante (règle centrale)
# ---------------------------------------------------------------------------


def tache_suivante(etat):
    """Renvoie la prochaine tâche à exécuter, "VALIDATION" ou "FIN" (fonction pure).

    Si « corriger » ne propose rien (liste vide) ou échoue (None), il n'y a rien
    à valider : les tâches « après » s'exécutent tout de suite, sur le document d'origine.
    """
    faites = etat.get("taches_faites", [])
    for tache in etat.get("taches", []):
        if tache not in faites:
            return tache
    if "corriger" in etat.get("taches", []) and etat.get("modifications") and etat.get("ids_valides") is None:
        return "VALIDATION"
    for tache in etat.get("taches_apres", []):
        if tache not in faites:
            return tache
    return "FIN"


def validation_en_attente(etat):
    """Vrai si le graphe 1 attend la validation de l'utilisateur."""
    return tache_suivante(etat) == "VALIDATION"


def apres_tache_finaliser(etat):
    """Routage du graphe 2 : seules structurer et synthétiser peuvent encore s'exécuter."""
    suivante = tache_suivante(etat)
    return suivante if suivante in TACHES_GRAPHE_2 else "FIN"


def noeud_validation(etat):
    """Marqueur : le graphe 1 s'arrête ici, en attendant l'utilisateur."""
    return {"chemin": list(etat.get("chemin", [])) + ["validation"]}


def suivre(nom, noeud):
    """Enveloppe un nœud de tâche : après l'appel, la tâche compte comme faite.

    Même en échec : une tâche en échec est faite, le graphe continue.
    """
    def noeud_suivi(etat):
        resultat = dict(noeud(etat))
        resultat["taches_faites"] = list(etat.get("taches_faites", [])) + [nom]
        return resultat
    return noeud_suivi


# ---------------------------------------------------------------------------
# Construction des graphes
# ---------------------------------------------------------------------------


def noeuds_par_defaut():
    """Les vrais nœuds ; un test peut en remplacer certains (paramètre noeuds)."""
    return {
        "lire": noeud_lire,
        "routeur": noeud_routeur,
        "analyser": noeud_analyser,
        "verifier": noeud_verifier,
        "corriger": noeud_corriger,
        "structurer": noeud_structurer,
        "synthetiser": noeud_synthetiser,
        "appliquer": noeud_appliquer,
    }


def choisir_noeuds(noeuds):
    choisis = noeuds_par_defaut()
    choisis.update(noeuds or {})
    return choisis


def aiguilleur(etat):
    """Marqueur muet : toutes les tâches y reviennent, et lui seul choisit la suivante.

    Il ne renvoie rien : il n'apparaît donc pas dans le chemin. Cette topologie
    en étoile donne un dessin lisible (une flèche par tâche au lieu d'une par paire).
    """
    return {}


def construire_graphe_proposer(noeuds=None):
    """Graphe 1 : lire, router, exécuter les tâches, s'arrêter à la validation."""
    choisis = choisir_noeuds(noeuds)
    graphe = StateGraph(EtatReadrun)
    graphe.add_node("lire", choisis["lire"])
    graphe.add_node("routeur", choisis["routeur"])
    graphe.add_node("aiguilleur", aiguilleur)
    for tache in TACHES_GRAPHE_1:
        graphe.add_node(tache, suivre(tache, choisis[tache]))
    graphe.add_node("validation", noeud_validation)

    graphe.add_edge(START, "lire")
    graphe.add_conditional_edges("lire", apres_lire, {"ERREUR": END, "ROUTEUR": "routeur"})
    graphe.add_edge("routeur", "aiguilleur")
    for tache in TACHES_GRAPHE_1:
        graphe.add_edge(tache, "aiguilleur")
    graphe.add_conditional_edges("aiguilleur", tache_suivante, destinations(TACHES_GRAPHE_1, VALIDATION="validation"))
    graphe.add_edge("validation", END)
    return graphe.compile()


def destinations(taches, **autres):
    """Dictionnaire mot -> nœud pour le routage depuis l'aiguilleur."""
    resultat = {tache: tache for tache in taches}
    resultat.update(autres)
    resultat["FIN"] = END
    return resultat


def construire_graphe_finaliser(noeuds=None):
    """Graphe 2 : appliquer les modifications validées, puis structurer et synthétiser."""
    choisis = choisir_noeuds(noeuds)
    graphe = StateGraph(EtatReadrun)
    graphe.add_node("appliquer", choisis["appliquer"])
    graphe.add_node("aiguilleur", aiguilleur)
    for tache in TACHES_GRAPHE_2:
        graphe.add_node(tache, suivre(tache, choisis[tache]))

    graphe.add_edge(START, "appliquer")
    graphe.add_edge("appliquer", "aiguilleur")
    for tache in TACHES_GRAPHE_2:
        graphe.add_edge(tache, "aiguilleur")
    graphe.add_conditional_edges("aiguilleur", apres_tache_finaliser, destinations(TACHES_GRAPHE_2))
    return graphe.compile()
