"""Agent « corriger » : PROPOSE des corrections de fautes, n'applique rien.

Le LLM renvoie un texte corrigé par bloc, mais ce texte n'est JAMAIS utilisé tel quel :
le code calcule les petites modifications (difflib), juge chacune d'elles, et
reconstruit le texte corrigé à partir des seules modifications acceptées.
Corriger ne comble jamais un manque et ne tranche jamais une incohérence.
Les tableaux ne sont pas corrigés (limite connue).
"""

import difflib
import re
import unicodedata
from collections import Counter

from pydantic import BaseModel

from agent_verifier import identifiant_bloc, texte_du_bloc
from config import masquer, sortie_structuree
from contenu_llm import CONSIGNE_DONNEES, preparer_document

# Ressemblance minimale entre l'ancien et le nouveau mot (sans accents ni majuscules) :
# en dessous, c'est une reformulation, pas une correction.
RESSEMBLANCE_MIN = 0.6

# Au-delà de ce nombre de mots d'un côté, un remplacement n'est plus une simple correction.
MAX_MOTS_REMPLACEMENT = 3

TYPES = {"replace": "remplacement", "insert": "insertion", "delete": "suppression"}


class CorrectionBloc(BaseModel):
    """Proposition du LLM pour un bloc : son texte complet corrigé."""

    bloc: str  # ex. "B3"
    texte_corrige: str


class ResultatCorrection(BaseModel):
    """Sortie de l'agent : uniquement les blocs que le LLM modifie."""

    corrections: list[CorrectionBloc]


# ---------------------------------------------------------------------------
# Calcul des modifications (fonctions pures)
# ---------------------------------------------------------------------------


def decouper_morceaux(texte):
    """Découpe en mots, espaces et signes de ponctuation, sans rien perdre."""
    return re.findall(r"\w+|\s+|[^\w\s]", texte)


# Nombre de mots de contexte gardés de chaque côté d'une modification.
MOTS_CONTEXTE = 3


def est_mot(morceau):
    return re.fullmatch(r"\w+", morceau) is not None


def contexte_avant(morceaux, i):
    """Jusqu'à 3 mots du texte d'origine juste avant le morceau i."""
    debut, nb_mots = i, 0
    while debut > 0 and nb_mots < MOTS_CONTEXTE:
        debut -= 1
        nb_mots += est_mot(morceaux[debut])
    return "".join(morceaux[debut:i]).strip()


def contexte_apres(morceaux, i):
    """Jusqu'à 3 mots du texte d'origine à partir du morceau i."""
    fin, nb_mots = i, 0
    while fin < len(morceaux) and nb_mots < MOTS_CONTEXTE:
        nb_mots += est_mot(morceaux[fin])
        fin += 1
    return "".join(morceaux[i:fin]).strip()


def calculer_modifications(avant, apres, bloc):
    """Liste des modifications (une par opération non égale) entre deux textes d'un bloc.

    Chaque modification garde un peu de contexte (3 mots avant et après, tirés du
    texte d'origine) : pour l'afficher clairement et pour repérer un mot doublé.
    """
    morceaux_avant = decouper_morceaux(avant)
    morceaux_apres = decouper_morceaux(apres)
    # Position en caractères du début de chaque morceau d'origine (et de la fin du texte).
    positions = [0]
    for morceau in morceaux_avant:
        positions.append(positions[-1] + len(morceau))
    comparaison = difflib.SequenceMatcher(None, morceaux_avant, morceaux_apres, autojunk=False)
    modifications = []
    for operation, i1, i2, j1, j2 in comparaison.get_opcodes():
        if operation == "equal":
            continue
        modifications.append({
            "type": TYPES[operation],
            "bloc": bloc,
            "avant": "".join(morceaux_avant[i1:i2]),
            "apres": "".join(morceaux_apres[j1:j2]),
            "debut": positions[i1],
            "fin": positions[i2],
            "contexte_avant": contexte_avant(morceaux_avant, i1),
            "contexte_apres": contexte_apres(morceaux_avant, i2),
        })
    return modifications


def nombre_de_mots(texte):
    return len(re.findall(r"\w+", texte))


def sans_accents(texte):
    """Minuscules sans accents : « Réunion » et « reunion » se ressemblent à 100 %."""
    decompose = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in decompose if unicodedata.category(c) != "Mn")


