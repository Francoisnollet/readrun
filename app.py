"""Interface Streamlit de readrun.

Aucune logique métier ici : la page appelle les graphes (graphes.py) et l'export
(export.py), puis affiche l'état obtenu. Lancer avec :
    python -m streamlit run app.py
"""

import re

import pandas as pd
import streamlit as st

# On appelle toujours graphes.xxx() et export.xxx() (jamais un import direct de
# la fonction) : un test peut ainsi remplacer les graphes et l'export par des faux.
import export
import graphes
from config import masquer
from lecture import LECTEURS, texte_du_profil
from travail import document_de_travail

# Extensions acceptées, tirées du lecteur lui-même : une seule liste à tenir à jour.
EXTENSIONS = [extension.lstrip(".") for extension in LECTEURS]

# Noms des tâches tels qu'on les affiche (avec accents).
NOMS_TACHES = {
    "analyser": "analyser",
    "verifier": "vérifier",
    "corriger": "corriger",
    "structurer": "structurer",
    "synthetiser": "synthétiser",
}

# Charte graphique : ce que le thème (.streamlit/config.toml) ne sait pas régler.
# - titres en Cambria, comme le document d'architecture ; texte courant en Calibri ;
#   chaque police a un repli si elle n'est pas installée sur l'ordinateur ;
# - séparateurs et cadres (encadré « Notes ») en bleu ciel ;
# - légendes en gris bleuté, plus discrètes que le texte courant.
# Les encadrés d'alerte (st.warning, st.error) ne sont pas recolorés : la lisibilité prime.
# Le préfixe .stApp rend chaque règle prioritaire sur le style par défaut de Streamlit.
STYLE_CHARTE = """
<style>
.stApp h1, .stApp h2, .stApp h3 { font-family: Cambria, Georgia, serif; color: #02314D; }
.stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp button {
    font-family: Calibri, Arial, sans-serif;
}
.stApp hr, .stApp details { border-color: #5F99A4; }
.stApp [data-testid="stCaptionContainer"] { color: #6B7C88; }
/* Logotype : « read » en bleu nuit, « run » en blanc dans une pastille rouge.
   Aucune taille fixée : le titre garde la taille d'un titre Streamlit. */
.stApp .readrun-titre { font-family: Cambria, Georgia, serif; font-weight: 700; color: #02314D; }
.readrun-pastille {
    background: #D71F27;
    color: #FFFFFF;
    border-radius: 999px;
    padding: 0.05em 0.3em;
    margin-left: 0.08em;
    font-family: inherit;
    font-weight: inherit;
    white-space: nowrap;
}
</style>
"""

# Titre de la page : le logotype. aria-label garde le nom lu par un lecteur d'écran : « readrun ».
TITRE_LOGO = '<h1 class="readrun-titre" aria-label="readrun">read<span class="readrun-pastille">run</span></h1>'

AVERTISSEMENT_RELECTURE ="Relis chaque correction : le programme vérifie la forme des mots, pas leur sens."
LIGNES_APERCU_TABLEAU = 20


# ---------------------------------------------------------------------------
# Petits outils d'affichage
# ---------------------------------------------------------------------------


def echapper(texte):
    """Neutralise le Markdown : le texte d'un document s'affiche tel quel, sans mise en forme."""
    return re.sub(r"([\\`*_{}\[\]<>()#+\-.!|~$])", r"\\\1", str(texte))


def cle_case(essai, identifiant):
    """Clé d'une case à cocher. Le numéro d'essai change à chaque « Lancer » :
    les cases d'un nouveau traitement repartent donc toutes décochées."""
    return f"case_{essai}_{identifiant}"


def message_echec(erreur):
    """Message d'échec affichable : jamais de clé, jamais le contenu du fichier."""
    # Une erreur de validation Pydantic recopie les données reçues (donc
    # potentiellement le contenu du document) : on n'en montre que le type.
    if type(erreur).__name__ == "ValidationError":
        return f"Le traitement a échoué ({type(erreur).__name__})."
    return f"Le traitement a échoué : {masquer(erreur)[:300]}"


