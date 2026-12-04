"""Configuration commune de readrun : constantes, LLM, Tesseract et masquage des clés."""

import os
import re

from dotenv import load_dotenv

# On charge le fichier .env dès l'import, pour que toutes les variables
# soient disponibles avant qu'une fonction ne les lise.
load_dotenv()

# Modèle de texte utilisé chez Groq (API compatible OpenAI).
MODELE_LLM = "openai/gpt-oss-120b"
URL_GROQ = "https://api.groq.com/openai/v1"

# Langues demandées à Tesseract : français d'abord, anglais en secours.
LANGUES_OCR = "fra+eng"

# En dessous de ce nombre de caractères, une page PDF est considérée sans texte
# (probablement un scan) : elle devra passer par l'OCR.
SEUIL_TEXTE_PAGE = 20

# Résolution du rendu d'une page PDF avant OCR : 300 DPI est le standard pour Tesseract.
DPI_OCR = 300

# Nombre maximal de pages passées par l'OCR dans un PDF : l'OCR est lent.
MAX_PAGES_OCR = 20

# En dessous de cette confiance moyenne (sur 100), la lecture OCR est signalée comme faible.
SEUIL_CONFIANCE_OCR = 60

# Modèles CLIP (sentence-transformers) : le modèle texte multilingue produit des
# vecteurs dans le MÊME espace que le modèle image, ce qui permet de les comparer.
MODELE_IMAGE = "clip-ViT-B-32"
MODELE_TEXTE = "clip-ViT-B-32-multilingual-v1"

# Nombre maximal de caractères du document envoyés à un LLM : au-delà, les
# blocs suivants ne sont pas transmis (contexte et coût limités).
MAX_CARACTERES_DOCUMENT = 40000

# Lignes de tableau écrites dans les exports « de lecture » (PDF, DOCX, Markdown) :
# au-delà, le fichier devient illisible ; XLSX, CSV et JSON gardent toutes les lignes.
MAX_LIGNES_EXPORT_DOC = 200

# Polices TrueType essayées dans l'ordre pour le PDF : les polices standard du PDF
# n'affichent pas tous les caractères (œ, apostrophe typographique, etc.).
POLICES_PDF = [
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

# Noms des variables secrètes dont la valeur ne doit jamais apparaître.
VARIABLES_SECRETES = ["GROQ_API_KEY", "HF_TOKEN"]


def configurer_tesseract():
    """Indique à pytesseract où trouver tesseract.exe, si l'utilisateur l'a précisé."""
    # Import ici : on ne charge pytesseract que si on en a besoin.
    import pytesseract

    chemin = os.getenv("TESSERACT_CMD", "").strip()
    if chemin:
        pytesseract.pytesseract.tesseract_cmd = chemin


def creer_llm():
    """Crée le client LLM Groq ; s'arrête avec un message clair si la clé manque."""
    cle = os.getenv("GROQ_API_KEY", "").strip()
    if not cle:
        raise SystemExit("GROQ_API_KEY manquante : remplis-la dans le fichier .env.")

    # Import ici : les scripts qui n'appellent pas le LLM n'en dépendent pas.
    from langchain_openai import ChatOpenAI

    # temperature=0 pour des réponses stables ; max_retries pour absorber
    # les limites de débit de Groq.
    return ChatOpenAI(
        model=MODELE_LLM,
        base_url=URL_GROQ,
        api_key=cle,
        max_retries=6,
        temperature=0,
    )


def sortie_structuree(schema):
    """LLM dont la réponse est validée par le modèle Pydantic `schema`.

    method="json_schema" : avec ce modèle sur Groq, function_calling échoue
    (erreur 400 « Tool choice is required »), json_schema fonctionne.
    """
    return creer_llm().with_structured_output(schema, method="json_schema")


# Motifs masqués même s'ils ne sont pas dans .env : les messages d'erreur de Groq
# contiennent l'identifiant de l'organisation (org_…), et une clé Groq commence par gsk_.
MOTIFS_MASQUES = [
    re.compile(r"org_[A-Za-z0-9]+"),
    re.compile(r"gsk_[A-Za-z0-9_\-]+"),
]


def masquer(message):
    """Remplace dans le message toute valeur de clé secrète et tout identifiant Groq par '***'."""
    texte = str(message)
    for nom in VARIABLES_SECRETES:
        valeur = os.getenv(nom, "").strip()
        # On ignore les valeurs vides : remplacer "" casserait le texte.
        if valeur:
            texte = texte.replace(valeur, "***")
    for motif in MOTIFS_MASQUES:
        texte = motif.sub("***", texte)
    return texte
