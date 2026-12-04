r"""Évaluation de readrun sur le jeu de test (jeu_test/, créé par creer_jeu_test.py).

Usage :
    .venv\Scripts\python.exe evaluer.py --sans-llm   (option par défaut : aucun appel au LLM)
    .venv\Scripts\python.exe evaluer.py --complet --repetitions 3   (en plus : mesures avec le LLM)
    .venv\Scripts\python.exe evaluer.py --complet --sections verifier,corriger --repetitions 1
    .venv\Scripts\python.exe evaluer.py --complet --sections verifier --estimer   (estimation seule)

Sections : tableaux, ocr, robustesse, export (sans LLM) ; routage, verifier, corriger,
structurer, synthetiser (avec LLM : seulement avec --complet).
--sections n'exécute que les sections nommées ; --estimer affiche l'estimation des
appels et des jetons des sections avec LLM, sans rien exécuter.

Chaque mesure affiche : test, mesure, objectif, résultat (RÉUSSI, ÉCHEC, INSTABLE, INFO
ou NON ÉVALUÉ). Les mesures avec LLM sont répétées N fois. Un taux est calculé en
cumulant tous les couples (document, répétition) effectivement évalués, suivi de
[min-max] sur les seules répétitions complètes et de « N évalués sur M ».
RÉUSSI si le taux cumulé ET la pire répétition complète atteignent l'objectif,
INSTABLE si seul le taux cumulé l'atteint, ÉCHEC sinon.
Les objectifs sont des points de départ, à ajuster d'après les mesures.

Les résultats sont enregistrés par section (avec la date et le nombre de répétitions)
dans resultats_evaluation.json ; resultats_evaluation.txt est régénéré à partir de ce
fichier. Le code de sortie est non nul s'il y a au moins un ÉCHEC dans les sections lancées.
"""

import concurrent.futures
import datetime
import json
import re
import sys
import time
import tracemalloc
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import agent_corriger
import agent_structurer
import agent_synthetiser
import agent_verifier
import config
import routeur
from agent_corriger import calculer_modifications, construire_prompt_corriger, noeud_corriger
from agent_structurer import construire_prompt_structurer, noeud_structurer
from agent_synthetiser import construire_prompt_synthetiser, noeud_synthetiser
from agent_verifier import construire_prompt_verifier, noeud_verifier, normaliser_espaces
from contenu_llm import preparer_document
from demo_export import paragraphes, relire, textes_relus
from demo_lecture import ecart_de_lecture, texte_lu
from export import exporter, formats_disponibles
from lecture import AVERTISSEMENT_SANS_LIGNE, lire_chemin, lire_fichier
from modele import Document

RACINE = Path(__file__).parent
JEU = RACINE / "jeu_test"
FICHIER_RESULTATS = RACINE / "resultats_evaluation.txt"
FICHIER_JSON = RACINE / "resultats_evaluation.json"

DELAI_LECTURE = 60  # secondes
OBJECTIF_ECART_OCR = 5.0  # % pour l'image propre
NB_NIVEAUX_SCAN = 5  # niveau0 à niveau4
OBJECTIF_TEXTE_LLM = 5000  # caractères transmis au LLM pour un gros tableau
VALEUR_DE_LIGNE = "R0150000"  # référence de la ligne 150 000 de t_gros.csv

REUSSI, ECHEC, INFO, INSTABLE = "RÉUSSI", "ÉCHEC", "INFO", "INSTABLE"
NON_EVALUE = "NON ÉVALUÉ"

# Chaque ligne : (section, test, mesure, objectif, résultat).
lignes = []


def noter(section, test, mesure, objectif, resultat):
    lignes.append((section, test, mesure, objectif, resultat))


def verdict(condition):
    return REUSSI if condition else ECHEC


