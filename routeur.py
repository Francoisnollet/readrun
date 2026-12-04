"""Routeur : décide quelles tâches exécuter à partir de la demande de l'utilisateur.

Le LLM propose une liste de tâches ; le code la filtre, la remet dans l'ordre
et décide de ce qui s'exécute. Le routeur ne voit JAMAIS le contenu du fichier,
seulement sa nature : un document ne peut donc pas influencer le routage.
"""

import json
import re
from collections import Counter

from config import creer_llm, masquer

# Cet ordre est l'ORDRE D'EXÉCUTION des tâches. Identifiants sans accents.
TACHES = ["analyser", "verifier", "corriger", "structurer", "synthetiser"]

# Tâches qui doivent travailler sur le document validé quand on corrige.
TACHES_SUR_DOCUMENT_VALIDE = ["structurer", "synthetiser"]

# Tâche par défaut quand le routeur n'a pas pu décider : lecture seule, sans risque.
TACHES_REPLI = ["analyser"]


def decrire_document(document):
    """Décrit la nature du document, sans son contenu ni son nom.

    Le contenu et le nom d'un fichier sont des données : ils ne doivent jamais
    pouvoir influencer le routage (un nom de fichier peut contenir une consigne piégée).
    """
    compte = Counter(bloc.type for bloc in document.blocs)
    blocs = ", ".join(f"{nombre} bloc(s) {type_}" for type_, nombre in sorted(compte.items()))
    return (
        f"Type de fichier : {document.type_fichier}\n"
        f"Blocs : {blocs or 'aucun'}\n"
        f"Avertissements de lecture : {len(document.avertissements)}"
    )


def extraire_json(texte):
    """Isole le JSON d'une réponse, même entouré d'un bloc de code Markdown ou de texte."""
    texte = re.sub(r"```(?:json)?", "", texte)
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut == -1 or fin <= debut:
        return None
    return texte[debut : fin + 1]


def lire_reponse_routeur(texte):
    """Lit {"taches": [...], "raison": "..."}. Renvoie (taches ou None, raison)."""
    morceau = extraire_json(texte or "")
    if morceau is None:
        return None, ""
    try:
        donnees = json.loads(morceau)
    except json.JSONDecodeError:
        return None, ""
    if not isinstance(donnees, dict) or not isinstance(donnees.get("taches"), list):
        return None, ""
    taches = [t for t in donnees["taches"] if isinstance(t, str)]
    raison = donnees.get("raison")
    return taches, raison if isinstance(raison, str) else ""


def planifier_taches(brutes):
    """Fonction pure : transforme la liste proposée par le LLM en plan d'exécution.

    Renvoie (taches, taches_apres, repli).
    """
    if brutes is None:
        return list(TACHES_REPLI), [], True
    # Garder les tâches connues, sans doublon, dans l'ordre de TACHES.
    retenues = [t for t in TACHES if t in brutes]
    if not retenues:
        return list(TACHES_REPLI), [], True
    if "corriger" in retenues:
        # Structurer et synthétiser attendent que l'utilisateur ait validé les corrections.
        taches = [t for t in retenues if t not in TACHES_SUR_DOCUMENT_VALIDE]
        taches_apres = [t for t in retenues if t in TACHES_SUR_DOCUMENT_VALIDE]
        return taches, taches_apres, False
    return retenues, [], False


def construire_prompt_routeur(demande, description):
    """Prompt du routeur, en français. Il ne contient que la nature du document."""
    return f"""Tu es le routeur de readrun, un assistant qui améliore des documents.
Ton seul rôle : choisir quelles tâches exécuter pour répondre à la demande de l'utilisateur.

Tâches disponibles (identifiants exacts) :
- analyser : décrire le document (type, idées principales) sans le modifier.
- verifier : signaler les fautes, les incohérences et les manques, sans rien corriger.
- corriger : proposer des corrections ; rien n'est appliqué sans la validation de l'utilisateur.
- structurer : organiser le contenu en parties.
- synthetiser : résumer le document.

Règles :
- Ne choisis que les tâches demandées ou clairement impliquées par la demande.
- "corriger" ne sous-entend NI "analyser" NI "verifier".
- Une demande de « rapport complet » correspond aux cinq tâches.
- Si aucune tâche ne correspond à la demande, renvoie une liste vide.
- Réponds UNIQUEMENT par ce JSON, avec les identifiants exacts :
{{"taches": [...], "raison": "une phrase"}}

Document (nature seulement, pas son contenu) :
{description}

Demande de l'utilisateur :
\"\"\"{demande}\"\"\""""


def appeler_routeur(prompt):
    """Appelle le LLM ; renvoie le texte de sa réponse, ou "" en cas d'erreur d'appel."""
    try:
        return str(creer_llm().invoke(prompt).content)
    except SystemExit:
        # Clé absente : on laisse l'arrêt clair de creer_llm remonter.
        raise
    except Exception as erreur:
        # Erreur réseau ou API : traitée comme une réponse illisible (repli en lecture seule).
        print(f"Routeur : appel au LLM impossible ({masquer(erreur)})")
        return ""


def noeud_routeur(etat):
    """Nœud du graphe : choisit les tâches à partir de la demande et de la nature du document."""
    prompt = construire_prompt_routeur(etat["demande"], decrire_document(etat["document"]))
    brutes, raison = lire_reponse_routeur(appeler_routeur(prompt))
    taches, taches_apres, repli = planifier_taches(brutes)
    chemin = list(etat.get("chemin", [])) + ["routeur"]
    if repli:
        chemin.append("repli")
        # Messages écrits par le code, pas par le LLM : deux causes différentes.
        if brutes is None:
            raison = (
                "Le routeur n'a pas pu décider quelles tâches exécuter : "
                "le mode lecture seule (analyser) a été choisi."
            )
        else:
            raison = "Aucune tâche de readrun ne correspond à cette demande : lecture seule (analyser) par défaut."
    return {"taches": taches, "taches_apres": taches_apres, "raison": raison, "chemin": chemin}
