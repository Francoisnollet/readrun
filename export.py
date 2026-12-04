"""Export du résultat : PDF, DOCX, Markdown, XLSX, CSV, JSON.

Ce n'est PAS un nœud du graphe : l'interface l'appelle depuis un bouton.
Tous les exports sont des rendus d'une même liste neutre d'éléments (titres,
paragraphes, tableaux, images), construite à partir du document de travail et
de l'état final. AUCUN appel au LLM : le code met en forme, sans rien inventer.
"""

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from agent_corriger import apercu_modifications
from config import MAX_LIGNES_EXPORT_DOC, POLICES_PDF
from travail import document_de_travail

TYPES_MIME = {
    "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "json": "application/json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "zip": "application/zip",
}

# Séparateur CSV : le point-virgule, relu sans ambiguïté par lecture.py (voir compte rendu).
SEPARATEUR_CSV = ";"

# Caractères interdits dans un nom de feuille Excel.
INTERDITS_FEUILLE = re.compile(r"[\[\]:*?/\\]")

# Caractères de contrôle refusés dans un fichier XML (docx, xlsx).
CONTROLE_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


# ---------------------------------------------------------------------------
# Liste neutre d'éléments (fonction pure)
# ---------------------------------------------------------------------------


def titre(niveau, texte, rapport=False):
    return {"type": "titre", "niveau": niveau, "texte": texte, "rapport": rapport}


def paragraphe(texte, rapport=False):
    return {"type": "paragraphe", "texte": texte, "rapport": rapport}


def element_du_bloc(bloc):
    """Convertit un bloc du modèle interne en élément d'export."""
    if bloc.type == "texte":
        return paragraphe(bloc.contenu)
    if bloc.type == "tableau":
        return {"type": "tableau", "nom": bloc.nom, "colonnes": list(bloc.colonnes),
                "lignes": [list(ligne) for ligne in bloc.lignes], "rapport": False}
    return {"type": "image", "nom": bloc.nom, "texte_lu": bloc.texte_lu, "octets": bloc.octets, "rapport": False}


def elements_document(etat, document):
    """Le document : titre, puis les parties de la structure (ou les blocs dans l'ordre)."""
    elements = [titre(1, document.nom)]
    structure = etat.get("structure")
    if structure and structure.get("sections"):
        for section in structure["sections"]:
            elements.append(titre(2, section["titre"]))
            for bloc_id in section["blocs"]:
                index = int(bloc_id[1:]) - 1
                if 0 <= index < len(document.blocs):
                    elements.append(element_du_bloc(document.blocs[index]))
    else:
        elements.extend(element_du_bloc(bloc) for bloc in document.blocs)
    return elements


def section_analyse(analyse):
    if not analyse:
        return []
    lignes = [f"Nature : {analyse.get('nature', '')}", f"Sujet : {analyse.get('sujet', '')}"]
    if analyse.get("idees_principales"):
        lignes.append("Idées principales :")
        lignes.extend(f"• {idee}" for idee in analyse["idees_principales"])
    lignes.extend(f"Remarque : {r}" for r in analyse.get("remarques", []))
    return lignes


def section_problemes(problemes):
    if problemes is None:
        return []
    if not problemes:
        return ["Aucun problème signalé."]
    lignes = []
    for p in problemes:
        ligne = f"{p['id']} [{p['categorie']}] {p['bloc']} « {p['extrait']} » : {p['explication']}"
        if p.get("question"):
            ligne += f" Question : {p['question']}"
        if p.get("ocr"):
            ligne += " (OCR)"
        lignes.append(ligne)
    return lignes


def section_modifications(modifications, ids_valides):
    if modifications is None:
        return []
    if not modifications:
        return ["Aucune modification proposée."]
    lignes = []
    for m, apercu in zip(modifications, apercu_modifications(modifications).splitlines()):
        if ids_valides is None:
            statut = "en attente de validation"
        else:
            statut = "appliquée" if m["id"] in ids_valides else "non appliquée"
        lignes.append(f"{apercu} : {statut}")
    return lignes


