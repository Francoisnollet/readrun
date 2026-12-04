"""Crée exemples/images/ : images et PDF scannés générés par le code, pour tester l'OCR."""

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DOSSIER = Path(__file__).parent / "exemples" / "images"

# Texte de référence : on le compare ensuite à ce que Tesseract a lu.
LIGNES = [
    "Le comité s'est réuni le 12 mars à Lyon.",
    "Le budget prévu est de 4 500 euros.",
    "Une réduction de 10 % a été votée.",
    "La prochaine séance aura lieu à 18 h 30.",
]
TAILLE_POLICE = 36


def charger_police():
    """Police TrueType Arial si elle existe, sinon la police par défaut de Pillow."""
    try:
        return ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", TAILLE_POLICE)
    except OSError:
        return ImageFont.load_default(size=TAILLE_POLICE)


def image_du_texte():
    """Dessine le texte de référence en noir sur fond blanc."""
    police = charger_police()
    largeur, hauteur_ligne, marge = 1400, 60, 50
    image = Image.new("RGB", (largeur, marge * 2 + hauteur_ligne * len(LIGNES)), "white")
    dessin = ImageDraw.Draw(image)
    for i, ligne in enumerate(LIGNES):
        dessin.text((marge, marge + i * hauteur_ligne), ligne, fill="black", font=police)
    return image


def degrader(image):
    """Simule un mauvais scan : légère rotation, léger flou et bruit gris."""
    image = image.rotate(2, expand=True, fillcolor="white", resample=Image.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(1))
    # Graine fixe : le même fichier est produit à chaque exécution.
    hasard = random.Random(42)
    pixels = image.load()
    nb_points = image.width * image.height // 50
    for _ in range(nb_points):
        x, y = hasard.randrange(image.width), hasard.randrange(image.height)
        gris = hasard.randint(90, 200)
        pixels[x, y] = (gris, gris, gris)
    return image


def creer_pdf_mixte(chemin_image):
    """PDF de 2 pages : page 1 avec du vrai texte, page 2 avec seulement l'image du scan."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(DOSSIER / "mixte.pdf"), pagesize=A4)
    largeur_page, hauteur_page = A4
    y = hauteur_page - 72
    for phrase in ["Compte rendu de la réunion.", "La page suivante est un scan joint au dossier."]:
        pdf.drawString(72, y, phrase)
        y -= 20
    pdf.showPage()
    # Page 2 : l'image seule, sans aucun texte PDF.
    largeur_image = largeur_page - 144
    pdf.drawImage(str(chemin_image), 72, hauteur_page - 72 - 250, width=largeur_image, height=250,
                  preserveAspectRatio=True, anchor="nw")
    pdf.showPage()
    pdf.save()


def creer_cercle():
    """Image sans aucun texte : l'OCR ne doit rien inventer."""
    image = Image.new("RGB", (600, 600), "white")
    ImageDraw.Draw(image).ellipse((100, 100, 500, 500), fill=(215, 31, 39))
    image.save(DOSSIER / "cercle_rouge.png")


def main():
    DOSSIER.mkdir(parents=True, exist_ok=True)
    (DOSSIER / "scan_texte_verite.txt").write_text("\n".join(LIGNES) + "\n", encoding="utf-8")

    propre = image_du_texte()
    propre.save(DOSSIER / "scan_propre.png")
    degrader(propre).save(DOSSIER / "scan_degrade.png")
    # Un PDF fait d'une image : aucun texte à extraire, comme un vrai scan.
    propre.save(DOSSIER / "scan_pdf.pdf", "PDF", resolution=150)
    creer_pdf_mixte(DOSSIER / "scan_propre.png")
    creer_cercle()

    noms = sorted(f.name for f in DOSSIER.iterdir())
    print(f"Dossier exemples/images/ : {len(noms)} fichiers créés")
    for nom in noms:
        print(f"  {nom}")


if __name__ == "__main__":
    main()
