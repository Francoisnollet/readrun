"""Démonstration de la vectorisation CLIP : images et textes dans le même espace.

Affiche seulement des scores : aucun seuil, aucune décision.
"""

import math
import sys
import time
from pathlib import Path

from PIL import Image

from embeddings import modele_texte, similarite, vectoriser_image, vectoriser_texte

DOSSIER_IMAGES = Path(__file__).parent / "exemples" / "images"
IMAGES = ["cercle_rouge.png", "scan_propre.png"]
TEXTES = [
    "un cercle rouge",
    "a red circle",
    "un chat qui dort",
    "un document scanné avec du texte",
    "un paysage de montagne",
]


def norme(vecteur):
    """Longueur du vecteur : 1 attendu, puisqu'il est normalisé."""
    return math.sqrt(sum(x * x for x in vecteur))


def chronometrer(fonction, argument):
    """Exécute fonction(argument) et renvoie (résultat, durée en secondes)."""
    debut = time.perf_counter()
    resultat = fonction(argument)
    return resultat, time.perf_counter() - debut


def main():
    # Évite un plantage si la console ne sait pas afficher un caractère.
    sys.stdout.reconfigure(errors="replace")
    try:
        images = {nom: Image.open(DOSSIER_IMAGES / nom) for nom in IMAGES}
    except FileNotFoundError:
        print("Images absentes : lance d'abord creer_exemples_images.py")
        return

    try:
        # Premiers appels : ils incluent le chargement (et le téléchargement éventuel) des modèles.
        vecteur_image, duree_image_1 = chronometrer(vectoriser_image, images["cercle_rouge.png"])
        vecteur_texte, duree_texte_1 = chronometrer(vectoriser_texte, TEXTES[0])
    except ValueError as erreur:
        print(f"Erreur : {erreur}")
        return
    # Seconds appels : les modèles sont déjà en mémoire.
    vecteur_image_2, duree_image_2 = chronometrer(vectoriser_image, images["cercle_rouge.png"])
    vecteur_texte_2, duree_texte_2 = chronometrer(vectoriser_texte, TEXTES[0])

    print("=== Vecteurs")
    print(f"Image : dimension {len(vecteur_image)}, norme {norme(vecteur_image):.4f}")
    print(f"Texte : dimension {len(vecteur_texte)}, norme {norme(vecteur_texte):.4f}")
    print(f"max_seq_length du modèle texte : {modele_texte().max_seq_length}")
    print()

    vecteurs_textes = {texte: vectoriser_texte(texte) for texte in TEXTES}
    for nom, image in images.items():
        vecteur = vectoriser_image(image)
        scores = [(similarite(vecteur, vecteurs_textes[t]), t) for t in TEXTES]
        print(f"=== {nom} : similarité avec les textes (du plus proche au moins proche)")
        for score, texte in sorted(scores, reverse=True):
            print(f"  {score:.4f}  {texte}")
        print()

    print("=== Deux langues, même sens")
    score = similarite(vecteurs_textes["un cercle rouge"], vecteurs_textes["a red circle"])
    print(f"« un cercle rouge » / « a red circle » : {score:.4f}")
    print()

    print("=== Reproductibilité")
    print(f"Même image vectorisée deux fois : {'identique' if vecteur_image == vecteur_image_2 else 'DIFFÉRENT'}")
    print(f"Même texte vectorisé deux fois : {'identique' if vecteur_texte == vecteur_texte_2 else 'DIFFÉRENT'}")
    print()

    print("=== Durées")
    print(f"Image : premier appel (chargement) {duree_image_1:.2f} s, second appel {duree_image_2:.2f} s")
    print(f"Texte : premier appel (chargement) {duree_texte_1:.2f} s, second appel {duree_texte_2:.2f} s")


if __name__ == "__main__":
    main()