def plan_lisible(etat):
    """« Tâches : a → b ; après validation : c → d », à partir du plan calculé par le code."""
    taches = " → ".join(NOMS_TACHES.get(t, t) for t in etat.get("taches", [])) or "aucune"
    texte = f"Tâches : {taches}"
    if etat.get("taches_apres"):
        texte += " ; après validation : " + " → ".join(NOMS_TACHES.get(t, t) for t in etat["taches_apres"])
    return texte


def ligne_modification(m):
    """« M1 [B1] …contexte « avant » → « après » contexte… (OCR) »."""
    ligne = f"{m['id']} [{m['bloc']}] …{m.get('contexte_avant', '')} « {m['avant']} » → « {m['apres']} » {m.get('contexte_apres', '')}…"
    if m.get("ocr"):
        ligne += " (OCR)"
    return ligne


def nombre_corrections_appliquees(etat):
    """Lit le bilan écrit par travail.noeud_appliquer (« N modification(s) appliquée(s), … »)."""
    for note in reversed(etat.get("notes_correction") or []):
        trouve = re.match(r"(\d+) modification\(s\) appliquée\(s\)", note)
        if trouve:
            return int(trouve.group(1))
    return None


# ---------------------------------------------------------------------------
# Actions (appelées seulement sur un clic)
# ---------------------------------------------------------------------------


def initialiser_session():
    st.session_state.setdefault("etat", None)
    st.session_state.setdefault("etat_final", None)
    st.session_state.setdefault("essai", 0)
    st.session_state.setdefault("echec", None)


def etat_de_depart(demande, fichier, texte):
    """État de départ : la demande et UNE source, rien d'autre (aucun reste d'un essai précédent)."""
    if fichier is not None:
        return {"demande": demande, "nom_fichier": fichier.name, "octets": fichier.getvalue()}
    return {"demande": demande, "texte_colle": texte}


def lancer(demande, fichier, texte):
    """Repart de zéro, puis exécute le graphe 1."""
    st.session_state.etat = None
    st.session_state.etat_final = None
    st.session_state.echec = None
    st.session_state.essai += 1
    if fichier is None and not texte.strip():
        # Pas de source : inutile d'appeler le graphe.
        st.session_state.echec = "Aucun document fourni : importe un fichier ou colle un texte."
        return
    try:
        with st.spinner("Traitement en cours…"):
            st.session_state.etat = graphes.construire_graphe_proposer().invoke(etat_de_depart(demande, fichier, texte))
    except (Exception, SystemExit) as erreur:
        # SystemExit : levé par config.creer_llm quand la clé manque.
        st.session_state.echec = message_echec(erreur)


def finaliser(ids_valides):
    """Exécute le graphe 2 avec les seuls identifiants cochés ([] = ne rien appliquer)."""
    etat = st.session_state.etat
    try:
        with st.spinner("Application des corrections…"):
            st.session_state.etat_final = graphes.construire_graphe_finaliser().invoke({**etat, "ids_valides": ids_valides})
    except (Exception, SystemExit) as erreur:
        st.session_state.echec = message_echec(erreur)


def tout_cocher(cles):
    """Rappel du bouton « Tout cocher » : exécuté avant le réaffichage des cases."""
    for cle in cles:
        st.session_state[cle] = True


# ---------------------------------------------------------------------------
# Affichage des résultats
# ---------------------------------------------------------------------------


def afficher_lecture(document):
    st.subheader("Lecture")
    st.markdown(f"**{echapper(document.nom)}** — type {document.type_fichier}, {len(document.blocs)} bloc(s)")
    # Encadré visible : un avertissement de lecture (OCR, tableau vide…) change la
    # confiance qu'on peut avoir dans tout le reste.
    for avertissement in document.avertissements:
        st.warning(f"Avertissement de lecture : {echapper(avertissement)}")


def afficher_plan(etat):
    st.subheader("Plan")
    st.markdown(plan_lisible(etat))
    if etat.get("raison"):
        st.caption(f"Raison du routeur : {echapper(etat['raison'])}")
    st.caption("Chemin : " + " → ".join(etat.get("chemin", [])))


