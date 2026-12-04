"""Validation et application des corrections : construction du document de travail.

Seules les modifications validées par l'utilisateur sont appliquées, et c'est le
CODE qui construit le document de travail. Sans identifiant validé, rien n'est appliqué.
Le document d'origine n'est jamais modifié. Aucun appel au LLM ici.
"""

from agent_corriger import appliquer_modifications, bloc_avec_texte
from agent_verifier import texte_du_bloc


def choisir_modifications(modifications, ids_valides):
    """Garde les modifications validées, dans l'ordre d'origine. Renvoie (validees, notes)."""
    if modifications is None or ids_valides is None:
        return [], []
    connus = {m["id"] for m in modifications}
    notes = []
    for identifiant in dict.fromkeys(ids_valides):  # dict.fromkeys : sans doublon, ordre gardé
        if identifiant not in connus:
            notes.append(f"identifiant inconnu : {identifiant}")
    choisis = set(ids_valides)
    validees = [m for m in modifications if m["id"] in choisis]
    return validees, notes


def construire_document_travail(document, modifications_validees):
    """Copie du document avec les modifications validées appliquées. Renvoie (document_travail, notes).

    Une note par modification ignorée.
    """
    document_travail = document.model_copy(deep=True)
    notes = []
    par_bloc = {}
    for m in modifications_validees:
        par_bloc.setdefault(m["bloc"], []).append(m)

    for bloc_id, modifications in par_bloc.items():
        index = int(bloc_id[1:]) - 1
        if not 0 <= index < len(document.blocs):
            notes.extend(f"modification {m['id']} ignorée : bloc inconnu" for m in modifications)
            continue
        bloc = document.blocs[index]
        texte = texte_du_bloc(bloc)
        if texte is None:
            # Les tableaux ne sont jamais modifiés.
            notes.extend(f"modification {m['id']} ignorée : tableau" for m in modifications)
            continue
        applicables = []
        for m in modifications:
            # La modification a été calculée sur un texte précis : s'il a changé depuis, on ne l'applique pas.
            if texte[m["debut"] : m["fin"]] == m["avant"]:
                applicables.append(m)
            else:
                notes.append(f"modification {m['id']} ignorée : le texte a changé")
        if applicables:
            document_travail.blocs[index] = bloc_avec_texte(bloc, appliquer_modifications(texte, applicables))
    return document_travail, notes


def document_de_travail(etat):
    """Document sur lequel travaillent structurer et synthétiser : le document validé s'il existe, sinon l'original."""
    if etat.get("document_travail") is not None:
        return etat["document_travail"]
    return etat["document"]


def noeud_appliquer(etat):
    """Nœud du graphe : applique les modifications validées. Aucun appel au LLM."""
    modifications = etat.get("modifications")
    validees, notes_choix = choisir_modifications(modifications, etat.get("ids_valides"))
    document_travail, notes_application = construire_document_travail(etat["document"], validees)
    # Chaque note d'application correspond à une modification validée mais ignorée.
    nb_appliquees = len(validees) - len(notes_application)
    nb_non_appliquees = len(modifications or []) - nb_appliquees
    bilan = f"{nb_appliquees} modification(s) appliquée(s), {nb_non_appliquees} non appliquée(s)"
    return {
        "document_travail": document_travail,
        "notes_correction": list(etat.get("notes_correction", [])) + notes_choix + notes_application + [bilan],
        "chemin": list(etat.get("chemin", [])) + ["appliquer"],
    }
