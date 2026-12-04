"""Vérifie l'installation de readrun.

Utilisation :
    python verifier_env.py         -> vérifications locales, sans appel réseau
    python verifier_env.py --llm   -> ajoute un seul appel au LLM
"""

import importlib
import os
import sys

# Modules à importer (nom d'import, pas nom du paquet pip).
BIBLIOTHEQUES = [
    "dotenv",
    "langgraph",
    "langchain_openai",
    "pydantic",
    "pandas",
    "openpyxl",
    "pypdf",
    "pypdfium2",
    "docx",
    "pytesseract",
    "PIL",
    "sentence_transformers",
    "reportlab",
    "streamlit",
    "grandalf",
]

LANGUES_REQUISES = ["fra", "eng"]


def verifier_python():
    """Affiche la version de Python."""
    print(f"Python : {sys.version.split()[0]}")


def verifier_bibliotheques(problemes):
    """Essaie d'importer chaque bibliothèque et note celles qui manquent."""
    print("\nBibliothèques :")
    for nom in BIBLIOTHEQUES:
        try:
            importlib.import_module(nom)
            print(f"  {nom} : OK")
        except Exception:
            # Exception large : un paquet mal installé peut lever autre chose qu'ImportError.
            print(f"  {nom} : MANQUANT")
            problemes.append(f"bibliothèque {nom} manquante")


def verifier_tesseract(problemes):
    """Affiche la version de Tesseract et vérifie les langues fra et eng."""
    print("\nTesseract :")
    try:
        import pytesseract
        from config import configurer_tesseract

        configurer_tesseract()
        version = pytesseract.get_tesseract_version()
        langues = pytesseract.get_languages(config="")
    except Exception:
        print("  Tesseract introuvable")
        problemes.append("Tesseract introuvable")
        return

    print(f"  version : {version}")
    for langue in LANGUES_REQUISES:
        if langue in langues:
            print(f"  langue {langue} : installée")
        else:
            print(f"  langue {langue} : absente")
            problemes.append(f"langue Tesseract {langue} absente")


def verifier_cles(problemes):
    """Indique si les clés sont renseignées, sans jamais afficher leur valeur."""
    print("\nClés :")
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        # Sans python-dotenv, on regarde seulement l'environnement du système.
        pass

    for nom in ["GROQ_API_KEY", "HF_TOKEN"]:
        presente = bool(os.getenv(nom, "").strip())
        print(f"  {nom} : {'présente' if presente else 'absente'}")
        # Seule la clé Groq est obligatoire.
        if nom == "GROQ_API_KEY" and not presente:
            problemes.append("GROQ_API_KEY absente")


def verifier_masquage(problemes):
    """Vérifie que masquer() cache un identifiant d'organisation et une clé Groq.

    Les valeurs sont FABRIQUÉES ici (aucune vraie clé) et ne sont jamais affichées.
    """
    print("\nMasquage :")
    try:
        from config import masquer
    except Exception as erreur:
        print(f"  config.py inutilisable : {type(erreur).__name__}")
        problemes.append("masquage non testé")
        return

    fausse_org = "org_" + "Test0123456789abcdef"
    fausse_cle = "gsk_" + "FAUSSE" + "x" * 30
    message = f"Erreur 429 pour l'organisation {fausse_org} avec la clé {fausse_cle}."
    masque = masquer(message)
    cas = [
        ("identifiant d'organisation (org_…) masqué", fausse_org not in masque),
        ("clé Groq (gsk_…) masquée", fausse_cle not in masque and "gsk_" not in masque),
        ("texte ordinaire conservé", masque.startswith("Erreur 429 pour l'organisation ***")),
    ]
    for nom, ok in cas:
        print(f"  {nom} : {'OK' if ok else 'ÉCHEC'}")
        if not ok:
            problemes.append(f"masquage : {nom}")


def verifier_llm(problemes):
    """Fait un seul appel au LLM pour vérifier que la clé et le modèle répondent."""
    print("\nLLM :")
    try:
        from config import creer_llm, masquer
    except Exception as erreur:
        print(f"  config.py inutilisable : {type(erreur).__name__}")
        problemes.append("LLM non testé")
        return

    try:
        llm = creer_llm()
        llm.invoke("Réponds uniquement : OK")
        print("  LLM : OK")
    except SystemExit as erreur:
        # creer_llm s'arrête si la clé manque : on l'affiche sans quitter le script.
        print(f"  {masquer(erreur)}")
        problemes.append("LLM indisponible")
    except Exception as erreur:
        # Le message peut contenir des en-têtes : on masque toute valeur de clé.
        print(f"  erreur : {masquer(erreur)}")
        problemes.append("LLM indisponible")


def main():
    problemes = []
    verifier_python()
    verifier_bibliotheques(problemes)
    verifier_tesseract(problemes)
    verifier_cles(problemes)
    verifier_masquage(problemes)
    if "--llm" in sys.argv:
        verifier_llm(problemes)

    print()
    if problemes:
        print("Problèmes : " + " ; ".join(problemes))
    else:
        print("Environnement prêt")


if __name__ == "__main__":
    main()