def section_synthese(synthese):
    if not synthese:
        return []
    lignes = []
    if synthese.get("resume"):
        lignes.append(synthese["resume"])
    for point in synthese.get("points_cles", []):
        lignes.append(f"• {point['texte']} ({point['bloc']} : « {point['extrait']} »)")
    return lignes


def section_notes(etat):
    notes = list(etat.get("notes_verification") or []) + list(etat.get("notes_correction") or [])
    notes += list((etat.get("structure") or {}).get("notes", []))
    notes += list((etat.get("synthese") or {}).get("notes", []))
    return [f"• {note}" for note in notes]


def elements_rapport(etat):
    """La section « Rapport » : seulement les parties qui ont un contenu."""
    sections = [
        ("Analyse", section_analyse(etat.get("analyse"))),
        ("Problèmes signalés (sur le document d'origine)", section_problemes(etat.get("problemes"))),
        ("Modifications", section_modifications(etat.get("modifications"), etat.get("ids_valides"))),
        ("Synthèse", section_synthese(etat.get("synthese"))),
        ("Notes", section_notes(etat)),
    ]
    elements = []
    for nom, lignes in sections:
        if lignes:  # une section sans contenu est omise
            elements.append(titre(2, nom, rapport=True))
            elements.extend(paragraphe(ligne, rapport=True) for ligne in lignes)
    if elements:
        elements.insert(0, titre(1, "Rapport", rapport=True))
    return elements


def elements_export(etat, inclure_rapport=True):
    """Liste neutre des éléments à exporter (fonction pure)."""
    elements = elements_document(etat, document_de_travail(etat))
    if inclure_rapport:
        elements += elements_rapport(etat)
    return elements


def formats_disponibles(document):
    """Formats proposés : XLSX et CSV seulement si le document contient un tableau."""
    formats = ["md", "docx", "pdf", "json"]
    if any(bloc.type == "tableau" for bloc in document.blocs):
        formats += ["xlsx", "csv"]
    return formats


# ---------------------------------------------------------------------------
# Outils communs
# ---------------------------------------------------------------------------


def valeur_texte(valeur):
    """Valeur de cellule affichée en texte (vide pour None)."""
    return "" if valeur is None else str(valeur)


def lignes_limitees(element):
    """Pour les exports de lecture : au plus MAX_LIGNES_EXPORT_DOC lignes. Renvoie (lignes, phrase du reste)."""
    lignes = element["lignes"]
    reste = len(lignes) - MAX_LIGNES_EXPORT_DOC
    if reste <= 0:
        return lignes, None
    return lignes[:MAX_LIGNES_EXPORT_DOC], f"… {reste} ligne(s) de plus, disponibles dans l'export XLSX ou CSV"


def est_nombre(texte):
    try:
        float(texte.replace(",", ".").replace(" ", ""))
        return True
    except ValueError:
        return False


def valeur_sure(valeur):
    """Protège contre l'injection de formule (CSV, XLSX).

    Un texte qui commence par =, +, - ou @ et qui n'est pas un nombre reçoit une
    apostrophe devant : le contenu d'un fichier est une donnée, jamais une formule.
    """
    if isinstance(valeur, str) and valeur[:1] in ("=", "+", "-", "@") and not est_nombre(valeur):
        return "'" + valeur
    return valeur


def nettoyer_xml(texte):
    """Retire les caractères de contrôle que Word et Excel refusent."""
    return CONTROLE_XML.sub("", texte)


def image_png(octets):
    """Image convertie en PNG (format accepté partout). Renvoie (octets_png, largeur_px, hauteur_px)."""
    from PIL import Image

    image = Image.open(io.BytesIO(octets))
    if image.mode not in ("RGB", "RGBA", "L", "LA", "P"):
        image = image.convert("RGB")
    sortie = io.BytesIO()
    image.save(sortie, "PNG")
    return sortie.getvalue(), image.width, image.height


