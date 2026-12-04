"""Tests de l'interface (app.py), sans navigateur ni LLM.

Les graphes sont remplacés par de faux graphes : les vrais graphes LangGraph,
construits avec les nœuds bidons de demo_graphes.py, enveloppés dans un « espion »
qui note chaque état reçu. app.py appelle graphes.construire_graphe_xxx() par
l'attribut du module : remplacer cet attribut suffit.
"""

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

import config  # charge .env (sans l'afficher) : GROQ_API_KEY est alors dans l'environnement s'il est rempli
import export
import graphes
from agent_corriger import CorrectionBloc, filtrer_corrections
from demo_graphes import agent_bidon, noeuds_bidons, routeur_bidon

# Les vrais constructeurs, gardés avant tout remplacement.
VRAI_PROPOSER = graphes.construire_graphe_proposer
VRAI_FINALISER = graphes.construire_graphe_finaliser
VRAI_EXPORTER = export.exporter

TEXTE = "Ils sont arrivé hier. Nous somme partis. Les enfant jouent."
TEXTE_CORRIGE = "Ils sont arrivés hier. Nous sommes partis. Les enfants jouent."
AVERTISSEMENT = "Relis chaque correction : le programme vérifie la forme des mots, pas leur sens."
SCANS = Path(__file__).parent / "jeu_test" / "scans"
MARQUE_OCR = "reconnaissance optique"  # mot de l'avertissement OCR (le reste est échappé pour le Markdown)

resultats = []


def ok(libelle, condition, detail=""):
    resultats.append(bool(condition))
    print(f"[{'OK' if condition else 'ÉCHEC'}] {libelle}" + ("" if condition else f" -> {detail}"))


# ---------------------------------------------------------------------------
# Faux graphes
# ---------------------------------------------------------------------------


def corriger_trois(etat):
    """Corriger bidon : trois vraies modifications (M1, M2, M3), calculées par le code."""
    corrige, modifications, notes = filtrer_corrections(
        [CorrectionBloc(bloc="B1", texte_corrige=TEXTE_CORRIGE)], etat["document"])
    return {"document_corrige": corrige, "modifications": modifications, "notes_correction": notes,
            "chemin": list(etat.get("chemin", [])) + ["corriger"]}


def espion(graphe, appels):
    """Faux graphe : note une copie de l'état reçu, puis exécute le graphe bidon."""
    def invoke(etat):
        appels.append(dict(etat))
        return graphe.invoke(etat)
    return SimpleNamespace(invoke=invoke)


def installer(taches, taches_apres, corriger=corriger_trois, routeur=None):
    """Remplace les deux graphes par des graphes bidons espionnés. Renvoie les listes d'appels."""
    appels = {"proposer": [], "finaliser": []}
    autres = {"routeur": routeur} if routeur else {}
    noeuds = noeuds_bidons(taches, taches_apres, corriger=corriger, **autres)
    graphes.construire_graphe_proposer = lambda noeuds_=None: espion(VRAI_PROPOSER(noeuds), appels["proposer"])
    graphes.construire_graphe_finaliser = lambda noeuds_=None: espion(VRAI_FINALISER(noeuds), appels["finaliser"])
    return appels


def restaurer():
    graphes.construire_graphe_proposer = VRAI_PROPOSER
    graphes.construire_graphe_finaliser = VRAI_FINALISER
    export.exporter = VRAI_EXPORTER


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def ouvrir():
    at = AppTest.from_file("app.py", default_timeout=120)
    return at.run()


def lancer(at, texte=TEXTE, demande="corrige et résume"):
    at.text_area(key="texte").set_value(texte)
    at.text_input(key="demande").set_value(demande)
    return at.button(key="lancer").click().run()


def lancer_fichier(at, nom, octets, mime, demande="analyse"):
    """Importe un fichier (sans texte collé) puis clique sur Lancer."""
    at.file_uploader(key="fichier").set_value((nom, octets, mime))
    at.text_input(key="demande").set_value(demande)
    return at.button(key="lancer").click().run()


