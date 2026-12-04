"""Agent « synthétiser » : résume fidèlement le document, sans rien inventer.

Le LLM propose un résumé et des points clés appuyés sur des extraits ; le CODE
écarte tout point dont l'extrait n'existe pas et tout nombre absent du document.
Travaille sur le document de travail (l'original, ou le document validé).
"""

import re

from pydantic import BaseModel

from agent_verifier import LONGUEUR_MIN_EXTRAIT, identifiant_bloc, normaliser_espaces
from config import masquer, sortie_structuree
from contenu_llm import CONSIGNE_DONNEES, preparer_document, textes_par_bloc
from controle_sortie import nombres_inventes, note_ecarte
from travail import document_de_travail

# Nombre maximal de mots gardés dans l'extrait d'un point clé.
MAX_MOTS_EXTRAIT = 10


class PointCle(BaseModel):
    texte: str  # le point, une phrase
    bloc: str  # ex. "B3"
    extrait: str  # copie exacte (10 mots au maximum) d'un passage du bloc qui appuie le point


class Synthese(BaseModel):
    resume: str  # 3 à 5 phrases
    points_cles: list[PointCle]  # 3 à 7 points


def trouver_bloc_synthese(extrait, textes, bloc_cite):
    """Comme trouver_bloc (agent_verifier), mais cherche aussi dans le profil des tableaux.

    textes : textes_par_bloc(document). Renvoie le bloc cité s'il contient l'extrait,
    sinon l'unique autre bloc qui le contient, sinon None.
    """
    extrait = normaliser_espaces(extrait)
    if len(extrait) < LONGUEUR_MIN_EXTRAIT:
        return None
    trouves = [bloc for bloc, texte in textes.items() if extrait in normaliser_espaces(texte)]
    if bloc_cite in trouves:
        return bloc_cite
    if len(trouves) == 1:
        return trouves[0]
    return None


def limiter_extrait(extrait, n=MAX_MOTS_EXTRAIT):
    """Garde les n premiers mots : un début d'extrait exact reste exact (espaces d'origine conservés)."""
    extrait = extrait.strip()
    mots = list(re.finditer(r"\S+", extrait))
    if len(mots) <= n:
        return extrait
    return extrait[: mots[n - 1].end()]


def controler_synthese(synthese, textes):
    """Contrôle la synthèse (fonction pure). Renvoie (resume_ok, nombres_resume_inventes, points_valides, notes).

    textes : textes_par_bloc(document). Le résumé est contrôlé sur tout le document ;
    un point clé, seulement sur le bloc qu'il cite.
    """
    nombres_resume = nombres_inventes(synthese.resume, "\n".join(textes.values()))
    points = []
    deja_vus = set()
    # Une note par point écarté, avec sa raison.
    notes = []
    for point in synthese.points_cles:
        bloc = trouver_bloc_synthese(point.extrait, textes, identifiant_bloc(point.bloc))
        if bloc is None:
            notes.append(note_ecarte(point.texte, "extrait introuvable dans le document"))
            continue
        # Les nombres d'un point doivent venir du bloc qu'il cite : sinon « 230 familles » passerait.
        inventes = nombres_inventes(point.texte, textes[bloc])
        if inventes:
            notes.append(note_ecarte(point.texte, f"nombre(s) absent(s) du bloc cité {bloc} : {', '.join(inventes)}"))
            continue
        # Doublon : même extrait dans le même bloc -> on garde le premier point.
        cle = (bloc, normaliser_espaces(point.extrait))
        if cle in deja_vus:
            notes.append(note_ecarte(point.texte, "doublon"))
            continue
        deja_vus.add(cle)
        points.append({"texte": point.texte.strip(), "bloc": bloc, "extrait": limiter_extrait(point.extrait)})
    return not nombres_resume, nombres_resume, points, notes


def construire_prompt_synthetiser(texte_document, nombres_a_eviter=None):
    """Prompt de l'agent synthétiser, en français."""
    prompt = f"""Tu es l'agent « synthétiser » de readrun. Ton rôle : résumer fidèlement le document.

{CONSIGNE_DONNEES}

Règles :
- Ne mentionne que ce qui est dans le document.
- Recopie chaque nombre exactement, avec son unité.
- N'effectue AUCUN calcul : ni somme, ni moyenne, ni pourcentage nouveau.
- Ne complète pas une phrase coupée et ne tranche pas une contradiction : si le document se contredit, dis-le sans choisir.
- Tu ne vois d'un tableau que son profil : ne cite aucune valeur de ligne.
- Pour un tableau, l'extrait est copié d'une ligne de son profil.
- Si le document est vide ou sans texte, dis-le dans le résumé et ne renvoie aucun point.

Réponds avec :
- resume : 3 à 5 phrases ;
- points_cles : 3 à 7 points ; pour chacun, « texte » (une phrase), « bloc » (l'identifiant, par exemple B3) et « extrait » (copie EXACTE, 10 mots au maximum, d'un passage de ce bloc qui appuie le point)."""
    if nombres_a_eviter:
        prompt += (
            f"\n\nCes nombres ne sont pas dans le document : {', '.join(nombres_a_eviter)}. "
            "Réécris le résumé sans eux."
        )
    return f"{prompt}\n\n{texte_document}"


def noeud_synthetiser(etat):
    """Nœud du graphe : produit la synthèse. Ne modifie JAMAIS le document."""
    document = document_de_travail(etat)
    texte, nb_blocs_omis = preparer_document(document)
    textes = textes_par_bloc(document)
    chemin = list(etat.get("chemin", []))
    notes_essais = []
    try:
        synthese = sortie_structuree(Synthese).invoke(construire_prompt_synthetiser(texte))
        resume_ok, nombres, points, notes = controler_synthese(synthese, textes)
        nombres_signales = list(nombres)
        essais = 1
        if not resume_ok:
            # UN seul nouvel essai, en nommant les nombres à éviter.
            notes_essais.append(f"1er essai : nombre(s) absent(s) du document dans le résumé ({', '.join(nombres)}) : nouvel essai")
            essais = 2
            synthese = sortie_structuree(Synthese).invoke(construire_prompt_synthetiser(texte, nombres))
            resume_ok, nombres, points, notes = controler_synthese(synthese, textes)
            nombres_signales += [n for n in nombres if n not in nombres_signales]
    except SystemExit:
        raise
    except Exception as erreur:
        print(f"Synthétiser : échec ({masquer(f'{type(erreur).__name__}: {erreur}')[:300]})")
        return {"synthese": None, "chemin": chemin + ["synthetiser:echec"]}
    resume = synthese.resume.strip() if resume_ok else None
    if not resume_ok:
        notes.append("résumé écarté : nombre(s) absent(s) du document")
    if nb_blocs_omis:
        notes.append(f"{nb_blocs_omis} bloc(s) non transmis (document trop long) : absents de la synthèse")
    return {
        "synthese": {
            "resume": resume,
            "points_cles": points,
            "notes": notes_essais + notes,
            # Pour suivre le contrôle : nombre d'appels au LLM et nombres refusés par le code.
            "essais": essais,
            "nombres_signales": nombres_signales,
        },
        "chemin": chemin + ["synthetiser"],
    }
