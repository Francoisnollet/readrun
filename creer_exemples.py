"""Crée le dossier exemples/ avec 5 petits fichiers de test générés par le code."""

import datetime
from pathlib import Path

DOSSIER = Path(__file__).parent / "exemples"


def creer_txt():
    """Texte avec accents ; le dernier paragraphe finit par une phrase coupée (manque à détecter)."""
    texte = (
        "La réunion du comité s'est tenue à Lyon le 12 mars. Les élèves ont présenté leurs projets.\n"
        "\n"
        "Le budget prévu était de 4 500 euros. Après débat, une réduction de 10 % a été votée.\n"
        "\n"
        "Pour finir, une anecdote amusante a détendu l'atmosphère. Le chat dort sur le"
    )
    (DOSSIER / "exemple.txt").write_text(texte, encoding="utf-8")


def creer_docx():
    """2 paragraphes, un tableau 3 x 3, puis 1 paragraphe : l'ordre doit être conservé."""
    from docx import Document

    doc = Document()
    doc.add_paragraph("Rapport trimestriel de l'équipe logistique.")
    doc.add_paragraph("Le tableau ci-dessous récapitule les livraisons par entrepôt.")
    tableau = doc.add_table(rows=3, cols=3)
    contenu = [
        ["Entrepôt", "Livraisons", "Retards"],
        ["Nantes", "120", "4"],
        ["Créteil", "95", "7"],
    ]
    for i, rangee in enumerate(contenu):
        for j, valeur in enumerate(rangee):
            tableau.cell(i, j).text = valeur
    doc.add_paragraph("Les retards ont diminué par rapport au trimestre précédent.")
    doc.save(DOSSIER / "exemple.docx")


def creer_pdf():
    """PDF de 2 pages avec du vrai texte (lisible sans OCR)."""
    from reportlab.pdfgen import canvas

    pages = [
        [
            "Guide d'accueil des nouveaux arrivants.",
            "Les bureaux ouvrent à 8 h 30 et ferment à 18 h.",
            "Le badge est remis le premier jour par l'accueil.",
        ],
        [
            "Consignes de sécurité.",
            "En cas d'alarme, rejoindre le point de rassemblement.",
            "Les extincteurs sont situés près de chaque escalier.",
        ],
    ]
    pdf = canvas.Canvas(str(DOSSIER / "exemple.pdf"))
    for phrases in pages:
        y = 800
        for phrase in phrases:
            pdf.drawString(72, y, phrase)
            y -= 20
        pdf.showPage()
    pdf.save()


def creer_csv():
    """CSV séparé par ';' : 6 lignes de données, des cellules vides et une ligne en double.

    "Montant" utilise le format français (doit devenir décimal) ;
    "Référence" mélange codes et nombres (doit rester du texte).
    """
    lignes = [
        "Nom;Ville;Âge;Inscrit;Montant;Référence",
        "Élodie;Besançon;34;oui;12,5;A12",
        "Jérôme;Orléans;;non;1 200;1,5",
        "Agnès;Nîmes;27;oui;8,75;B7",
        "François;Sète;45;oui;300;C3",
        "Agnès;Nîmes;27;oui;45,2;1,5",
        "Hélène;Gérardmer;52;non;;D9",
    ]
    (DOSSIER / "exemple.csv").write_text("\n".join(lignes) + "\n", encoding="utf-8")


def creer_xlsx():
    """Classeur de 2 feuilles ; la seconde a une colonne de dates."""
    from openpyxl import Workbook

    classeur = Workbook()
    produits = classeur.active
    produits.title = "Produits"
    produits.append(["Produit", "Prix", "Stock"])
    produits.append(["Stylo", 1.5, 200])
    produits.append(["Cahier", 3.2, 80])
    produits.append(["Règle", 0.9, 150])

    commandes = classeur.create_sheet("Commandes")
    commandes.append(["Date", "Client", "Montant"])
    commandes.append([datetime.date(2024, 1, 15), "Durand", 45.0])
    commandes.append([datetime.date(2024, 2, 3), "Lefèvre", 120.5])
    commandes.append([datetime.date(2024, 2, 28), "Moreau", 18.75])
    classeur.save(DOSSIER / "exemple.xlsx")


def main():
    DOSSIER.mkdir(exist_ok=True)
    for creer in (creer_txt, creer_docx, creer_pdf, creer_csv, creer_xlsx):
        creer()
    noms = sorted(f.name for f in DOSSIER.iterdir())
    print(f"Dossier {DOSSIER.name}/ : {len(noms)} fichiers créés")
    for nom in noms:
        print(f"  {nom}")


if __name__ == "__main__":
    main()
