"""Agent « vérifier » : SIGNALE les problèmes d'un document, ne corrige JAMAIS.

Le LLM propose des problèmes ; le code les contrôle : chaque extrait cité doit
exister mot pour mot dans le document, sinon le problème est écarté.
Les tableaux ne sont pas vérifiés (limite connue).
"""

import re
from typing import Literal

from pydantic import BaseModel

from config import masquer, sortie_structuree
from contenu_llm import CONSIGNE_DONNEES, preparer_document
from controle_sortie import note_ecarte

# Question posée par défaut pour un manque : le code ne devine jamais le mot absent.
QUESTION_MANQUE = "Que faut-il ajouter ici ?"

# Un extrait plus court ne permet pas de situer le problème sans ambiguïté.
LONGUEUR_MIN_EXTRAIT = 3


class Probleme(BaseModel):
    """Un problème proposé par le LLM. AUCUN champ de correction, volontairement."""

    categorie: Literal["faute", "incoherence", "manque"]
    bloc: str  # identifiant du bloc, ex. "B3"
    extrait: str  # copie exacte d'un passage du bloc
    explication: str
    question: str = ""


class ResultatVerification(BaseModel):
    """Sortie de l'agent, validée par Pydantic."""

    problemes: list[Probleme]


# ---------------------------------------------------------------------------
# Contrôles faits par le code (fonctions pures)
# ---------------------------------------------------------------------------


def texte_du_bloc(bloc):
    """Texte vérifiable d'un bloc ; None pour un tableau (non vérifié)."""
    if bloc.type == "texte":
        return bloc.contenu
    if bloc.type == "image":
        return bloc.texte_lu
    return None


def normaliser_espaces(texte):
    """Réduit espaces et retours à la ligne à un seul espace.

    C'est la SEULE tolérance : accents, apostrophes et casse doivent être exacts.
    """
    return " ".join(texte.split())


def identifiant_bloc(valeur):
    """Ramène "[B3]", "b3" ou "B3" à "B3" (forme attendue)."""
    chiffres = re.search(r"\d+", valeur or "")
    return f"B{chiffres.group()}" if chiffres else ""


def blocs_contenant(extrait, document):
    """Identifiants des blocs texte et image dont le texte contient l'extrait normalisé."""
    trouves = []
    for numero, bloc in enumerate(document.blocs, start=1):
        texte = texte_du_bloc(bloc)
        if texte is not None and extrait in normaliser_espaces(texte):
            trouves.append(f"B{numero}")
    return trouves


def trouver_bloc(extrait, document, bloc_cite):
    """Bloc qui contient vraiment l'extrait, ou None si on ne peut pas le situer.

    - extrait trop court : None ;
    - présent dans le bloc cité : le bloc cité ;
    - présent dans UN seul autre bloc : cet autre bloc (le code corrige l'identifiant) ;
    - absent ou ambigu : None.
    """
    extrait = normaliser_espaces(extrait)
    if len(extrait) < LONGUEUR_MIN_EXTRAIT:
        return None
    trouves = blocs_contenant(extrait, document)
    if bloc_cite in trouves:
        return bloc_cite
    if len(trouves) == 1:
        return trouves[0]
    return None


def est_lu_par_ocr(bloc):
    """Vrai si le texte du bloc vient de l'OCR (des erreurs de lecture sont possibles)."""
    if bloc.type == "image":
        return bool(bloc.texte_lu)
    return bloc.type == "texte" and bloc.confiance is not None


def position_dans_bloc(document, bloc_id, extrait):
    """Position de l'extrait dans son bloc, pour trier les problèmes dans l'ordre de lecture."""
    numero = int(bloc_id[1:])
    texte = normaliser_espaces(texte_du_bloc(document.blocs[numero - 1]))
    return numero, texte.find(normaliser_espaces(extrait))