def afficher_analyse(analyse):
    if analyse is None:
        st.warning("L'analyse a échoué.")
        return
    st.markdown(f"**Nature :** {echapper(analyse.get('nature', ''))}")
    st.markdown(f"**Sujet :** {echapper(analyse.get('sujet', ''))}")
    st.markdown("**Idées principales :**")
    for idee in analyse.get("idees_principales", []):
        st.markdown(f"- {echapper(idee)}")
    for remarque in analyse.get("remarques", []):
        st.caption(echapper(remarque))


def afficher_problemes(problemes):
    if problemes is None:
        st.warning("La vérification a échoué.")
        return
    if not problemes:
        st.info("Aucun problème signalé.")
        return
    colonnes = ["id", "categorie", "bloc", "extrait", "explication", "question", "ocr"]
    tableau = pd.DataFrame([[p.get(c) for c in colonnes] for p in problemes], columns=colonnes)
    tableau.columns = ["id", "catégorie", "bloc", "extrait", "explication", "question", "OCR"]
    st.dataframe(tableau, hide_index=True)


def afficher_validation(etat):
    """Validation : avertissement, une case par modification (décochée), trois boutons."""
    modifications = etat["modifications"]
    essai = st.session_state.essai
    cles = [cle_case(essai, m["id"]) for m in modifications]
    st.warning(AVERTISSEMENT_RELECTURE)
    for m, cle in zip(modifications, cles):
        st.checkbox(echapper(ligne_modification(m)), key=cle)

    with st.container(horizontal=True):
        st.button("Tout cocher", key="tout_cocher", on_click=tout_cocher, args=(cles,))
        appliquer = st.button("Appliquer les corrections cochées", key="appliquer", type="primary")
        rien = st.button("Ne rien appliquer", key="rien")

    # Sans clic sur l'un de ces deux boutons, rien n'est appliqué.
    if appliquer:
        finaliser([m["id"] for m, cle in zip(modifications, cles) if st.session_state.get(cle)])
        st.rerun()
    if rien:
        finaliser([])
        st.rerun()


def afficher_corrections(etat):
    modifications = etat.get("modifications")
    if modifications is None:
        st.warning("La correction a échoué.")
        return
    if not modifications:
        st.info("Aucune correction proposée.")
        return
    if graphes.validation_en_attente(etat):
        afficher_validation(etat)
        return
    valides = etat.get("ids_valides") or []
    for m in modifications:
        statut = "validée" if m["id"] in valides else "non retenue"
        st.markdown(f"{echapper(ligne_modification(m))} — {statut}")


def afficher_structure(structure):
    sections = (structure or {}).get("sections")
    if not sections:
        st.warning("Aucune structure proposée.")
        return
    for section in sections:
        st.markdown(f"**{echapper(section['titre'])}** — blocs {', '.join(section['blocs'])}")


def afficher_synthese(synthese):
    synthese = synthese or {}
    if synthese.get("resume"):
        st.markdown(echapper(synthese["resume"]))
    else:
        st.warning("Aucun résumé fiable n'a pu être produit.")
    for point in synthese.get("points_cles", []):
        st.markdown(f"- {echapper(point['texte'])} ({point['bloc']})")


def afficher_bloc(bloc):
    if bloc.type == "texte":
        st.markdown(echapper(bloc.contenu))
    elif bloc.type == "tableau":
        st.text(texte_du_profil(bloc))
        apercu = pd.DataFrame(bloc.lignes[:LIGNES_APERCU_TABLEAU], columns=bloc.colonnes)
        st.dataframe(apercu, alt=f"Les {len(apercu)} premières lignes du tableau {bloc.nom}")
    else:
        st.image(bloc.octets, caption=bloc.nom, alt=f"Image {bloc.nom}")
        st.markdown(echapper(bloc.texte_lu))