def routeur_espion(appels_routeur):
    """Routeur bidon qui note chacun de ses appels : on vérifie ainsi qu'il n'est pas appelé."""
    bidon = routeur_bidon(["analyser"], [])

    def noeud(etat):
        appels_routeur.append(etat.get("demande"))
        return bidon(etat)
    return noeud


def avertissements(at):
    return [w.value for w in at.warning]


def cases(at):
    return [c for c in at.checkbox if c.key and c.key.startswith("case_")]


def textes_page(at):
    """Tout le contenu de la page, sous forme de texte (pour chercher une valeur interdite)."""
    morceaux = []

    def parcourir(noeud):
        proto = getattr(noeud, "proto", None)
        if proto is not None:
            morceaux.append(str(proto))
        for enfant in getattr(noeud, "children", {}).values():
            parcourir(enfant)

    parcourir(at._tree)
    return "\n".join(morceaux)


def textes_markdown(at):
    return [m.value for m in at.markdown] + [c.value for c in at.caption]


def boutons_telechargement(at):
    return at.get("download_button")


def sans_exception(at):
    return not at.exception


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_a():
    at = ouvrir()
    # Le titre est le logotype HTML (« read » + pastille « run ») : on vérifie que son texte,
    # balises retirées, et son nom accessible (aria-label) sont toujours « readrun ».
    titres = [m.value for m in at.markdown if 'class="readrun-titre"' in m.value]
    texte_titre = re.sub(r"<[^>]+>", "", titres[0]) if titres else None
    ok("a. la page se charge sans exception",
       sans_exception(at) and texte_titre == "readrun" and 'aria-label="readrun"' in titres[0],
       at.exception or titres)


def test_b():
    installer(["analyser", "verifier", "corriger"], ["structurer", "synthetiser"])
    at = lancer(ouvrir())
    textes = textes_markdown(at)
    attendu = "Tâches : analyser → vérifier → corriger ; après validation : structurer → synthétiser"
    ok("b. le plan calculé par le code est affiché", attendu in textes, textes)
    ok("b. la raison du routeur est affichée", any(t.startswith("Raison du routeur : bidon") for t in textes), textes)
    ok("b. le chemin est affiché",
       "Chemin : lire → routeur → analyser → verifier → corriger → validation" in textes, textes)
    ok("b. aucune exception", sans_exception(at), at.exception)


def test_c():
    installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    avertissements = [w.value for w in at.warning]
    les_cases = cases(at)
    ok("c. l'avertissement de relecture est affiché", AVERTISSEMENT in avertissements, avertissements)
    ok("c. une case par modification (3)", len(les_cases) == 3, [c.label for c in les_cases])
    ok("c. toutes les cases sont décochées", les_cases and not any(c.value for c in les_cases))
    ok("c. pas encore d'export", not at.selectbox and not boutons_telechargement(at))
    print("    cases :", " | ".join(c.label for c in les_cases))


def test_d():
    appels = installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    les_cases = cases(at)
    les_cases[0].check()
    les_cases[2].check()
    at.button(key="appliquer").click().run()
    recu = appels["finaliser"][-1].get("ids_valides") if appels["finaliser"] else "aucun appel"
    ok("d. M1 et M3 cochées -> le graphe 2 reçoit ['M1', 'M3']", recu == ["M1", "M3"], recu)
    succes = [s.value for s in at.success]
    ok("d. l'onglet Document indique « 2 correction(s) appliquée(s) »", "2 correction(s) appliquée(s)" in succes, succes)

    appels = installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    at.button(key="rien").click().run()
    recu = appels["finaliser"][-1].get("ids_valides") if appels["finaliser"] else "aucun appel"
    ok("d. « Ne rien appliquer » -> le graphe 2 reçoit []", recu == [], recu)


def test_e():
    installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    at.button(key="tout_cocher").click().run()
    valeurs = [c.value for c in cases(at)]
    ok("e. « Tout cocher » coche toutes les cases", valeurs == [True, True, True], valeurs)


def test_f():
    appels = installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    at.button(key="appliquer").click().run()
    recu = appels["finaliser"][-1].get("ids_valides") if appels["finaliser"] else "aucun appel"
    ok("f. Appliquer sans rien cocher -> le graphe 2 reçoit []", recu == [], recu)


