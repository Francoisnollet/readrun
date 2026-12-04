"""Lecture du texte des images et des pages PDF scannées, avec Tesseract.

Aucun LLM ici : Tesseract lit le texte, le code calcule la confiance.
"""

import re

from PIL import Image

from config import DPI_OCR, LANGUES_OCR, SEUIL_CONFIANCE_OCR, configurer_tesseract

# Tesseract lit mal les petits caractères : on agrandit les images étroites.
LARGEUR_MINIMALE = 1000

MESSAGE_INTROUVABLE = "Tesseract introuvable : installe-le ou renseigne TESSERACT_CMD dans .env."


def preparer_image(image):
    """Prétraitement léger : fond blanc sous la transparence, niveaux de gris, agrandissement."""
    # Une image transparente convertie directement en gris donne souvent un fond noir.
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        fond = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(fond, image)
    image = image.convert("L")
    if image.width < LARGEUR_MINIMALE:
        image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
    return image


def confiance_moyenne(donnees):
    """Moyenne des confiances des mots reconnus, arrondie ; None si aucun mot."""
    # Tesseract met -1 pour les zones qui ne sont pas des mots : on les ignore.
    confiances = [
        float(conf)
        for conf, mot in zip(donnees["conf"], donnees["text"])
        if str(mot).strip() and float(conf) >= 0
    ]
    if not confiances:
        return None
    return round(sum(confiances) / len(confiances))


def mots_reconnus(donnees):
    """Liste (mot, confiance) des vrais mots : au moins une lettre ou un chiffre.

    Un signe isolé (« | », « - », « . ») n'est pas un mot : il fausserait la mesure.
    """
    return [
        (str(mot).strip(), float(conf))
        for conf, mot in zip(donnees["conf"], donnees["text"])
        if re.search(r"[^\W_]", str(mot)) and float(conf) >= 0
    ]


def part_mots_peu_surs(mots):
    """Part (en %) des mots dont la confiance est inférieure au seuil ; None si aucun mot.

    La moyenne peut rester élevée alors que quelques mots, souvent les chiffres
    et les dates, sont mal lus : cette part rend ces mots visibles.
    """
    if not mots:
        return None
    peu_surs = sum(1 for _, confiance in mots if confiance < SEUIL_CONFIANCE_OCR)
    return round(100 * peu_surs / len(mots), 1)


def lire_image(image):
    """Lit le texte d'une image Pillow. Renvoie (texte, confiance)."""
    texte, confiance, _ = lire_image_detaillee(image)
    return texte, confiance


def lire_image_detaillee(image):
    """Comme lire_image, mais renvoie aussi la liste (mot, confiance) des mots reconnus."""
    import pytesseract

    configurer_tesseract()
    image = preparer_image(image)
    try:
        texte = pytesseract.image_to_string(image, lang=LANGUES_OCR)
        donnees = pytesseract.image_to_data(image, lang=LANGUES_OCR, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError:
        raise ValueError(MESSAGE_INTROUVABLE)
    except pytesseract.TesseractError as erreur:
        # Cas typique : langue "fra" non installée.
        raise ValueError(f"Erreur de Tesseract : {erreur.message}")
    return texte.strip(), confiance_moyenne(donnees), mots_reconnus(donnees)


def rendre_page_pdf(octets, numero):
    """Rend la page numéro `numero` (à partir de 1) d'un PDF en image Pillow, à DPI_OCR."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(octets)
    try:
        # Un PDF est mesuré en points (72 par pouce) : l'échelle donne la résolution voulue.
        page = pdf[numero - 1]
        image = page.render(scale=DPI_OCR / 72).to_pil()
    finally:
        pdf.close()
    return image
