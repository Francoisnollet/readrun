"""Contrôles des sorties de LLM par le code : aucun nombre inventé (fonctions pures).

Les nombres écrits en lettres (« trente ») ne sont PAS contrôlés : limite connue.
"""

import re

# Un nombre : soit des milliers séparés par une espace (normale ou insécable) et des
# groupes d'EXACTEMENT 3 chiffres (« 4 500 »), soit des chiffres collés ; puis une
# partie décimale facultative (virgule ou point). « 10 15 » donne donc deux nombres.
MOTIF_NOMBRE = re.compile(
    r"(?<!\d)(\d{1,3}(?:[   ]\d{3}(?!\d))+|\d+)([.,]\d+)?"
)


def normaliser_nombre(entier, decimales):
    """« 4 500 » -> « 4500 », « 12,50 » -> « 12.5 », « 03 » -> « 3 »."""
    entier = re.sub(r"[   ]", "", entier).lstrip("0") or "0"
    decimales = (decimales or "")[1:].rstrip("0")
    # Zéros inutiles retirés : « 03 » (dans une date) et « 3 » sont le même nombre.
    return f"{entier}.{decimales}" if decimales else entier


def nombres_du_texte(texte):
    """Ensemble des nombres du texte, normalisés (sans espace, point décimal)."""
    return {normaliser_nombre(entier, decimales) for entier, decimales in MOTIF_NOMBRE.findall(texte or "")}


def nombres_inventes(texte, texte_source):
    """Nombres du texte absents du texte source, triés."""
    return sorted(nombres_du_texte(texte) - nombres_du_texte(texte_source))


def note_ecarte(texte, raison):
    """Note pour un élément écarté : « écarté : « 60 premiers caractères » : raison »."""
    debut = " ".join(str(texte).split())[:60]
    return f"écarté : « {debut} » : {raison}"