def test_g():
    appels = installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    cases(at)[0].check()
    at.button(key="appliquer").click().run()
    attendus = export.formats_disponibles(appels["finaliser"][-1]["document"])
    options = at.selectbox(key="format_export").options if at.selectbox else []
    ok("g. après validation : sélecteur de format avec formats_disponibles", options == attendus,
       f"{options} au lieu de {attendus}")
    ok("g. après validation : bouton de téléchargement présent", len(boutons_telechargement(at)) == 1)
    ok("g. « Inclure le rapport » cochée par défaut", at.checkbox(key="inclure_rapport").value is True)
    ok("g. aucune exception", sans_exception(at), at.exception)


def test_h():
    appels = installer(["analyser"], [])
    at = lancer(ouvrir(), texte="   ")
    ok("h. texte collé vide -> st.error", len(at.error) == 1, [e.value for e in at.error])
    ok("h. aucun résultat affiché", not at.tabs and not at.subheader, [s.value for s in at.subheader])
    ok("h. le graphe de traitement n'est pas appelé", appels["proposer"] == [] and appels["finaliser"] == [])

    # Erreur renvoyée par le graphe (lecture impossible) : st.error seul, rien d'autre.
    erreur = agent_bidon("lire", {"erreur": "Le fichier « x.pdf » est vide."})
    installer(["analyser"], [])
    noeuds = noeuds_bidons(["analyser"], [], lire=erreur)
    graphes.construire_graphe_proposer = lambda noeuds_=None: VRAI_PROPOSER(noeuds)
    at = lancer(ouvrir())
    ok("h. état en erreur -> seulement st.error",
       len(at.error) == 1 and not at.tabs and not at.subheader and not at.selectbox, [e.value for e in at.error])


def test_i():
    appels = installer(["corriger"], ["synthetiser"])
    at = lancer(ouvrir())
    cases(at)[0].check()
    at.button(key="appliquer").click().run()
    at = lancer(at)
    depart = appels["proposer"][-1]
    ok("i. nouveau Lancer : l'état de départ ne contient que demande et source",
       set(depart) == {"demande", "texte_colle"} and "ids_valides" not in depart, sorted(depart))
    valeurs = [c.value for c in cases(at)]
    ok("i. nouveau Lancer : les cases sont de nouveau décochées", valeurs == [False, False, False], valeurs)
    ok("i. nouveau Lancer : plus d'export (validation en attente)", not boutons_telechargement(at))


def test_j():
    nom = "GROQ_API_KEY"
    reelle = os.environ.get(nom)
    # Sans clé dans l'environnement, on en met une factice le temps du test. Elle ne ressemble
    # à aucune clé (aucun des préfixes reconnus par config.masquer()) : si elle est masquée, c'est par sa valeur
    # exacte lue dans l'environnement, et non grâce à un motif de config.masquer().
    valeur = reelle or "fausse-valeur-pour-test-j"
    os.environ[nom] = valeur
    try:
        # Un graphe qui échoue avec la clé dans son message (cas d'une erreur réseau mal écrite).
        def invoke_qui_echoue(etat):
            raise RuntimeError(f"connexion refusée pour la clé {valeur}")
        graphes.construire_graphe_proposer = lambda noeuds_=None: SimpleNamespace(invoke=invoke_qui_echoue)
        at = lancer(ouvrir())
        page_erreur = textes_page(at)

        installer(["analyser", "verifier", "corriger"], ["structurer", "synthetiser"])
        at = lancer(ouvrir())
        at.button(key="appliquer").click().run()
        page_resultat = textes_page(at)
    finally:
        if reelle is None:
            del os.environ[nom]
    origine = "réelle" if reelle else "factice"
    # On compare dans le code : la valeur n'est jamais affichée.
    ok(f"j. la valeur de {nom} ({origine}) n'apparaît dans aucun texte de la page",
       valeur not in page_erreur and valeur not in page_resultat)
    ok("j. l'erreur est affichée, masquée", "***" in page_erreur)


