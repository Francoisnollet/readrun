"""Mesure de la lecture OCR sur les scans du jeu de test (aucun LLM, aucun seuil appliqué).

Pour niveau0.png à niveau4.png et chaque page de scans_3p.pdf : confiance moyenne,
part des mots de confiance < 60, nombre de mots, écart de lecture par rapport au
texte de référence. Pour niveau3.png : les 10 mots les moins confiants.

Utilisation :
    .venv\\Scripts\\python.exe demo_ocr_confiance.py
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

# Même calcul d'écart que evaluer.py (qui importe ces deux fonctions de demo_lecture.py).
from demo_lecture import ecart_de_lecture, texte_lu
from lecture import lire_chemin
from ocr import lire_image_detaillee

SCANS = Path(__file__).parent / "jeu_test" / "scans"
NB_NIVEAUX = 5  # niveau0 à niveau4
COLONNES = ["fichier", "confiance moyenne", "mots < 60", "nb de mots", "écart de lecture"]


def nombre(valeur, unite=""):
    """Valeur affichable ; « — » si elle est absente (aucun mot reconnu)."""
    return "—" if valeur is None else f"{valeur:g}{unite}"


def ligne_image(niveau, verite):
    """Mesures d'une image niveauN.png, lue par lecture.py comme le fait l'application."""
    nom = f"niveau{niveau}.png"
    document = lire_chemin(SCANS / nom)
    bloc = document.blocs[0]
    ecart = ecart_de_lecture(verite, texte_lu(document))
    return [nom, nombre(bloc.confiance), nombre(bloc.part_mots_peu_surs, " %"), nombre(bloc.nb_mots),
            f"{ecart:.1f} %"]


def lignes_pdf():
    """Mesures de chaque page de scans_3p.pdf (pages lues par OCR)."""
    verites = json.loads((SCANS / "verite_pdf.json").read_text(encoding="utf-8"))
    document = lire_chemin(SCANS / "scans_3p.pdf")
    blocs = {bloc.source: bloc for bloc in document.blocs if bloc.type == "texte"}
    lignes = []
    for numero, verite in enumerate(verites, start=1):
        bloc = blocs.get(f"page {numero} (OCR)")
        if bloc is None:
            lignes.append([f"scans_3p.pdf page {numero}", "page non lue", "—", "—", "—"])
            continue
        lignes.append([f"scans_3p.pdf page {numero}", nombre(bloc.confiance), nombre(bloc.part_mots_peu_surs, " %"),
                       nombre(bloc.nb_mots), f"{ecart_de_lecture(verite, bloc.contenu):.1f} %"])
    return lignes


def afficher_tableau(lignes):
    largeurs = [max(len(str(l[i])) for l in [COLONNES] + lignes) for i in range(len(COLONNES))]
    print(" | ".join(c.ljust(l) for c, l in zip(COLONNES, largeurs)))
    print("-+-".join("-" * l for l in largeurs))
    for ligne in lignes:
        print(" | ".join(str(c).ljust(l) for c, l in zip(ligne, largeurs)))


def mots_les_moins_surs(nom, nombre_mots=10):
    """Les mots les moins confiants d'une image (lus avec le même OCR que lecture.py)."""
    image = ImageOps.exif_transpose(Image.open(SCANS / nom))
    _, _, mots = lire_image_detaillee(image)
    return sorted(mots, key=lambda m: m[1])[:nombre_mots]


def main():
    sys.stdout.reconfigure(errors="replace")
    verite = (SCANS / "verite.txt").read_text(encoding="utf-8")
    lignes = [ligne_image(niveau, verite) for niveau in range(NB_NIVEAUX)] + lignes_pdf()
    print("Lecture OCR des scans du jeu de test (aucun seuil appliqué)")
    print()
    afficher_tableau(lignes)
    print()
    print("niveau3.png : les 10 mots les moins confiants")
    for mot, confiance in mots_les_moins_surs("niveau3.png"):
        print(f"  {confiance:5.1f}  « {mot} »")


if __name__ == "__main__":
    main()
