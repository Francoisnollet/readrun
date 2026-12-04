"""Modèle interne de readrun : tout fichier lu devient un Document fait de blocs typés.

Tous les agents et tous les exports travaillent sur ce modèle unique,
quel que soit le format d'origine.
"""

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

# Valeur d'une cellule de tableau : uniquement des types simples, faciles à
# sérialiser en JSON. Une cellule vide vaut None (jamais NaN). Une date est
# stockée en texte au format ISO (ex. "2024-03-15").
Valeur = Optional[Union[bool, int, float, str]]


class BlocTexte(BaseModel):
    """Un morceau de texte du document (un paragraphe, une page...)."""

    type: Literal["texte"] = "texte"
    contenu: str
    # D'où vient le bloc, pour pouvoir le retrouver : "page 2", "paragraphe 5".
    source: str
    # Confiance de l'OCR (0 à 100) ; None quand le texte a été lu directement.
    confiance: Optional[float] = None
    # Mesures OCR par mot (None quand le texte a été lu directement) : part des mots
    # de confiance < 60, en %, et nombre de mots (au moins une lettre ou un chiffre).
    part_mots_peu_surs: Optional[float] = None
    nb_mots: Optional[int] = None


class BlocImage(BaseModel):
    """Une image du document, avec le texte que Tesseract y a lu."""

    type: Literal["image"] = "image"
    nom: str
    # Vide si aucun texte n'a été lu (une photo, par exemple).
    texte_lu: str = ""
    # Confiance moyenne de l'OCR (0 à 100), None si aucun mot reconnu.
    confiance: Optional[float] = Field(default=None, ge=0, le=100)
    # Mêmes mesures par mot que pour un BlocTexte lu par OCR.
    part_mots_peu_surs: Optional[float] = None
    nb_mots: Optional[int] = None
    source: str
    # Les octets de l'image servent aux traitements, mais on ne les affiche
    # jamais et on ne les met pas dans les exports JSON. Facultatifs (b"" par
    # défaut) : un document relu depuis un export JSON reste ainsi valide.
    octets: bytes = Field(default=b"", exclude=True, repr=False)


class ProfilColonne(BaseModel):
    """Résumé d'une colonne, calculé par le code (jamais par le LLM)."""

    nom: str
    type: Literal["texte", "entier", "décimal", "booléen", "date"]
    nb_vides: int
    nb_distinctes: int
    # Jusqu'à 3 valeurs distinctes non vides, converties en texte.
    exemples: list[str] = []
    # Renseignés seulement pour les colonnes numériques.
    minimum: Optional[Union[int, float]] = None
    maximum: Optional[Union[int, float]] = None


class ProfilTableau(BaseModel):
    """Profil d'un tableau : c'est lui que voit le LLM, pas toutes les lignes."""

    nb_lignes: int
    nb_colonnes: int
    colonnes: list[ProfilColonne]
    # Les 5 premières lignes, pour donner une idée concrète du contenu.
    echantillon: list[list[Valeur]]


class BlocTableau(BaseModel):
    """Un tableau du document (fichier CSV, feuille Excel, tableau Word)."""

    type: Literal["tableau"] = "tableau"
    # Nom de la feuille, du fichier ou "tableau N" pour un tableau Word.
    nom: str
    colonnes: list[str]
    lignes: list[list[Valeur]]
    profil: ProfilTableau


# Union discriminée : Pydantic choisit le bon modèle grâce au champ "type".
Bloc = Annotated[Union[BlocTexte, BlocTableau, BlocImage], Field(discriminator="type")]


class Document(BaseModel):
    """Le document lu, dans le modèle interne."""

    nom: str
    type_fichier: Literal["texte", "txt", "docx", "pdf", "csv", "xlsx", "image"]
    blocs: list[Bloc]
    # Remarques de lecture (page sans texte, etc.) à montrer à l'utilisateur.
    avertissements: list[str] = []