def test_k():
    sans_modif = agent_bidon("corriger", {"modifications": []})
    appels = installer(["corriger"], ["synthetiser"], corriger=sans_modif)
    at = lancer(ouvrir())
    ok("k. corriger sans modification : pas de case à cocher", not cases(at))
    ok("k. export proposé tout de suite", at.selectbox and len(boutons_telechargement(at)) == 1)
    ok("k. le graphe 2 n'est pas appelé", appels["finaliser"] == [])


def test_l():
    appels_routeur = []
    appels = installer(["analyser"], [], routeur=routeur_espion(appels_routeur))
    at = lancer_fichier(ouvrir(), "niveau4.png", (SCANS / "niveau4.png").read_bytes(), "image/png")
    erreurs = [e.value for e in at.error]
    ok("l. niveau4.png (aucun texte lu) -> st.error « Aucun texte lisible dans « niveau4.png » »",
       erreurs == ["Aucun texte lisible dans « niveau4.png »"], erreurs)
    ok("l. aucun lancement : routeur jamais appelé, aucun résultat affiché",
       appels_routeur == [] and not at.tabs and not at.subheader and len(appels["proposer"]) == 1,
       f"routeur {appels_routeur}, onglets {len(at.tabs)}")


def test_m():
    appels_routeur = []
    installer(["analyser"], [], routeur=routeur_espion(appels_routeur))
    at = lancer_fichier(ouvrir(), "niveau3.png", (SCANS / "niveau3.png").read_bytes(), "image/png")
    ocr = [w for w in avertissements(at) if MARQUE_OCR in w]
    ok("m. niveau3.png -> un encadré st.warning avec l'avertissement OCR", len(ocr) == 1, avertissements(at))
    ok("m. niveau3.png : le traitement continue (routeur appelé, pas d'erreur)",
       appels_routeur and not at.error, [e.value for e in at.error])


def test_n():
    installer(["analyser"], [])
    texte = "Un fichier texte ordinaire.\n\nIl est lu directement, sans OCR.".encode("utf-8")
    at = lancer_fichier(ouvrir(), "ordinaire.txt", texte, "text/plain")
    ok("n. fichier texte -> pas d'avertissement OCR", not any(MARQUE_OCR in w for w in avertissements(at)),
       avertissements(at))
    ok("n. fichier texte : traitement affiché sans erreur", at.tabs and not at.error, [e.value for e in at.error])


def test_o():
    """C1 directement sur le graphe 1 (vrai nœud lire, routeur espion) : aucun appel au LLM possible."""
    appels_routeur = []
    noeuds = noeuds_bidons([], [], routeur=routeur_espion(appels_routeur))
    etat = VRAI_PROPOSER(noeuds).invoke({"demande": "analyse", "chemin_fichier": str(SCANS / "niveau4.png")})
    ok("o. graphe 1 sur niveau4.png : chemin [lire], erreur exacte, routeur jamais appelé",
       etat["chemin"] == ["lire"] and etat.get("erreur") == "Aucun texte lisible dans « niveau4.png »"
       and appels_routeur == [], f"{etat['chemin']} / {etat.get('erreur')} / {appels_routeur}")
    etat = VRAI_PROPOSER(noeuds).invoke({"demande": "analyse", "chemin_fichier": str(SCANS / "niveau3.png")})
    ok("o. graphe 1 sur niveau3.png : la lecture continue vers le routeur",
       etat["chemin"][:2] == ["lire", "routeur"] and not etat.get("erreur"), etat["chemin"])


def main():
    # Sortie forcée en UTF-8 : redirigée vers un fichier, Windows utiliserait un encodage
    # qui ne connaît pas « → » et le test c échouerait pour une simple question d'affichage.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    for test in [test_a, test_b, test_c, test_d, test_e, test_f, test_g, test_h, test_i, test_j, test_k,
                 test_l, test_m, test_n, test_o]:
        try:
            test()
        except Exception as erreur:
            ok(f"{test.__name__} : exception inattendue", False, f"{type(erreur).__name__} : {erreur}")
        finally:
            restaurer()
    print()
    print(f"{sum(resultats)}/{len(resultats)} vérifications réussies.")
    # Code de sortie 1 dès qu'une vérification échoue : un script qui enchaîne les tests le voit.
    return 0 if all(resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