def filtrer_problemes(bruts, document):
    """Contrôle les problèmes proposés par le LLM. Renvoie (problemes, notes)."""
    retenus = []
    deja_vus = set()
    # Une note par problème écarté : l'utilisateur voit QUOI a été écarté et pourquoi.
    notes = []
    for probleme in bruts:
        bloc_id = trouver_bloc(probleme.extrait, document, identifiant_bloc(probleme.bloc))
        if bloc_id is None:
            notes.append(note_ecarte(probleme.extrait, "extrait introuvable dans le document"))
            continue
        # Doublon : même catégorie et même extrait -> on ne garde que le premier.
        cle = (probleme.categorie, normaliser_espaces(probleme.extrait))
        if cle in deja_vus:
            notes.append(note_ecarte(probleme.extrait, "doublon"))
            continue
        deja_vus.add(cle)
        question = probleme.question.strip()
        if probleme.categorie == "manque" and not question:
            question = QUESTION_MANQUE
        retenus.append({
            "categorie": probleme.categorie,
            "bloc": bloc_id,
            "extrait": probleme.extrait.strip(),
            "explication": probleme.explication.strip(),
            "question": question,
            "ocr": est_lu_par_ocr(document.blocs[int(bloc_id[1:]) - 1]),
        })
    # Ordre de lecture : bloc, puis position de l'extrait dans le bloc.
    retenus.sort(key=lambda p: position_dans_bloc(document, p["bloc"], p["extrait"]))
    problemes = [{"id": f"P{i}", **p} for i, p in enumerate(retenus, start=1)]
    return problemes, notes


# ---------------------------------------------------------------------------
# Appel au LLM
# ---------------------------------------------------------------------------


def construire_prompt_verifier(texte_document):
    """Prompt de l'agent vérifier, en français."""
    return f"""Tu es l'agent « vérifier » de readrun. Ton rôle : SIGNALER les problèmes du document, sans JAMAIS les corriger.
Pour une faute, tu peux nommer brièvement la règle ou la forme attendue. Pour un manque, ne propose JAMAIS le mot ou la phrase manquante : pose une question.

{CONSIGNE_DONNEES}

Trois catégories de problèmes :
- faute : orthographe, grammaire, accord, ponctuation. Exemples : « ils sont arrivé », « une reunion ».
- incoherence : deux passages qui se contredisent (dates, chiffres, noms). L'extrait est le passage qui contredit un passage précédent ; l'explication cite l'autre passage et son bloc.
- manque : phrase coupée ou inachevée ; information annoncée mais absente (par exemple « trois raisons : » suivi de rien) ; nombre sans unité alors qu'elle est nécessaire.

Règles :
- « bloc » : l'identifiant [Bn] du bloc qui contient l'extrait (par exemple B3).
- « extrait » : copie EXACTE, mot pour mot, d'un court passage de ce bloc. Ne corrige pas, ne reformule pas, ne change ni les accents, ni les apostrophes, ni les espaces.
- extrait : 10 mots au maximum, le plus court possible (le mot fautif et un ou deux mots autour).
- Pour un manque, ne propose JAMAIS le mot ou la phrase manquante : pose une question à l'utilisateur dans « question ».
- Ne signale rien dans les blocs tableau.
- Ne signale pas les choix de style ou de ton.
- Les blocs marqués OCR peuvent contenir des erreurs de lecture : signale-les normalement.
- Si tu ne trouves rien, renvoie une liste vide : mieux vaut oublier un problème que d'en inventer un.

{texte_document}"""


def noeud_verifier(etat):
    """Nœud du graphe : signale les problèmes. Ne modifie JAMAIS etat["document"]."""
    document = etat["document"]
    texte, nb_blocs_omis = preparer_document(document)
    chemin = list(etat.get("chemin", []))
    try:
        resultat = sortie_structuree(ResultatVerification).invoke(construire_prompt_verifier(texte))
    except SystemExit:
        raise
    except Exception as erreur:
        # Échec : None (différent de [] qui veut dire « rien trouvé »).
        print(f"Vérifier : échec ({masquer(f'{type(erreur).__name__}: {erreur}')[:300]})")
        return {"problemes": None, "notes_verification": [], "chemin": chemin + ["verifier:echec"]}
    problemes, notes = filtrer_problemes(resultat.problemes, document)
    if nb_blocs_omis:
        notes.append(f"{nb_blocs_omis} bloc(s) non transmis (document trop long) : non vérifiés")
    return {"problemes": problemes, "notes_verification": notes, "chemin": chemin + ["verifier"]}
