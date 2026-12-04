"""Démonstration de l'export.

Partie 1 : tests sans LLM (formats, éléments, allers-retours, cas limites, sécurité).
Partie 2 : rapport complet avec les vrais graphes, exporté dans tous les formats.

Utilisation :
    .venv\\Scripts\\python.exe demo_export.py --sans-llm   -> Partie 1 seulement (aucun appel au LLM)
    .venv\\Scripts\\python.exe demo_export.py              -> Parties 1 et 2 (appelle le LLM)
"""

import io
import json
import sys
import zipfile
from pathlib import Path

from agent_corriger import CorrectionBloc, filtrer_corrections
from agent_verifier import normaliser_espaces
from demo_graphes import executer
from export import elements_export, exporter, formats_disponibles, vers_pdf, vers_xlsx
from lecture import creer_bloc_tableau, lire_chemin, lire_fichier
from modele import BlocImage, BlocTexte, Document

RACINE = Path(__file__).parent
EXEMPLES = RACINE / "exemples"
DOSSIER_EXPORTS = RACINE / "exports"


def ok(libelle, condition):
    """assert avec affichage."""
    assert condition, libelle
    print(f"OK  {libelle}")


def doc_texte(*paragraphes, nom="test.txt"):
    blocs = [BlocTexte(contenu=p, source=f"paragraphe {i}") for i, p in enumerate(paragraphes, start=1)]
    return Document(nom=nom, type_fichier="texte", blocs=blocs)


def doc_tableaux(*tableaux, nom="tableaux.xlsx"):
    return Document(nom=nom, type_fichier="xlsx", blocs=list(tableaux))


def relire(etat, format, nom="relu"):
    """Exporte sans rapport puis relit le fichier avec lecture.py."""
    _, octets, _ = exporter(etat, format, inclure_rapport=False)
    return lire_fichier(f"{nom}.{format}", octets)


def en_texte(lignes):
    return [["" if v is None else str(v) for v in ligne] for ligne in lignes]


def textes_relus(document):
    return normaliser_espaces(" ".join(b.contenu for b in document.blocs if b.type == "texte"))


def paragraphes(etat):
    return [e["texte"] for e in elements_export(etat, inclure_rapport=False) if e["type"] == "paragraphe"]


def titres(elements):
    return [e["texte"] for e in elements if e["type"] == "titre"]


# ---------------------------------------------------------------------------
# Partie 1 : sans LLM
# ---------------------------------------------------------------------------


def test_a():
    ok("a. exemple.txt -> md, docx, pdf, json",
       formats_disponibles(lire_chemin(EXEMPLES / "exemple.txt")) == ["md", "docx", "pdf", "json"])
    six = ["md", "docx", "pdf", "json", "xlsx", "csv"]
    ok("a. exemple.csv -> les six", formats_disponibles(lire_chemin(EXEMPLES / "exemple.csv")) == six)
    ok("a. exemple.docx (texte et tableau) -> les six", formats_disponibles(lire_chemin(EXEMPLES / "exemple.docx")) == six)


def test_b():
    document = doc_texte("Contexte.", "Ils sont arrivé hier.", "Fin.")
    structure = {"sections": [{"titre": "Début", "blocs": ["B1", "B2"]}, {"titre": "Conclusion", "blocs": ["B3"]}],
                 "notes": []}
    elements = elements_export({"document": document, "structure": structure})
    ok("b. structure : titres de parties dans l'ordre", titres(elements) == ["test.txt", "Début", "Conclusion"])

    travail = doc_texte("Contexte.", "Ils sont arrivés hier.", "Fin.")
    ok("b. document_travail présent : texte exporté corrigé (« arrivés »)",
       "Ils sont arrivés hier." in paragraphes({"document": document, "document_travail": travail}))

    double = doc_texte("La reunion a eu lieu. Ils sont arrivé hier.")
    _, modifications, _ = filtrer_corrections(
        [CorrectionBloc(bloc="B1", texte_corrige="La réunion a eu lieu. Ils sont arrivés hier.")], double)
    lignes = [e["texte"] for e in elements_export({"document": double, "modifications": modifications,
                                                    "ids_valides": ["M1"]}) if e.get("rapport")]
    print(f"    {lignes}")
    ok("b. modification validée « appliquée », l'autre « non appliquée »",
       any(l.startswith("M1") and l.endswith(": appliquée") for l in lignes)
       and any(l.startswith("M2") and l.endswith(": non appliquée") for l in lignes))
    lignes = [e["texte"] for e in elements_export({"document": double, "modifications": modifications}) if e.get("rapport")]
    ok("b. sans ids_valides : « en attente de validation »",
       all(l.endswith("en attente de validation") for l in lignes if l.startswith(("M1", "M2"))))
    ok("b. sections vides omises (seules Rapport et Modifications)", titres(
        [e for e in elements_export({"document": double, "modifications": modifications}) if e.get("rapport")])
       == ["Rapport", "Modifications"])
    ok("b. aucun résultat : pas de section Rapport", "Rapport" not in titres(elements_export({"document": double})))