def tableaux(elements):
    return [e for e in elements if e["type"] == "tableau"]


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def cellule_markdown(valeur):
    return valeur_texte(valeur).replace("|", "\\|").replace("\n", " ")


def vers_markdown(elements):
    morceaux = []
    for e in elements:
        if e["type"] == "titre":
            morceaux.append(f"{'#' * e['niveau']} {e['texte']}")
        elif e["type"] == "paragraphe":
            morceaux.append(e["texte"])
        elif e["type"] == "tableau":
            lignes, reste = lignes_limitees(e)
            tableau = [
                "| " + " | ".join(cellule_markdown(c) for c in e["colonnes"]) + " |",
                "| " + " | ".join("---" for _ in e["colonnes"]) + " |",
            ]
            tableau += ["| " + " | ".join(cellule_markdown(v) for v in ligne) + " |" for ligne in lignes]
            morceaux.append("\n".join(tableau))
            if reste:
                morceaux.append(reste)
        else:
            texte = e["texte_lu"] or "(aucun texte lu)"
            citation = "\n".join(f"> {ligne}" for ligne in texte.splitlines())
            morceaux.append(f"*{e['nom']}*\n\n{citation}")
    return ("\n\n".join(morceaux) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------


def vers_docx(elements):
    from docx import Document as DocumentWord
    from docx.shared import Cm, Inches

    word = DocumentWord()
    for e in elements:
        if e["type"] == "titre":
            word.add_heading(nettoyer_xml(e["texte"]), level=min(e["niveau"], 9))
        elif e["type"] == "paragraphe":
            word.add_paragraph(nettoyer_xml(e["texte"]))
        elif e["type"] == "tableau":
            lignes, reste = lignes_limitees(e)
            table = word.add_table(rows=1 + len(lignes), cols=max(len(e["colonnes"]), 1))
            table.style = "Table Grid"
            for j, colonne in enumerate(e["colonnes"]):
                cellule = table.cell(0, j)
                cellule.text = ""
                cellule.paragraphs[0].add_run(nettoyer_xml(str(colonne))).bold = True
            for i, ligne in enumerate(lignes, start=1):
                for j, valeur in enumerate(ligne):
                    table.cell(i, j).text = nettoyer_xml(valeur_texte(valeur))
            if reste:
                word.add_paragraph(reste)
        else:
            if e.get("octets"):
                png, largeur_px, _ = image_png(e["octets"])
                # Largeur réelle (96 points par pouce), plafonnée à 14 cm.
                word.add_picture(io.BytesIO(png), width=min(Inches(largeur_px / 96), Cm(14)))
            word.add_paragraph(nettoyer_xml(f"{e['nom']} : {e['texte_lu'] or '(aucun texte lu)'}"))
    sortie = io.BytesIO()
    word.save(sortie)
    return sortie.getvalue()


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def police_pdf():
    """Enregistre la première police TrueType disponible. Renvoie son nom, ou None."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if "Readrun" in pdfmetrics.getRegisteredFontNames():
        return "Readrun"
    for chemin in POLICES_PDF:
        if Path(chemin).is_file():
            try:
                pdfmetrics.registerFont(TTFont("Readrun", chemin))
                return "Readrun"
            except Exception:
                continue
    return None


def texte_pdf(texte, police_ttf):
    """Texte prêt pour un Paragraph : caractères pris en charge, puis ÉCHAPPÉ (&, <, >)."""
    if not police_ttf:
        # Polices standard du PDF : seuls les caractères Windows-1252 s'affichent.
        texte = texte.encode("cp1252", "replace").decode("cp1252")
    return escape(texte).replace("\n", "<br/>")


def styles_pdf(police):
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    styles = getSampleStyleSheet()
    if police:
        for nom in ("Normal", "Heading1", "Heading2", "Heading3"):
            styles[nom].fontName = police
    cellule = ParagraphStyle("Cellule", parent=styles["Normal"], fontSize=8, leading=10)
    return styles, cellule


def tableau_pdf(e, cellule, police, largeur_utile):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    lignes, reste = lignes_limitees(e)
    # Cellules en Paragraph : le texte revient à la ligne au lieu de déborder.
    donnees = [[Paragraph(texte_pdf(str(c), police), cellule) for c in e["colonnes"]]]
    donnees += [[Paragraph(texte_pdf(valeur_texte(v), police), cellule) for v in ligne] for ligne in lignes]
    nb_colonnes = max(len(e["colonnes"]), 1)
    table = Table(donnees, colWidths=[largeur_utile / nb_colonnes] * nb_colonnes, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#5F99A4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table, reste


def image_pdf(octets, largeur_utile, hauteur_utile):
    from reportlab.platypus import Image as ImagePDF

    png, largeur_px, hauteur_px = image_png(octets)
    largeur, hauteur = largeur_px * 72 / 96, hauteur_px * 72 / 96
    # L'image tient dans la largeur utile (et dans la hauteur, pour ne pas bloquer la mise en page).
    echelle = min(1, largeur_utile / largeur, hauteur_utile / hauteur)
    return ImagePDF(io.BytesIO(png), width=largeur * echelle, height=hauteur * echelle)


def vers_pdf(elements):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    police = police_pdf()
    styles, cellule = styles_pdf(police)
    sortie = io.BytesIO()
    marge = 2 * cm
    pdf = SimpleDocTemplate(sortie, pagesize=A4, leftMargin=marge, rightMargin=marge,
                            topMargin=marge, bottomMargin=marge)
    largeur_utile = A4[0] - 2 * marge
    hauteur_utile = A4[1] - 2 * marge - 1 * cm
    contenu = []
    for e in elements:
        if e["type"] == "titre":
            style = styles["Heading1"] if e["niveau"] == 1 else styles["Heading2"]
            contenu.append(Paragraph(texte_pdf(e["texte"], police), style))
        elif e["type"] == "paragraphe":
            contenu.append(Paragraph(texte_pdf(e["texte"], police), styles["Normal"]))
            contenu.append(Spacer(1, 4))
        elif e["type"] == "tableau":
            table, reste = tableau_pdf(e, cellule, police, largeur_utile)
            contenu.append(table)
            if reste:
                contenu.append(Paragraph(texte_pdf(reste, police), styles["Normal"]))
            contenu.append(Spacer(1, 8))
        else:
            if e.get("octets"):
                contenu.append(image_pdf(e["octets"], largeur_utile, hauteur_utile))
            texte = f"{e['nom']} : {e['texte_lu'] or '(aucun texte lu)'}"
            contenu.append(Paragraph(texte_pdf(texte, police), styles["Normal"]))
    pdf.build(contenu)
    return sortie.getvalue()


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def nom_de_feuille(nom, deja_pris):
    """Nom de feuille valide : 31 caractères au plus, sans caractère interdit, unique."""
    base = INTERDITS_FEUILLE.sub("_", nettoyer_xml(str(nom))).strip("'") or "Feuille"
    candidat = base[:31]
    numero = 2
    while candidat.lower() in deja_pris:
        suffixe = f" ({numero})"
        candidat = base[: 31 - len(suffixe)] + suffixe
        numero += 1
    deja_pris.add(candidat.lower())
    return candidat


def valeur_xlsx(valeur):
    valeur = valeur_sure(valeur)
    return nettoyer_xml(valeur) if isinstance(valeur, str) else valeur


def vers_xlsx(elements):
    from openpyxl import Workbook

    classeur = Workbook()
    classeur.remove(classeur.active)
    pris = set()
    for e in tableaux(elements):
        feuille = classeur.create_sheet(nom_de_feuille(e["nom"], pris))
        feuille.append([valeur_xlsx(str(c)) for c in e["colonnes"]])
        for ligne in e["lignes"]:  # TOUTES les lignes
            feuille.append([valeur_xlsx(v) for v in ligne])

    textes = []
    rapport = []
    for e in elements:
        cible = rapport if e.get("rapport") else textes
        if e["type"] in ("titre", "paragraphe"):
            cible.append(e["texte"])
        elif e["type"] == "image":
            cible.append(f"{e['nom']} : {e['texte_lu'] or '(aucun texte lu)'}")
    # La feuille « Texte » n'a de sens que s'il y a autre chose que le titre du document.
    if any(e["type"] in ("paragraphe", "image") and not e.get("rapport") for e in elements):
        feuille = classeur.create_sheet(nom_de_feuille("Texte", pris))
        for texte in textes:
            feuille.append([valeur_xlsx(texte)])
    if rapport:
        feuille = classeur.create_sheet(nom_de_feuille("Rapport", pris))
        for texte in rapport:
            feuille.append([valeur_xlsx(texte)])
    if not classeur.sheetnames:
        classeur.create_sheet("Document")
    sortie = io.BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def csv_du_tableau(e):
    """Un tableau en CSV (utf-8-sig pour qu'Excel lise les accents), toutes les lignes.

    Une seule colonne : toutes les valeurs entre guillemets. Sans séparateur dans le
    fichier, le lecteur ne peut pas le deviner et prendrait la virgule de
    « Paris, France » pour un séparateur ; les guillemets protègent la valeur.
    """
    texte = io.StringIO()
    guillemets = csv.QUOTE_ALL if len(e["colonnes"]) == 1 else csv.QUOTE_MINIMAL
    ecrivain = csv.writer(texte, delimiter=SEPARATEUR_CSV, lineterminator="\n", quoting=guillemets)
    ecrivain.writerow([valeur_sure(str(c)) for c in e["colonnes"]])
    for ligne in e["lignes"]:
        ecrivain.writerow([valeur_texte(valeur_sure(v)) for v in ligne])
    return texte.getvalue().encode("utf-8-sig")


def vers_csv(elements):
    """Un seul tableau -> son CSV ; plusieurs -> un ZIP d'un CSV par tableau."""
    liste = tableaux(elements)
    if len(liste) == 1:
        return csv_du_tableau(liste[0])
    sortie = io.BytesIO()
    pris = set()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as archive:
        for e in liste:
            archive.writestr(f"{nom_de_feuille(e['nom'], pris)}.csv", csv_du_tableau(e))
    return sortie.getvalue()


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def vers_json(etat):
    """Document de travail et rapport ; les octets d'image n'y figurent pas (exclus du modèle)."""
    synthese = etat.get("synthese")
    donnees = {
        "document": document_de_travail(etat).model_dump(mode="json"),
        "rapport": {
            "analyse": etat.get("analyse"),
            "problemes": etat.get("problemes"),
            "modifications": etat.get("modifications"),
            "ids_valides": etat.get("ids_valides"),
            "structure": etat.get("structure"),
            "synthese": synthese,
            "notes": {
                "verification": etat.get("notes_verification") or [],
                "correction": etat.get("notes_correction") or [],
            },
        },
    }
    return json.dumps(donnees, ensure_ascii=False, indent=2, default=str).encode("utf-8")


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------


def exporter(etat, format, inclure_rapport=True):
    """Exporte l'état final. Renvoie (nom_fichier, octets, type_mime)."""
    document = document_de_travail(etat)
    disponibles = formats_disponibles(document)
    if format not in disponibles:
        raise ValueError(
            f"Format « {format} » indisponible pour ce document. Formats possibles : {', '.join(disponibles)}."
        )
    elements = elements_export(etat, inclure_rapport)
    extension = format
    if format == "md":
        octets = vers_markdown(elements)
    elif format == "docx":
        octets = vers_docx(elements)
    elif format == "pdf":
        octets = vers_pdf(elements)
    elif format == "xlsx":
        octets = vers_xlsx(elements)
    elif format == "csv":
        octets = vers_csv(elements)
        if len(tableaux(elements)) > 1:
            extension = "zip"
    else:
        octets = vers_json(etat)
    nom_fichier = f"{Path(document.nom).stem}_readrun.{extension}"
    return nom_fichier, octets, TYPES_MIME[extension]