def est_doublon(m):
    """Vrai si la modification retire UN seul mot identique à son voisin immédiat (sans tenir compte de la casse)."""
    mots = re.findall(r"\w+", m["avant"])
    if len(mots) != 1:
        return False
    mot = mots[0].lower()
    voisins_avant = re.findall(r"\w+", m.get("contexte_avant", ""))
    voisins_apres = re.findall(r"\w+", m.get("contexte_apres", ""))
    return (bool(voisins_avant) and voisins_avant[-1].lower() == mot) or (
        bool(voisins_apres) and voisins_apres[0].lower() == mot
    )


def juger_modification(m):
    """Décide si une modification est une simple correction. Renvoie (acceptée, motif)."""
    avant, apres = m["avant"], m["apres"]
    # 1. Le LLM ne doit pas remettre en forme : un changement d'espaces est ignoré.
    if not avant.strip() and not apres.strip():
        return False, "espaces"
    # 2. Un chiffre n'est jamais une faute que l'on peut corriger à coup sûr.
    if any(c.isdigit() for c in avant + apres):
        return False, "chiffre modifié"
    # 3. Une insertion ne peut ajouter que de la ponctuation : jamais un mot (règle « aucune invention »).
    if m["type"] == "insertion":
        return (True, "") if nombre_de_mots(apres) == 0 else (False, "ajout de mot")
    # 4. Une suppression ne retire que de la ponctuation ou des espaces, ou un mot doublé
    #    (« le le ») : un autre mot supprimé peut changer le sens (« ne ... pas »).
    if m["type"] == "suppression":
        if nombre_de_mots(avant) == 0 or est_doublon(m):
            return True, ""
        return False, "suppression non justifiée"
    # 5. Remplacement : ponctuation seule, ou mot proche de l'original.
    if nombre_de_mots(avant) == 0 and nombre_de_mots(apres) == 0:
        return True, ""
    if max(nombre_de_mots(avant), nombre_de_mots(apres)) > MAX_MOTS_REMPLACEMENT:
        return False, "remplacement trop long"
    ressemblance = difflib.SequenceMatcher(None, sans_accents(avant), sans_accents(apres)).ratio()
    return (True, "") if ressemblance >= RESSEMBLANCE_MIN else (False, "reformulation")


def appliquer_modifications(texte, modifications):
    """Applique les modifications données au texte d'origine (n'importe quel sous-ensemble)."""
    # De la dernière à la première : les positions des précédentes restent valables.
    for m in sorted(modifications, key=lambda m: (m["debut"], m["fin"]), reverse=True):
        texte = texte[: m["debut"]] + m["apres"] + texte[m["fin"] :]
    return texte


def est_lu_par_ocr(bloc):
    """Vrai si le texte du bloc vient de l'OCR."""
    if bloc.type == "image":
        return bool(bloc.texte_lu)
    return bloc.type == "texte" and bloc.confiance is not None


def bloc_avec_texte(bloc, texte):
    """Copie du bloc avec un nouveau texte (l'original n'est jamais modifié)."""
    if bloc.type == "image":
        return bloc.model_copy(update={"texte_lu": texte})
    return bloc.model_copy(update={"contenu": texte})


def notes_des_refus(motifs):
    """Une phrase par motif de refus, avec le nombre de modifications concernées."""
    notes = []
    for motif, nombre in motifs.items():
        if motif == "espaces":
            notes.append(f"{nombre} modification(s) ignorée(s) : espaces")
        else:
            notes.append(f"{nombre} modification(s) refusée(s) : {motif}")
    return notes