def test_c():
    etat_docx = {"document": lire_chemin(EXEMPLES / "exemple.docx")}
    etat_txt = {"document": lire_chemin(EXEMPLES / "exemple.txt")}
    etat_csv = {"document": lire_chemin(EXEMPLES / "exemple.csv")}

    relu = relire(etat_docx, "docx")
    relus = [b.contenu for b in relu.blocs if b.type == "texte"]
    ok("c. docx : mêmes paragraphes", all(p in relus for p in paragraphes(etat_docx)))
    origine = [b for b in etat_docx["document"].blocs if b.type == "tableau"]
    retour = [b for b in relu.blocs if b.type == "tableau"]
    ok("c. docx : mêmes tableaux (colonnes, nombre de lignes)",
       [(t.colonnes, len(t.lignes)) for t in origine] == [(t.colonnes, len(t.lignes)) for t in retour])

    for etat, nom in ((etat_txt, "exemple.txt"), (etat_docx, "exemple.docx")):
        texte = textes_relus(relire(etat, "pdf"))
        ok(f"c. pdf ({nom}) : chaque paragraphe retrouvé",
           all(normaliser_espaces(p) in texte for p in paragraphes(etat)))

    tableau = etat_csv["document"].blocs[0]
    for format in ("xlsx", "csv"):
        relu = relire(etat_csv, format)
        retour = relu.blocs[0]
        ok(f"c. {format} : mêmes données de tableau (en texte)",
           retour.colonnes == tableau.colonnes and en_texte(retour.lignes) == en_texte(tableau.lignes))
    relu = relire(etat_docx, "xlsx")
    retour = [b for b in relu.blocs if b.type == "tableau" and b.nom == "tableau 1"][0]
    ok("c. xlsx (exemple.docx) : le tableau Word est retrouvé",
       en_texte(retour.lignes) == en_texte(origine[0].lignes))

    travail = doc_texte("Ils sont arrivés hier.", nom="fautes.txt")
    etat = {"document": doc_texte("Ils sont arrivé hier.", nom="fautes.txt"), "document_travail": travail}
    _, octets, _ = exporter(etat, "json")
    ok("c. json : Document.model_validate redonne le document de travail",
       Document.model_validate(json.loads(octets)["document"]).model_dump() == travail.model_dump())

    _, octets, _ = exporter(etat_docx, "md")
    markdown = octets.decode("utf-8")
    ok("c. markdown : titres et paragraphes présents",
       "# exemple.docx" in markdown and all(p in markdown for p in paragraphes(etat_docx)))


def test_d():
    lignes = [[f"L{i:03d}", i] for i in range(500)]
    etat = {"document": doc_tableaux(creer_bloc_tableau("grand", ["code", "n"], lignes))}
    phrase = "… 300 ligne(s) de plus, disponibles dans l'export XLSX ou CSV"

    markdown = exporter(etat, "md")[1].decode("utf-8")
    nb = sum(1 for ligne in markdown.splitlines() if ligne.startswith("| L"))
    ok("d. md : 200 lignes et la phrase du reste", nb == 200 and phrase in markdown)

    from docx import Document as DocumentWord
    word = DocumentWord(io.BytesIO(exporter(etat, "docx")[1]))
    ok("d. docx : 200 lignes (+ en-tête) et la phrase du reste",
       len(word.tables[0].rows) == 201 and any(p.text == phrase for p in word.paragraphs))

    texte = textes_relus(relire(etat, "pdf"))
    ok("d. pdf : L199 présent, L200 absent, phrase du reste",
       "L199" in texte and "L200" not in texte and normaliser_espaces(phrase) in texte)

    for format in ("xlsx", "csv"):
        ok(f"d. {format} : 500 lignes", len(relire(etat, format).blocs[0].lignes) == 500)
    donnees = json.loads(exporter(etat, "json")[1])
    ok("d. json : 500 lignes", len(donnees["document"]["blocs"][0]["lignes"]) == 500)


