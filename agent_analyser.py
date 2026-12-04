"""Agent « analyser » : décrit le document (nature, sujet, idées principales).

Lecture seule : il ne modifie jamais le document.
"""

from pydantic import BaseModel

from config import masquer, sortie_structuree
from contenu_llm import CONSIGNE_DONNEES, preparer_document, remarques_lecture

# Le prompt demande 3 à 5 idées ; le code garde au plus ce nombre.
MAX_IDEES = 5


class Analyse(BaseModel):
    """Sortie de l'agent, validée par Pydantic."""

    nature: str  # type de document en quelques mots
    sujet: str  # une phrase
    idees_principales: list[str]  # 3 à 5 idées, une phrase courte chacune


def construire_prompt_analyser(texte_document):
    """Prompt de l'agent analyser, en français."""
    return f"""Tu es l'agent « analyser » de readrun. Ton rôle : décrire le document, en lecture seule.
Tu ne corriges rien, tu ne modifies rien.

{CONSIGNE_DONNEES}

Règles :
- Ne mentionne que ce qui est dans le document.
- N'invente rien et ne complète rien.
- N'ajoute aucune unité qui n'est pas écrite dans le document : un nombre sans unité reste sans unité.
- Pour un tableau, ne mets pas en relation des valeurs de colonnes différentes : le profil ne donne pas les lignes.
- Tu ne vois pas les images : tu ne connais d'une image que son nom et le texte lu. Ne décris JAMAIS son contenu visuel.
- Si le document est vide, illisible ou sans texte, dis-le dans « sujet ».
- Tableaux : tu ne vois que leur profil (colonnes, types, statistiques), pas les lignes.

Réponds avec :
- nature : le type de document, en quelques mots ;
- sujet : une phrase ;
- idees_principales : 3 à 5 idées, une phrase courte chacune (moins si le document est trop court).

{texte_document}"""


def appeler_analyser(prompt):
    """Appelle le LLM avec une sortie validée par Analyse."""
    return sortie_structuree(Analyse).invoke(prompt)


def noeud_analyser(etat):
    """Nœud du graphe : analyse le document. Ne modifie JAMAIS etat["document"]."""
    document = etat["document"]
    texte, nb_blocs_omis = preparer_document(document)
    chemin = list(etat.get("chemin", []))
    try:
        analyse = appeler_analyser(construire_prompt_analyser(texte))
    except SystemExit:
        raise
    except Exception as erreur:
        # Réponse invalide ou erreur réseau : on le signale, sans inventer d'analyse.
        print(f"Analyser : échec ({masquer(f'{type(erreur).__name__}: {erreur}')[:300]})")
        return {"analyse": None, "chemin": chemin + ["analyser:echec"]}
    resultat = analyse.model_dump()
    resultat["idees_principales"] = resultat["idees_principales"][:MAX_IDEES]
    resultat["remarques"] = remarques_lecture(document, nb_blocs_omis)
    return {"analyse": resultat, "chemin": chemin + ["analyser"]}