def filtrer_corrections(bruts, document):
    """Contrôle les propositions du LLM. Renvoie (document_corrige, modifications, notes)."""
    acceptees = []
    motifs = Counter()
    notes_blocs = []
    blocs_traites = set()
    for correction in bruts:
        bloc_id = identifiant_bloc(correction.bloc)
        numero = int(bloc_id[1:]) if bloc_id else 0
        if not 1 <= numero <= len(document.blocs):
            notes_blocs.append(f"bloc « {correction.bloc} » écarté : bloc inconnu")
            continue
        bloc = document.blocs[numero - 1]
        if bloc.type == "tableau":
            notes_blocs.append(f"bloc {bloc_id} écarté : les tableaux ne sont pas corrigés")
            continue
        if not correction.texte_corrige.strip():
            notes_blocs.append(f"bloc {bloc_id} écarté : texte corrigé vide")
            continue
        if bloc_id in blocs_traites:
            notes_blocs.append(f"bloc {bloc_id} écarté : proposé deux fois")
            continue
        blocs_traites.add(bloc_id)
        for m in calculer_modifications(texte_du_bloc(bloc), correction.texte_corrige, bloc_id):
            acceptee, motif = juger_modification(m)
            if acceptee:
                acceptees.append({**m, "ocr": est_lu_par_ocr(bloc)})
            else:
                motifs[motif] += 1

    # Ordre de lecture, puis numérotation M1, M2...
    acceptees.sort(key=lambda m: (int(m["bloc"][1:]), m["debut"]))
    modifications = [{"id": f"M{i}", **m} for i, m in enumerate(acceptees, start=1)]

    # Le texte corrigé est RECONSTRUIT par le code à partir des seules modifications acceptées.
    document_corrige = document.model_copy(deep=True)
    for bloc_id in {m["bloc"] for m in modifications}:
        index = int(bloc_id[1:]) - 1
        bloc = document.blocs[index]
        du_bloc = [m for m in modifications if m["bloc"] == bloc_id]
        document_corrige.blocs[index] = bloc_avec_texte(bloc, appliquer_modifications(texte_du_bloc(bloc), du_bloc))
    return document_corrige, modifications, notes_des_refus(motifs) + notes_blocs


def apercu_modifications(modifications):
    """Une ligne lisible par modification."""
    lignes = []
    for m in modifications:
        # Le contexte situe une insertion ou une suppression, invisibles sinon.
        lieu = f"après « …{m['contexte_avant']} »" if m.get("contexte_avant") else "au début du bloc"
        if m["type"] == "insertion":
            ligne = f"{m['id']} [{m['bloc']}] ajout de « {m['apres'].strip()} » {lieu}"
        elif m["type"] == "suppression":
            ligne = f"{m['id']} [{m['bloc']}] suppression de « {m['avant'].strip()} » {lieu}"
        else:
            ligne = f"{m['id']} [{m['bloc']}] « {m['avant']} » → « {m['apres']} »"
        if m["ocr"]:
            ligne += " (OCR)"
        lignes.append(ligne)
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Appel au LLM
# ---------------------------------------------------------------------------


def construire_prompt_corriger(texte_document):
    """Prompt de l'agent corriger, en français."""
    return f"""Tu es l'agent « corriger » de readrun. Ton rôle : corriger les fautes d'orthographe, de grammaire, d'accord et de ponctuation.

{CONSIGNE_DONNEES}

Règles :
- Ne change que ce qui est faux.
- Si tu hésites sur une correction, ne corrige pas.
- Ne reformule pas. Ne change ni le style, ni le sens, ni les chiffres, ni les noms propres.
- N'ajoute JAMAIS un mot.
- Ne complète pas une phrase coupée et ne devine pas une information manquante : laisse le passage tel quel.
- Ne touche pas aux blocs tableau.
- Renvoie UNIQUEMENT les blocs que tu modifies, avec leur identifiant (par exemple B3) et leur texte complet corrigé.
- Si rien n'est à corriger, renvoie une liste vide.

{texte_document}"""


def noeud_corriger(etat):
    """Nœud du graphe : propose des corrections. Ne modifie JAMAIS etat["document"]."""
    document = etat["document"]
    texte, nb_blocs_omis = preparer_document(document)
    chemin = list(etat.get("chemin", []))
    try:
        resultat = sortie_structuree(ResultatCorrection).invoke(construire_prompt_corriger(texte))
    except SystemExit:
        raise
    except Exception as erreur:
        print(f"Corriger : échec ({masquer(f'{type(erreur).__name__}: {erreur}')[:300]})")
        return {
            "document_corrige": None,
            "modifications": None,
            "notes_correction": [],
            "chemin": chemin + ["corriger:echec"],
        }
    document_corrige, modifications, notes = filtrer_corrections(resultat.corrections, document)
    if nb_blocs_omis:
        notes.append(f"{nb_blocs_omis} bloc(s) non transmis (document trop long) : non corrigés")
    return {
        "document_corrige": document_corrige,
        "modifications": modifications,
        "notes_correction": notes,
        "chemin": chemin + ["corriger"],
    }