def test_e():
    texte = "Tom & Jerry <b>gras</b> | œuvre l’été à Noël"
    titre = "Partie & <spéciale> | cœur’s"
    document = Document(nom="spécial.txt", type_fichier="texte", blocs=[
        BlocTexte(contenu=texte, source="paragraphe 1"),
        creer_bloc_tableau("spécial", ["Col & <x>"], [["a|b & <c> œ’é"]]),
    ])
    etat = {"document": document, "structure": {"sections": [{"titre": titre, "blocs": ["B1", "B2"]}], "notes": []}}
    for format in formats_disponibles(document):
        exporter(etat, format)
    ok("e. caractères spéciaux : aucun plantage dans les six formats", True)
    relus = [b.contenu for b in relire(etat, "docx").blocs if b.type == "texte"]
    ok("e. docx : paragraphe et titre retrouvés", texte in relus and titre in relus)
    texte_pdf = textes_relus(relire(etat, "pdf"))
    print(f"    pdf relu : {texte_pdf[:120]}")
    ok("e. pdf : paragraphe, titre et cellule retrouvés",
       texte in texte_pdf and titre in texte_pdf and "a|b & <c> œ’é" in texte_pdf)


def test_f():
    document = lire_chemin(EXEMPLES / "images" / "scan_propre.png")
    etat = {"document": document}
    from docx import Document as DocumentWord
    word = DocumentWord(io.BytesIO(exporter(etat, "docx")[1]))
    ok("f. docx : contient une image", len(word.inline_shapes) == 1)
    elements = elements_export(etat)
    sans_image = [{**e, "octets": None} if e["type"] == "image" else e for e in elements]
    avec, sans = len(vers_pdf(elements)), len(vers_pdf(sans_image))
    print(f"    pdf : {avec} octets avec l'image, {sans} sans")
    ok("f. pdf : plus gros avec l'image", avec > sans)
    markdown = exporter(etat, "md")[1].decode("utf-8")
    premiere_ligne = document.blocs[0].texte_lu.splitlines()[0]
    ok("f. markdown : nom et texte lu", "*scan_propre.png*" in markdown and f"> {premiere_ligne}" in markdown)


def test_g_h():
    from openpyxl import load_workbook
    document = doc_tableaux(
        creer_bloc_tableau("Un nom de tableau vraiment beaucoup trop long pour Excel", ["a"], [[1]]),
        creer_bloc_tableau("ventes/2024", ["a"], [[2]]),
        creer_bloc_tableau("Feuille", ["a"], [[3]]),
        creer_bloc_tableau("Feuille", ["a"], [[4]]),
    )
    noms = load_workbook(io.BytesIO(vers_xlsx(elements_export({"document": document})))).sheetnames
    print(f"    feuilles : {noms}")
    ok("g. noms de feuilles valides (31 car. max, sans / ) et distincts",
       all(len(n) <= 31 and "/" not in n for n in noms) and len({n.lower() for n in noms}) == len(noms))

    deux = doc_tableaux(creer_bloc_tableau("A", ["x"], [[1]]), creer_bloc_tableau("B", ["x"], [[2]]))
    nom, octets, mime = exporter({"document": deux}, "csv")
    noms_zip = zipfile.ZipFile(io.BytesIO(octets)).namelist()
    print(f"    {nom} ({mime}) : {noms_zip}")
    ok("h. deux tableaux -> ZIP de deux CSV", nom.endswith(".zip") and len(noms_zip) == 2)
    nom, octets, _ = exporter({"document": lire_chemin(EXEMPLES / "exemple.csv")}, "csv")
    ok("h. un tableau -> un CSV", nom == "exemple_readrun.csv" and not octets.startswith(b"PK"))


