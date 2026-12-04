"""Agent « structurer » : découpe le document en parties thématiques.

Le LLM propose des titres et le premier bloc de chaque partie ; le CODE construit
les sections : chaque bloc appartient à une seule section, aucun n'est perdu.
Travaille sur le document de travail (l'original, ou le document validé).
"""

from collections import Counter

from pydantic import BaseModel

from agent_verifier import identifiant_bloc
from config import masquer, sortie_structuree
from contenu_llm import CONSIGNE_DONNEES, preparer_document, textes_par_bloc
from controle_sortie import nombres_inventes
from travail import document_de_travail

LONGUEUR_MAX_TITRE = 80


class Section(BaseModel):
    titre: str
    premier_bloc: str  # ex. "B4"


class Plan(BaseModel):
    sections: list[Section]


def titre_controle(titre, position, texte_source):
    """Garde le titre s'il est valable, sinon « Partie n ». Renvoie (titre, remplacé ?)."""
    titre = titre.strip()
    if not titre or len(titre) > LONGUEUR_MAX_TITRE or nombres_inventes(titre, texte_source):
        return f"Partie {position}", True
    return titre, False


def construire_structure(bruts, ids_blocs, textes):
    """Construit les sections à partir du plan proposé (fonction pure).

    ids_blocs : identifiants des blocs dans l'ordre (["B1", ..., "Bn"]).
    textes : texte source de chaque bloc (textes_par_bloc).
    """
    ecarts = Counter()
    debuts = []  # (premier_bloc, titre)
    vus = set()
    for section in bruts:
        bloc = identifiant_bloc(section.premier_bloc)
        if bloc not in ids_blocs:
            ecarts["section(s) ignorée(s) : bloc inconnu"] += 1
            continue
        if bloc in vus:
            ecarts["section(s) ignorée(s) : premier bloc en double"] += 1
            continue
        vus.add(bloc)
        debuts.append((bloc, section.titre))
    debuts.sort(key=lambda d: ids_blocs.index(d[0]))

    notes_ajout = []
    if ids_blocs and not debuts:
        debuts = [(ids_blocs[0], "Document")]
        notes_ajout.append("aucune section valide : une section unique « Document » a été créée")
    elif ids_blocs and debuts[0][0] != ids_blocs[0]:
        # Les blocs avant la première section ne doivent pas être perdus.
        debuts.insert(0, (ids_blocs[0], "Début du document"))
        notes_ajout.append("section « Début du document » ajoutée : la première partie doit commencer à B1")

    sections = []
    for position, (bloc, titre) in enumerate(debuts, start=1):
        debut = ids_blocs.index(bloc)
        # La section s'arrête juste avant le premier bloc de la suivante.
        fin = ids_blocs.index(debuts[position][0]) if position < len(debuts) else len(ids_blocs)
        # Un nombre du titre doit venir des blocs de SA partie, pas d'ailleurs dans le document.
        texte_partie = "\n".join(textes.get(b, "") for b in ids_blocs[debut:fin])
        titre, remplace = titre_controle(titre, position, texte_partie)
        if remplace:
            ecarts["titre(s) remplacé(s) par « Partie n » (vide, trop long ou nombre absent de la partie)"] += 1
        sections.append({"titre": titre, "blocs": ids_blocs[debut:fin]})

    notes = [f"{nombre} {motif}" for motif, nombre in ecarts.items()] + notes_ajout
    return {"sections": sections, "notes": notes}


def construire_prompt_structurer(texte_document):
    """Prompt de l'agent structurer, en français."""
    return f"""Tu es l'agent « structurer » de readrun. Ton rôle : découper le document en parties thématiques.

{CONSIGNE_DONNEES}

Règles :
- Réponds par la liste des parties, dans l'ordre du document.
- Chaque partie a un titre court et descriptif (8 mots au maximum) et « premier_bloc » : l'identifiant du premier bloc de la partie (par exemple B4).
- La première partie commence au bloc B1.
- Regroupe les blocs voisins qui traitent du même sujet. Une partie compte en général plusieurs blocs : ne fais pas une partie par bloc. Repère : environ 3 à 5 blocs par partie pour un document long.
- Ne réécris rien, ne résume pas.
- N'écris aucun nombre qui ne soit pas dans le document.
- Un document très court peut avoir une seule partie.

{texte_document}"""


def noeud_structurer(etat):
    """Nœud du graphe : propose une structure. Ne modifie jamais le document."""
    document = document_de_travail(etat)
    texte, nb_blocs_omis = preparer_document(document)
    chemin = list(etat.get("chemin", []))
    try:
        plan = sortie_structuree(Plan).invoke(construire_prompt_structurer(texte))
    except SystemExit:
        raise
    except Exception as erreur:
        print(f"Structurer : échec ({masquer(f'{type(erreur).__name__}: {erreur}')[:300]})")
        return {"structure": None, "chemin": chemin + ["structurer:echec"]}
    ids_blocs = [f"B{i}" for i in range(1, len(document.blocs) + 1)]
    structure = construire_structure(plan.sections, ids_blocs, textes_par_bloc(document))
    if nb_blocs_omis:
        structure["notes"].append(
            f"{nb_blocs_omis} bloc(s) non transmis (document trop long) : rattachés à la dernière section"
        )
    return {"structure": structure, "chemin": chemin + ["structurer"]}
