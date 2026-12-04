"""Vectorisation d'une image ou d'un texte avec CLIP, dans un même espace vectoriel.

Le modèle image (CLIP) et le modèle texte multilingue sont alignés : un texte et
une image qui parlent de la même chose donnent des vecteurs proches.
Aucun seuil ni aucune décision ici : on calcule seulement des vecteurs et des scores.
"""

import io
import os
from functools import lru_cache

from config import MODELE_IMAGE, MODELE_TEXTE, masquer


def charger_modele(nom):
    """Charge un modèle sentence-transformers ; message clair si le téléchargement échoue."""
    from sentence_transformers import SentenceTransformer

    # Le jeton Hugging Face est facultatif : on ne l'utilise que s'il est déjà
    # dans l'environnement (config.py a chargé .env).
    jeton = os.getenv("HF_TOKEN", "").strip() or None
    try:
        return SentenceTransformer(nom, token=jeton)
    except Exception as erreur:
        # masquer() : le message d'erreur ne doit jamais contenir de jeton.
        raise ValueError(
            f"Impossible de charger le modèle {nom} : {masquer(f'{type(erreur).__name__}: {erreur}')}"
        )


# lru_cache : le modèle (plusieurs centaines de Mo) n'est chargé qu'à la
# première utilisation, puis gardé en mémoire pour les appels suivants.
@lru_cache(maxsize=1)
def modele_image():
    """Modèle CLIP qui vectorise les images."""
    return charger_modele(MODELE_IMAGE)


@lru_cache(maxsize=1)
def modele_texte():
    """Modèle texte multilingue, aligné sur l'espace de CLIP."""
    return charger_modele(MODELE_TEXTE)


def vectoriser_texte(texte):
    """Vecteur normalisé d'un texte."""
    if not texte or not texte.strip():
        raise ValueError("Texte vide : rien à vectoriser.")
    vecteur = modele_texte().encode([texte], normalize_embeddings=True)[0]
    return [float(x) for x in vecteur]


def vectoriser_image(image):
    """Vecteur normalisé d'une image Pillow."""
    # CLIP attend une image en couleurs RGB (pas de transparence, pas de gris).
    image = image.convert("RGB")
    vecteur = modele_image().encode([image], normalize_embeddings=True)[0]
    return [float(x) for x in vecteur]


def vectoriser_bloc(bloc):
    """Vecteur d'un bloc du document : texte ou image. Les tableaux ne sont pas vectorisés."""
    if bloc.type == "texte":
        return vectoriser_texte(bloc.contenu)
    if bloc.type == "image":
        from PIL import Image

        return vectoriser_image(Image.open(io.BytesIO(bloc.octets)))
    raise ValueError("tableau : non vectorisé")


def similarite(a, b):
    """Produit scalaire de deux vecteurs.

    Les vecteurs sont normalisés (longueur 1), donc le produit scalaire est la
    similarité cosinus : 1 = même sens, proche de 0 = sans rapport.
    """
    return sum(x * y for x, y in zip(a, b))