def test_i_j():
    try:
        exporter({"document": lire_chemin(EXEMPLES / "exemple.txt")}, "csv")
        ok("i. format indisponible -> ValueError", False)
    except ValueError as erreur:
        print(f"    {erreur}")
        ok("i. format indisponible -> ValueError", True)

    from openpyxl import load_workbook
    etat = {"document": doc_tableaux(creer_bloc_tableau("formules", ["formule", "nombre"], [["=1+1", -5], ["@cmd", 3]]))}
    texte_csv = exporter(etat, "csv")[1].decode("utf-8-sig")
    print(f"    csv : {texte_csv.splitlines()}")
    ok("j. csv : « =1+1 » écrit « '=1+1 », « -5 » reste un nombre",
       "'=1+1;-5" in texte_csv and "'@cmd;3" in texte_csv)
    feuille = load_workbook(io.BytesIO(exporter(etat, "xlsx")[1]))["formules"]
    ok("j. xlsx : « '=1+1 » en texte, -5 en nombre",
       feuille["A2"].value == "'=1+1" and feuille["A2"].data_type == "s"
       and feuille["B2"].value == -5 and feuille["B2"].data_type == "n")


def test_k_l():
    # k. Un document avec image s'exporte en JSON et se relit (les octets, exclus, ne sont pas exigés).
    image = BlocImage(nom="photo.png", texte_lu="Texte lu", confiance=90.0, source="image", octets=b"\x89PNG")
    document = Document(nom="photo.png", type_fichier="image", blocs=[image])
    _, octets, _ = exporter({"document": document}, "json")
    relu = Document.model_validate(json.loads(octets)["document"])
    ok("k. json avec image : relu par Document.model_validate (octets vides)",
       relu.blocs[0].texte_lu == "Texte lu" and relu.blocs[0].octets == b"")

    # l. Tableau d'UNE colonne avec une virgule dans une valeur : relu identique.
    etat = {"document": doc_tableaux(creer_bloc_tableau("villes", ["Ville"], [["Paris, France"], ["Lyon"]]), nom="villes.csv")}
    texte_csv = exporter(etat, "csv")[1].decode("utf-8-sig")
    print(f"    csv : {texte_csv.splitlines()}")
    relu = relire(etat, "csv").blocs[0]
    ok("l. csv d'une colonne : « Paris, France » relu identique",
       relu.colonnes == ["Ville"] and relu.lignes == [["Paris, France"], ["Lyon"]])


def partie_1():
    print("=== Partie 1 : sans LLM")
    test_a()
    test_b()
    test_c()
    test_d()
    test_e()
    test_f()
    test_g_h()
    test_i_j()
    test_k_l()
    print()


# ---------------------------------------------------------------------------
# Partie 2 : avec le LLM
# ---------------------------------------------------------------------------


def partie_2():
    print("=== Partie 2 : avec le LLM")
    DOSSIER_EXPORTS.mkdir(exist_ok=True)
    for relatif in ["defauts/fautes.txt", "longs/rapport.txt", "exemple.csv"]:
        print(f"--- « Génère un rapport complet » sur {relatif}")
        etat, final = executer("Génère un rapport complet", {"chemin_fichier": str(EXEMPLES / relatif)})
        resultat = final or etat
        for format in formats_disponibles(resultat["document"]):
            nom, octets, _ = exporter(resultat, format)
            (DOSSIER_EXPORTS / nom).write_bytes(octets)
            print(f"  exports/{nom} : {len(octets)} octets")
        print()


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    # --sans-llm : seulement la Partie 1. Première ligne : on annonce si le LLM sera appelé.
    sans_llm = "--sans-llm" in sys.argv
    if sans_llm:
        print("Mode : SANS LLM (Partie 1 seulement, aucun appel au LLM)")
    else:
        print("Mode : AVEC LLM (Partie 1 puis Partie 2, qui appelle le LLM Groq)")
    partie_1()
    if not sans_llm:
        partie_2()


if __name__ == "__main__":
    main()
