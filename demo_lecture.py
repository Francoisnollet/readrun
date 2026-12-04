"""Démonstration de la lecture des fichiers.

Utilisation :
    python demo_lecture.py            -> lit tous les fichiers de exemples/ et exemples/images/
    python demo_lecture.py <chemin>   -> lit ce fichier
"""

import difflib
import sys
from pathlib import Path

from lecture import lire_chemin, texte_du_profil

# Nombre de caractères montrés par bloc de texte : on n'affiche jamais un gros fichier en entier.
APERCU = 150

DOSSIER_EXEMPLES = Path(__file__).parent / "exemples"
DOSSIER_IMAGES = DOSSIER_EXEMPLES / "images"
FICHIER_VERITE = DOSSIER_IMAGES / "scan_texte_verite.txt"

# Fichiers dont le texte lu est comparé au texte de référence.
FICHIERS_COMPARES = {"scan_propre.png", "scan_degrade.png", "scan_pdf.pdf"}


def normaliser(texte):
    """Ramène espaces et retours à la ligne à un seul espace, pour une comparaison juste."""
    return " ".join(texte.split())


def ecart_de_lecture(verite, lu):
    """Pourcentage de différence entre le texte de référence et le texte lu."""
    ratio = difflib.SequenceMatcher(None, normaliser(verite), normaliser(lu)).ratio()
    return 100 * (1 - ratio)


def texte_lu(document):
    """Tout le texte lu d'un document (blocs texte et texte des images)."""
    morceaux = []
    for bloc in document.blocs:
        if bloc.type == "texte":
            morceaux.append(bloc.contenu)
        elif bloc.type == "image":
            morceaux.append(bloc.texte_lu)
    return "\n".join(morceaux)


def afficher_bloc(bloc):
    """Affiche le type, l'origine et un aperçu d'un bloc."""
    if bloc.type == "texte":
        apercu = bloc.contenu[:APERCU].replace("\n", " ")
        print(f"  [texte] {bloc.source} : {apercu}")
    elif bloc.type == "image":
        apercu = bloc.texte_lu[:APERCU].replace("\n", " ")
        confiance = "aucune" if bloc.confiance is None else f"{bloc.confiance:.0f} %"
        print(f"  [image] {bloc.nom} | confiance : {confiance} | texte lu : {apercu or '(aucun)'}")
    else:
        print(f"  [tableau] {bloc.nom}")
        for ligne in texte_du_profil(bloc).splitlines():
            print(f"    {ligne}")


def afficher_document(chemin):
    """Lit un fichier et affiche son résumé ; une erreur de lecture est affichée sans trace."""
    chemin = Path(chemin)
    print(f"=== {chemin.name}")
    try:
        document = lire_chemin(chemin)
    except ValueError as erreur:
        print(f"Erreur : {erreur}")
        print()
        return
    print(f"Nom : {document.nom} | type : {document.type_fichier} | blocs : {len(document.blocs)}")
    print(f"Avertissements : {document.avertissements or 'aucun'}")
    for bloc in document.blocs:
        afficher_bloc(bloc)
    if chemin.name in FICHIERS_COMPARES and FICHIER_VERITE.is_file():
        verite = FICHIER_VERITE.read_text(encoding="utf-8")
        print(f"  écart de lecture : {ecart_de_lecture(verite, texte_lu(document)):.1f} %")
    print()


def fichiers_du_dossier(dossier):
    """Liste triée des fichiers d'un dossier (vide si le dossier n'existe pas)."""
    if not dossier.is_dir():
        return []
    return sorted(f for f in dossier.iterdir() if f.is_file())


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    if len(sys.argv) > 1:
        chemins = [Path(sys.argv[1])]
    else:
        chemins = fichiers_du_dossier(DOSSIER_EXEMPLES) + fichiers_du_dossier(DOSSIER_IMAGES)
        if not chemins:
            print("Aucun fichier dans exemples/ : lance d'abord creer_exemples.py")
    for chemin in chemins:
        afficher_document(chemin)


if __name__ == "__main__":
    main()
