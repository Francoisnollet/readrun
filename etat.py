"""État partagé du graphe readrun : ce que chaque nœud lit et écrit."""

from typing import Optional, TypedDict

from modele import Document


class EtatReadrun(TypedDict, total=False):
    """État du graphe. total=False : chaque nœud ne renseigne que ses propres clés.

    L'entrée du graphe est la demande plus UNE source : un document déjà lu,
    chemin_fichier, nom_fichier avec octets, ou texte_colle.
    """

    # Ce que l'utilisateur a demandé, en langage naturel.
    demande: str
    # Sources possibles (une seule à la fois).
    chemin_fichier: str
    nom_fichier: str
    octets: bytes
    texte_colle: str
    # Message d'erreur de lecture (None si tout va bien) : le graphe s'arrête.
    erreur: Optional[str]
    # Tâches déjà exécutées (réussies ou en échec) : sert à choisir la suivante.
    taches_faites: list[str]
    # Le document lu ; l'original n'est jamais écrasé.
    document: Document
    # Tâches du graphe 1 (proposer), dans l'ordre d'exécution.
    taches: list[str]
    # Tâches du graphe 2 (finaliser), exécutées après la validation de l'utilisateur.
    taches_apres: list[str]
    # Pourquoi le routeur a choisi ces tâches (affiché à l'utilisateur).
    raison: str
    # Les nœuds traversés, pour suivre ce qui s'est passé.
    chemin: list[str]

    # Résultat de l'agent analyser (None si l'analyse a échoué).
    analyse: Optional[dict]
    # Problèmes signalés par l'agent vérifier (None si la vérification a échoué).
    problemes: Optional[list[dict]]
    # Remarques du code sur la vérification (problèmes écartés, blocs non transmis).
    notes_verification: list[str]
    document_corrige: Optional[Document]
    # Remarques du code sur la correction (modifications refusées, blocs écartés).
    notes_correction: list[str]
    modifications: Optional[list[dict]]
    # Identifiants des modifications validées par l'utilisateur (ex. ["M1", "M3"]).
    # Sans identifiant validé, rien n'est appliqué.
    # Absent ou None = pas encore validé ; liste vide = l'utilisateur a validé « rien ».
    ids_valides: Optional[list[str]]
    # Le document sur lequel structurer et synthétiser travaillent
    # (l'original, ou le document validé après corrections).
    document_travail: Optional[Document]
    structure: dict
    synthese: dict