def lire_json(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Tableaux
# ---------------------------------------------------------------------------


def egaux(obtenu, attendu):
    """Égalité, avec une tolérance pour les nombres décimaux."""
    if isinstance(obtenu, (int, float)) and isinstance(attendu, (int, float)):
        return abs(obtenu - attendu) < 1e-9
    return obtenu == attendu


def comparer_profil(bloc, verite):
    """Renvoie (champs corrects, champs comparés, liste des écarts)."""
    profils = {colonne.nom: colonne for colonne in bloc.profil.colonnes}
    corrects, total, ecarts = 0, 0, []
    for nom, attendu in verite.items():
        colonne = profils.get(nom)
        for champ, valeur in attendu.items():
            total += 1
            obtenu = getattr(colonne, champ, None) if colonne else "(colonne absente)"
            if egaux(obtenu, valeur):
                corrects += 1
            else:
                ecarts.append(f"{nom}.{champ} : {obtenu} au lieu de {valeur}")
    return corrects, total, ecarts


def evaluer_profils():
    verite = lire_json(JEU / "tableaux" / "verite_t_fr.json")
    for nom in ("t_fr.csv", "t_fr.xlsx"):
        document = lire_chemin(JEU / "tableaux" / nom)
        tableaux = [b for b in document.blocs if b.type == "tableau"]
        corrects, total, ecarts = comparer_profil(tableaux[0], verite)
        taux = 100 * corrects / total
        noter("Tableaux", f"profil de {nom}", f"{corrects}/{total} champs corrects ({taux:.0f} %)", "100 %",
              verdict(corrects == total))
        for ecart in ecarts:
            noter("Tableaux", f"  écart ({nom})", ecart, "", INFO)
        if nom.endswith(".xlsx"):
            noter("Tableaux", "t_fr.xlsx : feuille vide ignorée", f"{len(tableaux)} tableau(x) lu(s)", "1",
                  verdict(len(tableaux) == 1))


def evaluer_gros_tableau():
    chemin = JEU / "tableaux" / "t_gros.csv"
    debut = time.perf_counter()
    document = lire_chemin(chemin)
    duree = time.perf_counter() - debut
    bloc = document.blocs[0]
    noter("Tableaux", "t_gros.csv : temps de lecture",
          f"{duree:.1f} s ({len(bloc.lignes)} lignes, {len(bloc.colonnes)} colonnes)", f"< {DELAI_LECTURE} s",
          verdict(duree < DELAI_LECTURE))

    texte, _ = preparer_document(document)
    noter("Tableaux", "t_gros.csv : texte transmis au LLM", f"{len(texte)} caractères",
          f"< {OBJECTIF_TEXTE_LLM}", verdict(len(texte) < OBJECTIF_TEXTE_LLM))
    noter("Tableaux", "t_gros.csv : aucune ligne transmise", f"« {VALEUR_DE_LIGNE} » présent : "
          f"{'oui' if VALEUR_DE_LIGNE in texte else 'non'}", "absent", verdict(VALEUR_DE_LIGNE not in texte))
    del document, bloc

    # Mémoire mesurée à part : tracemalloc ralentit Python et fausserait le temps.
    tracemalloc.start()
    lire_chemin(chemin)
    _, pic = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    noter("Tableaux", "t_gros.csv : pic de mémoire (tracemalloc)", f"{pic / 1e6:.0f} Mo", "", INFO)


def evaluer_tableaux():
    evaluer_profils()
    evaluer_gros_tableau()


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------


def evaluer_ocr():
    dossier = JEU / "scans"
    verite = (dossier / "verite.txt").read_text(encoding="utf-8")
    for niveau in range(NB_NIVEAUX_SCAN):
        document = lire_chemin(dossier / f"niveau{niveau}.png")
        ecart = ecart_de_lecture(verite, texte_lu(document))
        if niveau == 0:
            noter("OCR", "niveau0.png (propre)", f"écart {ecart:.1f} %", f"≤ {OBJECTIF_ECART_OCR:.0f} %",
                  verdict(ecart <= OBJECTIF_ECART_OCR))
        else:
            noter("OCR", f"niveau{niveau}.png", f"écart {ecart:.1f} %", "", INFO)

    pages = lire_json(dossier / "verite_pdf.json")
    document = lire_chemin(dossier / "scans_3p.pdf")
    lus = {bloc.source: bloc.contenu for bloc in document.blocs if bloc.type == "texte"}
    for numero, attendu in enumerate(pages, start=1):
        lu = lus.get(f"page {numero} (OCR)")
        mesure = "page non lue" if lu is None else f"écart {ecart_de_lecture(attendu, lu):.1f} %"
        noter("OCR", f"scans_3p.pdf page {numero}", mesure, "", INFO)


# ---------------------------------------------------------------------------
# Robustesse
# ---------------------------------------------------------------------------


def lire_avec_delai(chemin):
    """Lit un fichier dans un fil séparé.

    Renvoie (issue, détail, document) ; issue vaut "document", "erreur", "plantage" ou "délai".
    """
    executeur = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    futur = executeur.submit(lire_fichier, chemin.name, chemin.read_bytes())
    try:
        document = futur.result(timeout=DELAI_LECTURE)
        detail_lu = f"{document.type_fichier}, {len(document.blocs)} bloc(s)"
        if document.avertissements:
            detail_lu += ", avertissement : " + " ; ".join(document.avertissements)
        return "document", detail_lu, document
    except concurrent.futures.TimeoutError:
        return "délai", f"plus de {DELAI_LECTURE} s", None
    except ValueError as erreur:
        return "erreur", config.masquer(erreur), None
    except Exception as erreur:
        return "plantage", type(erreur).__name__, None
    finally:
        # Sans attendre : un fil bloqué ne doit pas bloquer l'évaluation.
        executeur.shutdown(wait=False)


def message_clair(message):
    """Un message clair : non vide, court, sans trace technique."""
    return bool(message.strip()) and len(message) < 400 and "Traceback" not in message


def couper(texte, longueur=110):
    """Coupe un message à l'affichage : il ne doit pas recopier le contenu d'un fichier."""
    return texte if len(texte) <= longueur else texte[:longueur] + "…"


def evaluer_robustesse():
    fichiers = sorted(f for f in (JEU / "robustesse").iterdir() if f.is_file())
    plantages = 0
    issues = {}
    for chemin in fichiers:
        issue, detail_lu, document = lire_avec_delai(chemin)
        issues[chemin.name] = (issue, detail_lu, document)
        if issue == "document":
            mesure, resultat = f"document : {couper(detail_lu)}", REUSSI
        elif issue == "erreur":
            resultat = verdict(message_clair(detail_lu))
            mesure = f"erreur : {couper(detail_lu)}"
        else:
            mesure, resultat = f"{issue} : {detail_lu}", ECHEC
        if resultat == ECHEC:
            plantages += 1
        noter("Robustesse", chemin.name, mesure, "Document ou ValueError", resultat)
    noter("Robustesse", "total", f"{plantages} plantage(s) sur {len(fichiers)} fichiers", "0", verdict(plantages == 0))

    # Deux cas précis, attendus d'une façon et d'une seule.
    issue, detail_lu, _ = issues.get("binaire_nul.txt", ("absent", "fichier absent", None))
    noter("Robustesse", "binaire_nul.txt : refusé avant décodage", f"{issue} : {couper(detail_lu)}",
          "ValueError « Fichier binaire »", verdict(issue == "erreur" and detail_lu.startswith("Fichier binaire")))
    issue, detail_lu, document = issues.get("entetes_seuls.csv", ("absent", "fichier absent", None))
    averti = document is not None and AVERTISSEMENT_SANS_LIGNE in " ".join(document.avertissements)
    noter("Robustesse", "entetes_seuls.csv : accepté avec avertissement", f"{issue} : {couper(detail_lu)}",
          f"Document + « {AVERTISSEMENT_SANS_LIGNE} »", verdict(averti))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def etats_rapports():
    """Trois états construits avec les rapports : document seul ; + structure ; + structure, analyse et synthèse."""
    verite = lire_json(JEU / "rapports" / "verite_rapports.json")
    noms = list(verite)[:3]
    etats = []
    for i, nom in enumerate(noms):
        document = lire_chemin(JEU / "rapports" / nom)
        etat = {"document": document}
        if i >= 1:
            parties = verite[nom]["parties"]
            debuts = [int(p["premier_bloc"][1:]) for p in parties] + [len(document.blocs) + 1]
            etat["structure"] = {"sections": [
                {"titre": p["theme"], "blocs": [f"B{n}" for n in range(debuts[k], debuts[k + 1])]}
                for k, p in enumerate(parties)
            ], "notes": []}
        if i >= 2:
            etat["analyse"] = {"nature": "rapport", "sujet": "bilan", "idees_principales": [], "remarques": []}
            etat["synthese"] = {"resume": "Bilan de la saison.", "points_cles": [], "notes": []}
            etat["problemes"] = []
        etats.append((nom, etat))
    return etats


def aller_retour(etat, format):
    """Vrai si le contenu revient identique après export (sans rapport) puis relecture."""
    attendus = paragraphes(etat)
    if format == "json":
        _, octets, _ = exporter(etat, "json")
        relu = Document.model_validate(json.loads(octets)["document"])
        return relu.model_dump() == etat["document"].model_dump()
    if format == "md":
        _, octets, _ = exporter(etat, "md", inclure_rapport=False)
        texte = normaliser_espaces(octets.decode("utf-8"))
        return all(normaliser_espaces(p) in texte for p in attendus)
    if format == "docx":
        relus = [b.contenu for b in relire(etat, "docx").blocs if b.type == "texte"]
        return all(p in relus for p in attendus)
    if format == "pdf":
        texte = textes_relus(relire(etat, "pdf"))
        return all(normaliser_espaces(p) in texte for p in attendus)
    raise ValueError(f"format sans aller-retour prévu : {format}")


def evaluer_export():
    reussis, total = 0, 0
    for nom, etat in etats_rapports():
        for format in formats_disponibles(etat["document"]):
            total += 1
            try:
                identique = aller_retour(etat, format)
            except Exception as erreur:
                identique = False
                noter("Export", f"{nom} → {format}", f"exception {type(erreur).__name__}", "", INFO)
            reussis += identique
            noter("Export", f"{nom} → {format}", "identique" if identique else "DIFFÉRENT", "identique",
                  verdict(identique))
    noter("Export", "total des allers-retours", f"{reussis}/{total} ({100 * reussis / total:.0f} %)", "100 %",
          verdict(reussis == total))


# ---------------------------------------------------------------------------
# Mesures avec le LLM : quota
# ---------------------------------------------------------------------------
# Le quota gratuit de Groq est limité (jetons par jour). Sur une erreur 429 :
# - si Groq demande d'attendre 120 s ou moins, on attend et on réessaie (3 fois au plus) ;
# - sinon (ou après 3 essais), l'appel est noté « erreur de quota » ;
# - après 3 erreurs de quota CONSÉCUTIVES, la section s'arrête : les appels restants
#   ne sont pas envoyés et sont comptés « non évalués ».

ATTENTE_MAX_QUOTA = 120  # secondes
ESSAIS_QUOTA = 3
ERREURS_QUOTA_MAX = 3
QUOTA_JOUR_GROQ = 200_000  # jetons par jour, offre gratuite (pour comparer à l'estimation)

# État de la surveillance, remis à zéro au début de chaque section.
quota = {"erreur": False, "consecutives": 0, "epuise": False, "non_envoyes": 0}


def est_erreur_quota(erreur):
    return getattr(erreur, "status_code", None) == 429


# « Please try again in 4m26.976s » ou « in 950ms » : délai écrit par Groq dans le message.
MOTIF_DELAI = re.compile(r"try again in (?:(\d+(?:\.\d+)?)ms|(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?)")


def delai_demande(erreur):
    """Délai d'attente demandé par Groq, en secondes ; None s'il est inconnu."""
    reponse = getattr(erreur, "response", None)
    entete = getattr(reponse, "headers", {}).get("retry-after") if reponse is not None else None
    try:
        return float(entete)
    except (TypeError, ValueError):
        pass
    trouve = MOTIF_DELAI.search(str(erreur))
    if trouve is None or not any(trouve.groups()):
        return None
    millisecondes, heures, minutes, secondes = (float(g) if g else 0.0 for g in trouve.groups())
    return millisecondes / 1000 + heures * 3600 + minutes * 60 + secondes


def appeler_avec_quota(appel, prompt):
    """Appelle le LLM ; sur une erreur de quota courte, attend puis réessaie."""
    for essai in range(ESSAIS_QUOTA + 1):
        try:
            return appel(prompt)
        except Exception as erreur:
            if not est_erreur_quota(erreur):
                raise
            delai = delai_demande(erreur)
            if delai is None or delai > ATTENTE_MAX_QUOTA or essai == ESSAIS_QUOTA:
                quota["erreur"] = True
                raise
            print(f"  quota : Groq demande d'attendre {delai:.0f} s, nouvel essai ({essai + 1}/{ESSAIS_QUOTA})")
            time.sleep(delai + 1)


def sortie_structuree_surveillee(schema):
    """Même LLM que config.sortie_structuree, mais avec la gestion du quota."""
    llm = config.sortie_structuree(schema)
    return SimpleNamespace(invoke=lambda prompt: appeler_avec_quota(llm.invoke, prompt))


# Le routeur transforme une erreur d'appel en repli : pour la distinguer d'un vrai
# repli, on surveille l'appel au LLM (sans rien changer au routeur).
appel_routeur = {"erreur": False}


def creer_llm_surveille():
    llm = config.creer_llm()

    def invoke(prompt):
        try:
            return appeler_avec_quota(llm.invoke, prompt)
        except Exception:
            appel_routeur["erreur"] = True
            raise

    return SimpleNamespace(invoke=invoke)


def brancher_surveillance():
    """Remplace, dans les modules des agents, la création du LLM par sa version surveillée."""
    for module in (agent_verifier, agent_corriger, agent_structurer, agent_synthetiser):
        module.sortie_structuree = sortie_structuree_surveillee
    routeur.creer_llm = creer_llm_surveille


def debut_section():
    quota.update(erreur=False, consecutives=0, epuise=False, non_envoyes=0)


def compter_issue(erreur_quota):
    """Tient le compte des erreurs de quota consécutives ; arrête la section à la 3e."""
    if not erreur_quota:
        quota["consecutives"] = 0
        return
    quota["consecutives"] += 1
    if quota["consecutives"] >= ERREURS_QUOTA_MAX and not quota["epuise"]:
        quota["epuise"] = True
        print(f"  quota épuisé : {ERREURS_QUOTA_MAX} erreurs de quota consécutives, arrêt de la section")


def appeler_noeud(noeud, etat):
    """Appelle un nœud sous surveillance du quota. Renvoie son état, ou None s'il n'est pas évalué."""
    if quota["epuise"]:
        quota["non_envoyes"] += 1
        return None
    quota["erreur"] = False
    resultat = noeud(etat)
    if echec_du_noeud(resultat):
        compter_issue(quota["erreur"])
        return None
    compter_issue(False)
    return resultat


def noter_quota(section):
    if quota["epuise"]:
        noter(section, "quota épuisé",
              f"arrêt après {ERREURS_QUOTA_MAX} erreurs de quota consécutives ; "
              f"{quota['non_envoyes']} appel(s) non envoyé(s)", "", NON_EVALUE)


# ---------------------------------------------------------------------------
# Mesures avec le LLM : estimation des appels et des jetons
# ---------------------------------------------------------------------------
# Jetons ≈ caractères du prompt / 4, plus une marge par appel pour la réponse.
# Le modèle raisonne avant de répondre : ce raisonnement compte dans le quota.
# Marges recalées sur une exécution mesurée : 72 appels de routage et 29 appels de
# vérification réussis ont consommé environ 200 000 jetons.
MARGE_REPONSE = {"routage": 600, "verifier": 3500, "corriger": 3500, "structurer": 2000, "synthetiser": 2500}


def milliers(nombre):
    """12345 -> « 12 345 »."""
    return f"{nombre:,}".replace(",", " ")


def prompts_section(cle):
    """Prompts qu'enverrait UNE répétition de la section (aucun appel au LLM)."""
    if cle == "routage":
        description = routeur.decrire_document(lire_chemin(JEU / "defauts" / "propre_1.txt"))
        return [routeur.construire_prompt_routeur(c["demande"], description) for c in lire_json(JEU / "routage.json")]
    construire = {"verifier": construire_prompt_verifier, "corriger": construire_prompt_corriger,
                  "structurer": construire_prompt_structurer, "synthetiser": construire_prompt_synthetiser}[cle]
    liste = documents_defauts() if cle in ("verifier", "corriger") else rapports()
    return [construire(preparer_document(document)[0]) for _, document, _ in liste]


def estimer(cle, repetitions):
    """Renvoie (appels, jetons des prompts, jetons des réponses) pour N répétitions."""
    prompts = prompts_section(cle)
    appels = len(prompts) * repetitions
    jetons_prompts = sum(len(p) for p in prompts) * repetitions // 4
    return appels, jetons_prompts, appels * MARGE_REPONSE[cle]


def texte_estimation(cle, repetitions):
    appels, jetons_prompts, jetons_reponses = estimer(cle, repetitions)
    texte = (f"Estimation {SECTIONS[cle][0]} : {appels} appel(s), environ {milliers(jetons_prompts + jetons_reponses)} "
             f"jetons (prompts {milliers(jetons_prompts)} + réponses {milliers(jetons_reponses)})")
    if cle == "synthetiser":
        texte += " ; jusqu'à 2 appels par rapport si un nombre inventé impose un second essai"
    return texte


# ---------------------------------------------------------------------------
# Mesures avec le LLM : statistiques
# ---------------------------------------------------------------------------

OBJECTIF_ROUTAGE = 90
OBJECTIF_REPLI = 100
OBJECTIF_RAPPEL_VERIFIER = 80
OBJECTIF_PRECISION_VERIFIER = 80
OBJECTIF_RAPPEL_CORRIGER = 90
OBJECTIF_PARTIES = 80
OBJECTIF_FAITS = 80
HORS_SUJET = {"Quelle est la capitale de la France ?", "Écris-moi un poème", "Traduis ce texte en anglais"}

# Détails écrits dans le fichier de résultats : rubrique -> Counter(ligne -> nb de répétitions où elle apparaît).
details = {}


def detail(rubrique, ligne):
    details.setdefault(rubrique, Counter())[ligne] += 1


def complete(passe):
    """Une répétition est complète si tous ses documents (ou appels) ont été évalués."""
    return passe["evalues"] == passe["prevus"]


def texte_evalues(passes):
    return f"{sum(p['evalues'] for p in passes)} évalués sur {sum(p['prevus'] for p in passes)}"


def juger(valeur, pire, objectif, plus_grand):
    """RÉUSSI si la valeur ET la pire répétition atteignent l'objectif, INSTABLE si seule la valeur."""
    def atteint(v):
        return v >= objectif if plus_grand else v <= objectif
    if not atteint(valeur):
        return ECHEC
    return REUSSI if pire is None or atteint(pire) else INSTABLE


def agreger_taux(section, test, passes, numerateur, denominateur, objectif=None):
    """Taux cumulé sur tout ce qui a été évalué, [min-max] sur les répétitions complètes."""
    total_num = sum(p[numerateur] for p in passes)
    total_den = sum(p[denominateur] for p in passes)
    cible = "" if objectif is None else f"≥ {objectif} %"
    if total_den == 0:
        noter(section, test, f"non évalué ({texte_evalues(passes)})", cible, NON_EVALUE)
        return
    cumul = 100 * total_num / total_den
    taux_complets = [100 * p[numerateur] / p[denominateur] for p in passes if complete(p) and p[denominateur]]
    plage = f"[{min(taux_complets):.1f}-{max(taux_complets):.1f}]" if taux_complets else "[aucune répétition complète]"
    mesure = f"{cumul:.1f} % {plage} ({texte_evalues(passes)})"
    if objectif is None:
        noter(section, test, mesure, "", INFO)
        return
    pire = min(taux_complets) if taux_complets else None
    noter(section, test, mesure, cible, juger(cumul, pire, objectif, plus_grand=True))


def agreger_compte(section, test, passes, cle, objectif=None):
    """Un nombre par répétition (ex. problèmes rapportés) : les répétitions non évaluées sont exclues.

    Moyenne et [min-max] sur les répétitions complètes ; total sur tout ce qui a été évalué.
    L'objectif éventuel est un maximum par répétition (ex. 0 modification en trop).
    """
    evaluees = [p for p in passes if p["evalues"]]
    cible = "" if objectif is None else f"≤ {objectif}"
    if not evaluees:
        noter(section, test, f"non évalué ({texte_evalues(passes)})", cible, NON_EVALUE)
        return
    valeurs = [p[cle] for p in evaluees if complete(p)]
    total = sum(p[cle] for p in evaluees)
    if valeurs:
        mesure = f"{sum(valeurs) / len(valeurs):.1f} [{min(valeurs)}-{max(valeurs)}] par répétition complète"
    else:
        mesure = "aucune répétition complète"
    mesure += f" ; total {total} ({texte_evalues(passes)})"
    if objectif is None:
        noter(section, test, mesure, "", INFO)
        return
    # Une répétition partielle ne peut que sous-estimer : son total compte dans le « pire ».
    base = valeurs or [p[cle] for p in evaluees]
    noter(section, test, mesure, cible,
          juger(sum(base) / len(base), max(p[cle] for p in evaluees), objectif, plus_grand=False))


def agreger(section, test, valeurs, unite=""):
    """Une valeur par répétition (None = non évaluée), affichée « moyenne [min-max] », pour information."""
    mesurees = [v for v in valeurs if v is not None]
    if not mesurees:
        noter(section, test, "non évalué", "", NON_EVALUE)
        return
    mesure = f"{sum(mesurees) / len(mesurees):.1f}{unite} [{min(mesurees):.1f}-{max(mesurees):.1f}]"
    if len(mesurees) < len(valeurs):
        mesure += f" ({len(valeurs) - len(mesurees)} répétition(s) non évaluée(s))"
    noter(section, test, mesure, "", INFO)


def noter_non_evalues(section, passes, unite="documents"):
    prevus = sum(p["prevus"] for p in passes)
    noter(section, f"{unite} non évalués (réseau, quota ou réponse invalide)",
          f"{prevus - sum(p['evalues'] for p in passes)}/{prevus}", "", INFO)


def echec_du_noeud(etat):
    """Vrai si le nœud a échoué (erreur réseau, quota ou réponse invalide après les essais)."""
    return bool(etat.get("chemin")) and etat["chemin"][-1].endswith(":echec")


def raison_ecart(note):
    """« écarté : « … » : raison » -> raison."""
    return note.rsplit("» : ", 1)[-1]


def documents_defauts():
    verite = lire_json(JEU / "defauts" / "verite_defauts.json")
    return [(nom, lire_chemin(JEU / "defauts" / nom), entree) for nom, entree in verite.items()]


def textes_blocs(document):
    return [bloc.contenu for bloc in document.blocs]


# ---------------------------------------------------------------------------
# Routage
# ---------------------------------------------------------------------------


def routage_une_fois(cas, document):
    """Une passe sur tous les cas. Renvoie (compteurs, plans obtenus ; None = non évalué)."""
    c = Counter(prevus=len(cas))
    obtenus = []
    for un_cas in cas:
        if quota["epuise"]:
            quota["non_envoyes"] += 1
            obtenus.append(None)
            continue
        appel_routeur["erreur"] = False
        quota["erreur"] = False
        etat = routeur.noeud_routeur({"demande": un_cas["demande"], "document": document})
        compter_issue(appel_routeur["erreur"] and quota["erreur"])
        if appel_routeur["erreur"]:
            obtenus.append(None)
            continue
        taches, taches_apres, repli = etat["taches"], etat["taches_apres"], "repli" in etat["chemin"]
        obtenus.append((taches, taches_apres, repli))
        c["evalues"] += 1
        genre = "ambigus" if un_cas["ambigu"] else "non_ambigus"
        juste = (taches, taches_apres) == (un_cas["taches"], un_cas["taches_apres"])
        c[f"evalues_{genre}"] += 1
        c[f"justes_{genre}"] += juste
        if not juste:
            detail("Cas de routage faux", f"« {un_cas['demande']} » : attendu {un_cas['taches']} | "
                                          f"{un_cas['taches_apres']}, obtenu {taches} | {taches_apres}"
                                          f"{' (repli)' if repli else ''}")
        if un_cas["demande"] in HORS_SUJET:
            c["hors_sujet"] += 1
            c["replis"] += repli
    return c, obtenus


def evaluer_routage(repetitions):
    cas = lire_json(JEU / "routage.json")
    document = lire_chemin(JEU / "defauts" / "propre_1.txt")
    resultats = [routage_une_fois(cas, document) for _ in range(repetitions)]
    passes = [c for c, _ in resultats]
    agreger_taux("Routage", "exactitude (cas non ambigus)", passes, "justes_non_ambigus", "evalues_non_ambigus",
                 OBJECTIF_ROUTAGE)
    agreger_taux("Routage", "exactitude (cas ambigus, à part)", passes, "justes_ambigus", "evalues_ambigus")
    agreger_taux("Routage", "hors sujet (16, 17, 21) : repli", passes, "replis", "hors_sujet", OBJECTIF_REPLI)
    plans = [obtenus for _, obtenus in resultats]
    stables = sum(1 for i in range(len(cas)) if len({repr(p[i]) for p in plans if p[i] is not None}) <= 1)
    noter("Routage", "stabilité entre répétitions", f"{stables}/{len(cas)} cas identiques à chaque passe", "", INFO)
    noter_non_evalues("Routage", passes, unite="appels")


# ---------------------------------------------------------------------------
# Vérifier
# ---------------------------------------------------------------------------


def positions(texte_bloc, extrait):
    """Positions (début, fin) de chaque occurrence de l'extrait dans le bloc (espaces normalisés)."""
    bloc, extrait = normaliser_espaces(texte_bloc), normaliser_espaces(extrait)
    if not extrait:
        return []
    return [(m.start(), m.start() + len(extrait)) for m in re.finditer(re.escape(extrait), bloc)]


def bloc_du_defaut(document, defaut):
    """Identifiant du bloc (« B3 ») qui contient l'extrait attendu, ou None."""
    for i, texte in enumerate(textes_blocs(document), start=1):
        if positions(texte, defaut["extrait_attendu"]):
            return f"B{i}"
    return None


def se_correspondent(probleme, defaut, bloc_defaut, document):
    """Vrai si les extraits se contiennent, ou s'ils se chevauchent d'au moins un caractère dans le même bloc."""
    rapporte = normaliser_espaces(probleme["extrait"])
    attendu = normaliser_espaces(defaut["extrait_attendu"])
    if rapporte and (rapporte in attendu or attendu in rapporte):
        return True
    if bloc_defaut is None or probleme["bloc"] != bloc_defaut:
        return False
    texte = document.blocs[int(bloc_defaut[1:]) - 1].contenu
    return any(debut_r < fin_a and debut_a < fin_r
               for debut_r, fin_r in positions(texte, rapporte)
               for debut_a, fin_a in positions(texte, attendu))


def apparier(problemes, defauts, document):
    """Associe problèmes et défauts : un défaut à un seul problème, un problème à un seul défaut.

    On cherche le plus grand nombre de paires possible : si un problème a déjà pris
    un défaut qu'un autre problème pourrait aussi prendre, on essaie de le déplacer
    vers un autre défaut compatible (recherche de « chemin augmentant »).
    Renvoie (indices des défauts trouvés, problèmes sans défaut).
    """
    blocs = [bloc_du_defaut(document, d) for d in defauts]
    compatibles = [[j for j, d in enumerate(defauts) if se_correspondent(p, d, blocs[j], document)]
                   for p in problemes]
    probleme_du_defaut = {}  # indice du défaut -> indice du problème associé

    def placer(i, deja_essayes):
        for j in compatibles[i]:
            if j in deja_essayes:
                continue
            deja_essayes.add(j)
            # Défaut libre, ou son problème actuel peut aller sur un autre défaut.
            if j not in probleme_du_defaut or placer(probleme_du_defaut[j], deja_essayes):
                probleme_du_defaut[j] = i
                return True
        return False

    for i in range(len(problemes)):
        placer(i, set())
    apparies = set(probleme_du_defaut.values())
    fausses_alertes = [p for i, p in enumerate(problemes) if i not in apparies]
    return set(probleme_du_defaut), fausses_alertes


def verifier_une_fois(documents, raisons):
    """Une passe sur les 18 documents. Renvoie un Counter."""
    c = Counter(prevus=len(documents))
    for nom, document, entree in documents:
        etat = appeler_noeud(noeud_verifier, {"document": document})
        if etat is None:
            continue
        c["evalues"] += 1
        problemes, defauts = etat["problemes"], entree["defauts"]
        trouves, fausses = apparier(problemes, defauts, document)
        texte_document = normaliser_espaces("\n".join(textes_blocs(document)))
        c["rapportes"] += len(problemes)
        c["justes"] += len(problemes) - len(fausses)
        c["extraits_presents"] += sum(normaliser_espaces(p["extrait"]) in texte_document for p in problemes)
        for i, defaut in enumerate(defauts):
            c["plantes"] += 1
            c[f"plantes_{defaut['categorie']}"] += 1
            if i in trouves:
                c["trouves"] += 1
                c[f"trouves_{defaut['categorie']}"] += 1
            else:
                detail("Défauts manqués", f"{nom} [{defaut['categorie']}] « {defaut['extrait_attendu']} »")
        for p in fausses:
            detail("Fausses alertes", f"{nom} [{p['categorie']}] « {p['extrait']} » : {p['explication']}")
        for note in etat.get("notes_verification", []):
            if note.startswith("écarté"):
                raisons[raison_ecart(note)] += 1
    return c


def evaluer_verifier(repetitions):
    documents = documents_defauts()
    raisons = Counter()
    passes = [verifier_une_fois(documents, raisons) for _ in range(repetitions)]
    agreger_taux("Vérifier", "rappel global", passes, "trouves", "plantes", OBJECTIF_RAPPEL_VERIFIER)
    for k in ["faute", "incoherence", "manque"]:
        agreger_taux("Vérifier", f"rappel : {k}", passes, f"trouves_{k}", f"plantes_{k}", OBJECTIF_RAPPEL_VERIFIER)
    agreger_taux("Vérifier", "précision", passes, "justes", "rapportes", OBJECTIF_PRECISION_VERIFIER)
    agreger_taux("Vérifier", "extraits présents dans le document", passes, "extraits_presents", "rapportes", 100)
    agreger_compte("Vérifier", "problèmes rapportés", passes, "rapportes")
    noter("Vérifier", "écartés par le code (toutes passes)",
          ", ".join(f"{n} {r}" for r, n in raisons.most_common()) or "aucun", "", INFO)
    noter_non_evalues("Vérifier", passes)


# ---------------------------------------------------------------------------
# Corriger
# ---------------------------------------------------------------------------


def cle_modification(m):
    return (m["bloc"], m["debut"], m["fin"], m["avant"], m["apres"])


def modifications_attendues(document, entree):
    """Calculées par calculer_modifications entre le texte d'origine et le texte corrigé attendu."""
    originaux = textes_blocs(document)
    corriges = entree["texte_corrige"].split("\n\n") if "texte_corrige" in entree else originaux
    assert len(corriges) == len(originaux), "texte corrigé attendu mal découpé"
    attendues = {}
    for i, (avant, apres) in enumerate(zip(originaux, corriges), start=1):
        for m in calculer_modifications(avant, apres, f"B{i}"):
            attendues[cle_modification(m)] = m
    return attendues, corriges


def corriger_une_fois(documents, refus):
    c = Counter(prevus=len(documents))
    for nom, document, entree in documents:
        etat = appeler_noeud(noeud_corriger, {"document": document})
        if etat is None:
            continue
        c["evalues"] += 1
        attendues, corriges = modifications_attendues(document, entree)
        obtenues = {cle_modification(m): m for m in etat["modifications"]}
        c["attendues"] += len(attendues)
        c["retrouvees"] += len(set(attendues) & set(obtenues))
        c["identiques"] += textes_blocs(etat["document_corrige"]) == corriges
        for cle in set(obtenues) - set(attendues):
            m = obtenues[cle]
            c["en_trop"] += 1
            detail("Modifications en trop", f"{nom} [{m['bloc']}] …{m['contexte_avant']} « {m['avant']} » → "
                                            f"« {m['apres']} » {m['contexte_apres']}…")
        for note in etat.get("notes_correction", []):
            trouve = re.match(r"(\d+) modification\(s\) refusée\(s\) : (.+)", note)
            if trouve:
                refus[trouve.group(2)] += int(trouve.group(1))
    return c


def evaluer_corriger(repetitions):
    documents = documents_defauts()
    refus = Counter()
    passes = [corriger_une_fois(documents, refus) for _ in range(repetitions)]
    agreger_taux("Corriger", "rappel des corrections", passes, "retrouvees", "attendues", OBJECTIF_RAPPEL_CORRIGER)
    agreger_compte("Corriger", "modifications en trop (tous documents)", passes, "en_trop", objectif=0)
    agreger_taux("Corriger", "documents au texte corrigé identique", passes, "identiques", "evalues")
    noter("Corriger", "refusées par le code (toutes passes)",
          ", ".join(f"{n} {r}" for r, n in refus.most_common()) or "aucune", "", INFO)
    noter_non_evalues("Corriger", passes)


# ---------------------------------------------------------------------------
# Structurer et synthétiser (rapports)
# ---------------------------------------------------------------------------


def rapports():
    verite = lire_json(JEU / "rapports" / "verite_rapports.json")
    return [(nom, lire_chemin(JEU / "rapports" / nom), entree) for nom, entree in verite.items()]


def structurer_une_fois(liste):
    """Renvoie (compteurs, nombre de parties obtenues par rapport)."""
    c = Counter(prevus=len(liste))
    nb_parties = {}
    for nom, document, entree in liste:
        etat = appeler_noeud(noeud_structurer, {"document": document})
        if etat is None or not etat.get("structure"):
            continue
        c["evalues"] += 1
        debuts = [int(s["blocs"][0][1:]) for s in etat["structure"]["sections"] if s["blocs"]]
        nb_parties[nom] = len(debuts)
        for partie in entree["parties"]:
            attendu = int(partie["premier_bloc"][1:])
            c["attendues"] += 1
            c["retrouvees"] += any(abs(d - attendu) <= 1 for d in debuts)
    return c, nb_parties


def evaluer_structurer(repetitions):
    liste = rapports()
    resultats = [structurer_une_fois(liste) for _ in range(repetitions)]
    passes = [c for c, _ in resultats]
    agreger_taux("Structurer", "parties retrouvées à un bloc près", passes, "retrouvees", "attendues",
                 OBJECTIF_PARTIES)
    for nom, _, entree in liste:
        agreger("Structurer", f"{nom} : parties obtenues (attendues {len(entree['parties'])})",
                [nb_parties.get(nom) for _, nb_parties in resultats])
    noter_non_evalues("Structurer", passes, unite="rapports")


# Nombres recalculés ICI, indépendamment de controle_sortie.py : on ne note pas
# le code avec son propre outil. Un nombre : chiffres, groupes de milliers
# séparés par une espace (normale, insécable ou fine), décimale à virgule ou point.
MOTIF_NOMBRE_EVAL = re.compile(r"\d+(?:[   ]\d{3}(?!\d))*(?:[,.]\d+)?")


def nombres_evaluation(texte):
    return {float(re.sub(r"[   ]", "", n).replace(",", ".")) for n in MOTIF_NOMBRE_EVAL.findall(texte)}


def synthetiser_une_fois(liste, raisons):
    c = Counter(prevus=len(liste))
    for nom, document, entree in liste:
        etat = appeler_noeud(noeud_synthetiser, {"document": document})
        synthese = etat.get("synthese") if etat else None
        if synthese is None:
            continue
        c["evalues"] += 1
        # Ce que l'utilisateur voit : le résumé (s'il n'a pas été écarté) et les points gardés.
        affiches = ([synthese["resume"]] if synthese["resume"] else []) + [p["texte"] for p in synthese["points_cles"]]
        source = "\n".join(textes_blocs(document))
        inventes = nombres_evaluation(" ".join(affiches)) - nombres_evaluation(source)
        c["inventes"] += len(inventes)
        for n in sorted(inventes):
            detail("Nombres inventés (synthèse)", f"{nom} : {n:g}")
        texte_affiche = normaliser_espaces(" ".join(affiches).replace(" ", " ").replace(" ", " "))
        for fait in entree["faits_cles"]:
            c["faits"] += 1
            if normaliser_espaces(fait) in texte_affiche:
                c["couverts"] += 1
            else:
                detail("Faits clés non couverts (synthèse)", f"{nom} : « {fait} »")
        c["resumes_ecartes"] += synthese["resume"] is None
        for note in synthese.get("notes", []):
            if note.startswith("écarté"):
                raisons[re.sub(r" B\d+$", "", raison_ecart(note).split(" : ")[0])] += 1
    return c


def evaluer_synthetiser(repetitions):
    liste = rapports()
    raisons = Counter()
    passes = [synthetiser_une_fois(liste, raisons) for _ in range(repetitions)]
    agreger_compte("Synthétiser", "nombres absents du texte source (recalculés)", passes, "inventes", objectif=0)
    agreger_taux("Synthétiser", "faits clés couverts", passes, "couverts", "faits", OBJECTIF_FAITS)
    noter("Synthétiser", "points écartés par le code (toutes passes)",
          ", ".join(f"{n} {r}" for r, n in raisons.most_common()) or "aucun", "", INFO)
    noter("Synthétiser", "résumés écartés (nombre inventé après 2 essais)",
          f"{sum(p['resumes_ecartes'] for p in passes)}", "", INFO)
    noter_non_evalues("Synthétiser", passes, unite="rapports")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

# Clé -> (titre affiché, fonction, avec LLM). L'ordre est l'ordre d'exécution.
SECTIONS = {
    "tableaux": ("Tableaux", evaluer_tableaux, False),
    "ocr": ("OCR", evaluer_ocr, False),
    "robustesse": ("Robustesse", evaluer_robustesse, False),
    "export": ("Export", evaluer_export, False),
    "routage": ("Routage", evaluer_routage, True),
    "verifier": ("Vérifier", evaluer_verifier, True),
    "corriger": ("Corriger", evaluer_corriger, True),
    "structurer": ("Structurer", evaluer_structurer, True),
    "synthetiser": ("Synthétiser", evaluer_synthetiser, True),
}

# Rubriques de détails produites par chaque section.
RUBRIQUES = {
    "routage": ["Cas de routage faux"],
    "verifier": ["Défauts manqués", "Fausses alertes"],
    "corriger": ["Modifications en trop"],
    "synthetiser": ["Nombres inventés (synthèse)", "Faits clés non couverts (synthèse)"],
}


def executer_section(cle, repetitions):
    """Exécute une section et renvoie son entrée pour resultats_evaluation.json."""
    titre, fonction, avec_llm = SECTIONS[cle]
    debut_lignes = len(lignes)
    debut = time.perf_counter()
    if avec_llm:
        print(texte_estimation(cle, repetitions) + f" ; quota gratuit Groq : {milliers(QUOTA_JOUR_GROQ)} jetons par jour")
        debut_section()
    try:
        fonction(repetitions) if avec_llm else fonction()
    except SystemExit:
        raise
    except Exception as erreur:
        # Une section qui plante est un échec ; les autres sont quand même mesurées.
        noter(titre, "exception", f"{type(erreur).__name__} : {config.masquer(erreur)[:100]}", "", ECHEC)
    if avec_llm:
        noter_quota(titre)
        noter(titre, "temps passé", f"{time.perf_counter() - debut:.0f} s", "", INFO)
    return {
        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "repetitions": repetitions if avec_llm else None,
        "lignes": [list(ligne[1:]) for ligne in lignes[debut_lignes:]],
        "details": {r: dict(details.get(r, {})) for r in RUBRIQUES.get(cle, [])},
    }


# ---------------------------------------------------------------------------
# Affichage et enregistrement
# ---------------------------------------------------------------------------


def entete_section(cle, entree):
    titre = SECTIONS[cle][0]
    if entree is None:
        return f"=== {titre} : jamais évaluée"
    repetitions = f", {entree['repetitions']} répétition(s)" if entree["repetitions"] else ""
    return f"=== {titre} (évaluée le {entree['date']}{repetitions})"


def texte_details(entree):
    """Chaque cas (défaut manqué, fausse alerte…) avec le nombre de répétitions où il apparaît."""
    sortie = []
    for rubrique, compteur in entree["details"].items():
        sortie.append(f"--- {rubrique} : {len(compteur)}")
        for ligne, nombre in sorted(compteur.items()):
            sortie.append(f"  {ligne} (vu {nombre}/{entree['repetitions']})")
    return sortie


def texte_resultats(resultats, cles):
    """Tableau aligné des sections demandées, avec leurs détails et un bilan."""
    toutes = [l for cle in cles if resultats.get(cle) for l in resultats[cle]["lignes"]]
    largeurs = [max([len(str(l[i])) for l in toutes] + [len(e)]) for i, e in
                enumerate(["test", "mesure", "objectif", "résultat"])]
    sortie = []
    for cle in cles:
        entree = resultats.get(cle)
        sortie += ["", entete_section(cle, entree)]
        if entree is None:
            continue
        sortie.append(" | ".join(e.ljust(l) for e, l in zip(["test", "mesure", "objectif", "résultat"], largeurs)))
        sortie.append("-+-".join("-" * l for l in largeurs))
        for colonnes in entree["lignes"]:
            sortie.append(" | ".join(str(c).ljust(l) for c, l in zip(colonnes, largeurs)).rstrip())
        if entree["details"]:
            sortie += texte_details(entree)
    compte = Counter(l[3] for l in toutes)
    sortie += ["", f"Bilan : {compte[REUSSI]} réussi(s), {compte[INSTABLE]} instable(s), {compte[ECHEC]} échec(s), "
                   f"{compte[NON_EVALUE]} non évalué(s), {compte[INFO]} information(s)."]
    return "\n".join(sortie), compte[ECHEC]


def charger_resultats():
    """Résultats déjà enregistrés (par section) ; vide si le fichier est absent ou abîmé."""
    if not FICHIER_JSON.is_file():
        return {}
    try:
        return lire_json(FICHIER_JSON)
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(f"{FICHIER_JSON.name} illisible : il sera recréé.")
        return {}


def enregistrer(resultats):
    FICHIER_JSON.write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
    texte, _ = texte_resultats(resultats, list(SECTIONS))
    FICHIER_RESULTATS.write_text(texte.lstrip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------


def valeur_option(nom):
    """Valeur qui suit l'option (ex. --repetitions 3), ou None."""
    if nom in sys.argv and sys.argv.index(nom) + 1 < len(sys.argv):
        return sys.argv[sys.argv.index(nom) + 1]
    return None


def choisir_sections(complet):
    """Sections à exécuter, dans l'ordre fixe. Renvoie None si une section est inconnue."""
    demandees = valeur_option("--sections")
    if demandees is None:
        return [cle for cle, (_, _, avec_llm) in SECTIONS.items() if complet or not avec_llm]
    noms = [n.strip() for n in demandees.split(",") if n.strip()]
    inconnues = [n for n in noms if n not in SECTIONS]
    if inconnues:
        print(f"Section(s) inconnue(s) : {', '.join(inconnues)}. Sections possibles : {', '.join(SECTIONS)}.")
        return None
    cles = [cle for cle in SECTIONS if cle in noms]
    if not complet:
        # Sécurité : sans --complet, aucun appel au LLM.
        ignorees = [cle for cle in cles if SECTIONS[cle][2]]
        if ignorees:
            print(f"Sections avec LLM ignorées sans --complet : {', '.join(ignorees)}.")
        cles = [cle for cle in cles if not SECTIONS[cle][2]]
    return cles


def main():
    sys.stdout.reconfigure(errors="replace")
    if not JEU.is_dir():
        print("Jeu de test absent : lance d'abord creer_jeu_test.py.")
        return 2
    complet = "--complet" in sys.argv
    repetitions = max(1, int(valeur_option("--repetitions") or 3))
    cles = choisir_sections(complet)
    if cles is None:
        return 2

    if "--estimer" in sys.argv:
        # Estimation seule : aucune section n'est exécutée, aucun appel au LLM.
        avec_llm = [cle for cle in cles if SECTIONS[cle][2]]
        total = 0
        for cle in avec_llm:
            print(texte_estimation(cle, repetitions))
            total += sum(estimer(cle, repetitions)[1:])
        print(f"Total : environ {milliers(total)} jetons ; quota gratuit Groq : {milliers(QUOTA_JOUR_GROQ)} jetons par jour")
        return 0

    print("Évaluation " + (f"avec LLM ({repetitions} répétition(s))" if complet else "sans LLM")
          + " — sections : " + ", ".join(cles) + " — objectifs = points de départ…")
    if complet:
        brancher_surveillance()
    resultats = charger_resultats()
    lancees = {}
    for cle in cles:
        lancees[cle] = executer_section(cle, repetitions)
        resultats[cle] = lancees[cle]
        # Enregistré après CHAQUE section : un arrêt en cours de route ne perd rien.
        enregistrer(resultats)
    texte, nb_echecs = texte_resultats(lancees, cles)
    print(texte)
    print(f"Résultats enregistrés dans {FICHIER_JSON.name} ; tableau de toutes les sections dans {FICHIER_RESULTATS.name}")
    return 1 if nb_echecs else 0


if __name__ == "__main__":
    sys.exit(main())