def afficher_document(etat):
    document = document_de_travail(etat)
    nombre = nombre_corrections_appliquees(etat)
    if nombre is not None:
        st.success(f"{nombre} correction(s) appliquée(s)")
    sections = (etat.get("structure") or {}).get("sections") or []
    # Titre de section affiché juste avant son premier bloc.
    titres = {section["blocs"][0]: section["titre"] for section in sections if section.get("blocs")}
    for numero, bloc in enumerate(document.blocs, start=1):
        if f"B{numero}" in titres:
            st.subheader(echapper(titres[f"B{numero}"]))
        afficher_bloc(bloc)


def afficher_notes(etat):
    notes = list(etat.get("notes_verification") or []) + list(etat.get("notes_correction") or [])
    notes += (etat.get("structure") or {}).get("notes") or []
    notes += (etat.get("synthese") or {}).get("notes") or []
    with st.expander("Notes"):
        if not notes:
            st.caption("Aucune note.")
        for note in notes:
            st.caption(echapper(note))


def afficher_onglets(etat):
    """Onglets de résultat : seulement ceux qui existent dans l'état."""
    onglets = [
        ("Analyse", "analyse", afficher_analyse),
        ("Problèmes", "problemes", afficher_problemes),
        ("Structure", "structure", afficher_structure),
        ("Synthèse", "synthese", afficher_synthese),
    ]
    presents = [o for o in onglets if o[1] in etat]
    noms = [nom for nom, _, _ in presents]
    if "modifications" in etat:
        # Ordre des tâches : Corrections vient après Analyse et Problèmes.
        noms.insert(len([n for n in noms if n in ("Analyse", "Problèmes")]), "Corrections")
    noms.append("Document")
    conteneurs = dict(zip(noms, st.tabs(noms)))
    for nom, cle, fonction in presents:
        with conteneurs[nom]:
            fonction(etat[cle])
    if "Corrections" in conteneurs:
        with conteneurs["Corrections"]:
            afficher_corrections(etat)
    with conteneurs["Document"]:
        afficher_document(etat)


def afficher_export(etat):
    """Export : seulement quand les résultats sont définitifs (pas de validation en attente)."""
    st.subheader("Export")
    formats = export.formats_disponibles(document_de_travail(etat))
    choix = st.selectbox("Format", formats, key="format_export")
    rapport = st.checkbox("Inclure le rapport", value=True, key="inclure_rapport")
    try:
        nom_fichier, octets, mime = export.exporter(etat, choix, rapport)
    except Exception as erreur:
        st.error(f"L'export a échoué : {masquer(erreur)[:300]}")
        return
    st.download_button("Télécharger", data=octets, file_name=nom_fichier, mime=mime,
                       key="telecharger", on_click="ignore", icon=":material/download:")


def afficher_resultats(etat):
    if etat.get("erreur"):
        st.error(masquer(etat["erreur"]))
        return
    afficher_lecture(etat["document"])
    afficher_plan(etat)
    afficher_onglets(etat)
    afficher_notes(etat)
    if not graphes.validation_en_attente(etat):
        afficher_export(etat)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

st.set_page_config(page_title="readrun", page_icon=":material/description:")
st.markdown(STYLE_CHARTE, unsafe_allow_html=True)
initialiser_session()

st.markdown(TITRE_LOGO, unsafe_allow_html=True)
st.markdown(
    "Assistant documentaire : il analyse, vérifie, corrige, structure et synthétise "
    "un document, puis te laisse exporter le résultat."
)

fichier = st.file_uploader("Importer un fichier", type=EXTENSIONS, key="fichier")
texte = st.text_area("… ou coller un texte", key="texte")
demande = st.text_input("Que veux-tu faire ?", key="demande", placeholder="Ex. : corrige les fautes et résume")

# Le graphe 1 ne s'exécute QUE sur ce clic, jamais à chaque réaffichage.
if st.button("Lancer", key="lancer", type="primary"):
    lancer(demande, fichier, texte)

if st.session_state.echec:
    st.error(st.session_state.echec)
else:
    # Après validation, on affiche l'état final ; avant, l'état du graphe 1.
    etat_affiche = st.session_state.etat_final or st.session_state.etat
    if etat_affiche is not None:
        afficher_resultats(etat_affiche)
