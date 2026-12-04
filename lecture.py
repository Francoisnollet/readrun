"""Lecture des fichiers : convertit tout fichier en Document (modèle interne).

Formats gérés ici : texte collé, TXT/MD, DOCX, PDF avec texte, CSV, XLSX.
Aucun appel au LLM : tout est calculé par le code.
"""

import csv
import datetime
import io
import numbers
import re
from pathlib import Path

import pandas as pd

from config import MAX_PAGES_OCR, SEUIL_CONFIANCE_OCR, SEUIL_TEXTE_PAGE
from modele import BlocImage, BlocTableau, BlocTexte, Document, ProfilColonne, ProfilTableau
from ocr import lire_image_detaillee, part_mots_peu_surs, rendre_page_pdf

FORMATS_ACCEPTES = "txt, md, docx, pdf, csv, xlsx, png, jpg, jpeg, tif, tiff, bmp, webp"

# Une date écrite en texte : ISO (2024-03-15) ou française (15/03/2024).
MOTIF_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?|\d{2}/\d{2}/\d{4})$")


# ---------------------------------------------------------------------------
# Conversion des valeurs en types simples
# ---------------------------------------------------------------------------


def valeur_simple(valeur):
    """Convertit une valeur (pandas, numpy, date...) en str, int, float, bool ou None."""
    # Les valeurs vides (None, NaN, NaT, pd.NA) deviennent None.
    try:
        if pd.isna(valeur):
            return None
    except (TypeError, ValueError):
        pass
    # bool avant les nombres : en Python, True est aussi un entier.
    if isinstance(valeur, (bool,)) or type(valeur).__name__ == "bool_":
        return bool(valeur)
    if isinstance(valeur, numbers.Integral):
        return int(valeur)
    if isinstance(valeur, numbers.Real):
        return float(valeur)
    # datetime avant date : un datetime est aussi une date.
    if isinstance(valeur, datetime.datetime):
        if valeur.time() == datetime.time(0, 0):
            return valeur.date().isoformat()
        return valeur.isoformat()
    if isinstance(valeur, (datetime.date, datetime.time)):
        return valeur.isoformat()
    texte = str(valeur).strip()
    return texte if texte else None


def valeur_depuis_texte(texte):
    """Texte d'une cellule Word : vide -> None, sinon le texte tel quel.

    La conversion en nombres se fait ensuite colonne par colonne
    (voir convertir_nombres_francais), pour qu'une colonne mixte reste intacte.
    """
    texte = texte.strip()
    return texte if texte else None


# Règle des nombres au format français :
# - signe + ou - facultatif ;
# - séparateur de milliers : espace normal ou insécable, par groupes de 3 chiffres ("4 500") ;
# - séparateur décimal : virgule OU point ("12,5" ou "12.5") ;
# - la virgule est TOUJOURS une virgule décimale, jamais un séparateur de milliers
#   ("1,500" vaut 1.5, pas 1500).
MOTIF_NOMBRE_FR = re.compile(r"^[+-]?(\d{1,3}(?:[   ]\d{3})+|\d+)([.,]\d+)?$")


def nombre_francais(valeur):
    """Renvoie (nombre, a_une_decimale) si la valeur est un nombre au format français, sinon None."""
    texte = str(valeur).strip()
    correspondance = MOTIF_NOMBRE_FR.match(texte)
    if correspondance is None:
        return None
    # On retire les espaces de milliers puis on remplace la virgule décimale par un point.
    nettoye = re.sub(r"[   ]", "", texte).replace(",", ".")
    a_une_decimale = correspondance.group(2) is not None
    return float(nettoye), a_une_decimale


def convertir_nombres_francais(colonnes, lignes):
    """Convertit en nombres les colonnes texte dont TOUTES les valeurs non vides sont des nombres français.

    Si une seule valeur ne correspond pas, la colonne reste du texte, intacte.
    """
    for i in range(len(colonnes)):
        valeurs = [ligne[i] for ligne in lignes if ligne[i] is not None]
        # Seules les colonnes typées "texte" sont concernées ; les booléens restent tels quels.
        if not valeurs or type_colonne(valeurs) != "texte" or any(isinstance(v, bool) for v in valeurs):
            continue
        lus = [nombre_francais(v) for v in valeurs]
        if any(lu is None for lu in lus):
            continue
        # Entier si aucune valeur n'a de décimale, sinon toute la colonne en décimal.
        decimal = any(a_une_decimale for _, a_une_decimale in lus)
        for ligne in lignes:
            if ligne[i] is not None:
                nombre, _ = nombre_francais(ligne[i])
                ligne[i] = nombre if decimal else int(nombre)
    return lignes


# ---------------------------------------------------------------------------
# Texte
# ---------------------------------------------------------------------------


def decouper_paragraphes(texte):
    """Découpe un texte en blocs, un par paragraphe (séparés par une ligne vide)."""
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    morceaux = re.split(r"\n\s*\n", texte)
    paragraphes = [m.strip() for m in morceaux if m.strip()]
    return [
        BlocTexte(contenu=p, source=f"paragraphe {i}")
        for i, p in enumerate(paragraphes, start=1)
    ]


def decoder_texte(octets):
    """Décode des octets en texte : UTF-8 d'abord, puis l'encodage Windows."""
    # utf-8-sig retire le BOM que Windows ajoute parfois en tête de fichier.
    for encodage in ("utf-8-sig", "cp1252"):
        try:
            return octets.decode(encodage)
        except UnicodeDecodeError:
            continue
    raise ValueError("Encodage du texte non reconnu (ni UTF-8, ni Windows-1252).")


def lire_texte_colle(texte):
    """Transforme un texte collé par l'utilisateur en Document."""
    document = Document(nom="texte collé", type_fichier="texte", blocs=decouper_paragraphes(texte))
    verifier_non_vide(document)
    return document


def refuser_binaire(nom, octets):
    """Refuse un fichier qui contient des octets nuls : ce n'est pas du texte.

    Un vrai fichier texte (UTF-8 ou Windows-1252) ne contient jamais l'octet 0.
    Sans ce contrôle, cp1252 « décoderait » n'importe quel binaire en caractères
    illisibles, qui partiraient ensuite au LLM.
    """
    if b"\x00" in octets:
        raise ValueError(
            f"Fichier binaire : « {nom} » contient des octets nuls, ce n'est pas un fichier texte."
        )


def lire_txt(nom, octets):
    """Lit un fichier .txt ou .md."""
    # Contrôle fait AVANT tout décodage.
    refuser_binaire(nom, octets)
    blocs = decouper_paragraphes(decoder_texte(octets))
    return Document(nom=nom, type_fichier="txt", blocs=blocs)


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------


def lire_docx(nom, octets):
    """Lit un .docx en gardant l'ordre réel des paragraphes et des tableaux."""
    from docx import Document as DocumentWord
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    word = DocumentWord(io.BytesIO(octets))
    blocs = []
    num_paragraphe = 0
    num_tableau = 0
    # On parcourt le corps du document élément par élément : les listes
    # word.paragraphs et word.tables séparées perdraient l'ordre d'origine.
    for element in word.element.body.iterchildren():
        if element.tag == qn("w:p"):
            texte = Paragraph(element, word).text.strip()
            if texte:
                num_paragraphe += 1
                blocs.append(BlocTexte(contenu=texte, source=f"paragraphe {num_paragraphe}"))
        elif element.tag == qn("w:tbl"):
            num_tableau += 1
            bloc = tableau_word(Table(element, word), num_tableau)
            if bloc is not None:
                blocs.append(bloc)
    return Document(nom=nom, type_fichier="docx", blocs=blocs)


def tableau_word(table, numero):
    """Convertit un tableau Word en BlocTableau ; la première ligne sert d'en-tête."""
    rangees = [[cellule.text.strip() for cellule in rangee.cells] for rangee in table.rows]
    if not rangees:
        return None
    entete = rangees[0]
    colonnes = [titre if titre else f"colonne {i}" for i, titre in enumerate(entete, start=1)]
    lignes = []
    for rangee in rangees[1:]:
        # On aligne chaque ligne sur la largeur de l'en-tête.
        rangee = (rangee + [""] * len(colonnes))[: len(colonnes)]
        lignes.append([valeur_depuis_texte(c) for c in rangee])
    return creer_bloc_tableau(f"tableau {numero}", colonnes, lignes)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def lire_pdf(nom, octets):
    """Lit un PDF, une page = un bloc.

    Une page qui contient du texte est lue directement, JAMAIS par OCR.
    Seules les pages sans texte (scans) passent par Tesseract.
    """
    from pypdf import PdfReader

    lecteur = PdfReader(io.BytesIO(octets))
    if lecteur.is_encrypted:
        # Beaucoup de PDF "protégés" s'ouvrent avec un mot de passe vide.
        try:
            lecteur.decrypt("")
        except Exception:
            raise ValueError("PDF protégé par mot de passe : impossible de le lire.")
    blocs = []
    avertissements = []
    pages_ocr = 0
    for numero, page in enumerate(lecteur.pages, start=1):
        texte = (page.extract_text() or "").strip()
        if len(texte) >= SEUIL_TEXTE_PAGE:
            blocs.append(BlocTexte(contenu=texte, source=f"page {numero}"))
            continue
        # L'OCR est lent : on limite le nombre de pages lues ainsi.
        if pages_ocr >= MAX_PAGES_OCR:
            avertissements.append(f"page {numero} : non lue (limite de {MAX_PAGES_OCR} pages OCR)")
            continue
        pages_ocr += 1
        bloc, avertissement = lire_page_ocr(octets, numero)
        if bloc is not None:
            blocs.append(bloc)
        avertissements.append(avertissement)
    if not blocs:
        raise ValueError(
            f"Le PDF « {nom} » ne contient aucun texte, même après OCR. ("
            + " ; ".join(avertissements) + ")"
        )
    return Document(nom=nom, type_fichier="pdf", blocs=blocs, avertissements=avertissements)


def lire_page_ocr(octets, numero):
    """Lit une page PDF sans texte par OCR. Renvoie (bloc ou None, avertissement)."""
    try:
        texte, confiance, mots = lire_image_detaillee(rendre_page_pdf(octets, numero))
    except ValueError as erreur:
        # Tesseract absent ou en erreur : on garde les autres pages lisibles.
        return None, f"page {numero} : OCR impossible ({erreur})"
    if not texte or confiance is None:
        return None, f"page {numero} : lue par OCR, aucun texte reconnu"
    avertissement = f"page {numero} : lue par OCR, confiance {confiance:.0f} %"
    if confiance < SEUIL_CONFIANCE_OCR:
        avertissement += " (confiance faible)"
    bloc = BlocTexte(contenu=texte, source=f"page {numero} (OCR)", confiance=confiance,
                     part_mots_peu_surs=part_mots_peu_surs(mots), nb_mots=len(mots))
    return bloc, avertissement


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


def lire_fichier_image(nom, octets):
    """Lit une image : le texte éventuel est lu par Tesseract."""
    from PIL import Image, ImageOps

    image = Image.open(io.BytesIO(octets))
    # Les photos de téléphone sont souvent stockées tournées, avec l'orientation
    # dans les données EXIF : on la corrige, sinon l'OCR lit du texte de travers.
    image = ImageOps.exif_transpose(image)
    texte, confiance, mots = lire_image_detaillee(image)
    avertissements = []
    # Une image sans texte n'est pas une erreur : c'est peut-être une photo.
    if not texte:
        avertissements.append("image : aucun texte lu")
    bloc = BlocImage(nom=nom, texte_lu=texte, confiance=confiance, source="image", octets=octets,
                     part_mots_peu_surs=part_mots_peu_surs(mots), nb_mots=len(mots))
    return Document(nom=nom, type_fichier="image", blocs=[bloc], avertissements=avertissements)


# ---------------------------------------------------------------------------
# Tableaux (CSV, Excel)
# ---------------------------------------------------------------------------


# Avertissement donné quand un tableau n'a que ses en-têtes.
AVERTISSEMENT_SANS_LIGNE = "tableau sans ligne de données"


def lire_csv(nom, octets):
    """Lit un CSV : séparateur détecté automatiquement, UTF-8 puis Windows-1252."""
    for encodage in ("utf-8-sig", "cp1252"):
        try:
            df = pd.read_csv(io.BytesIO(octets), sep=None, engine="python", encoding=encodage)
            break
        except UnicodeDecodeError:
            continue
        except csv.Error:
            # Détection impossible (ex. une seule colonne) : séparateur par défaut.
            df = pd.read_csv(io.BytesIO(octets), encoding=encodage)
            break
    else:
        raise ValueError("Encodage du CSV non reconnu (ni UTF-8, ni Windows-1252).")
    bloc = bloc_depuis_dataframe(nom, df)
    avertissements = [AVERTISSEMENT_SANS_LIGNE] if not bloc.lignes else []
    return Document(nom=nom, type_fichier="csv", blocs=[bloc], avertissements=avertissements)


def lire_xlsx(nom, octets):
    """Lit un classeur Excel : un bloc tableau par feuille non vide."""
    feuilles = pd.read_excel(io.BytesIO(octets), sheet_name=None, engine="openpyxl")
    blocs = []
    avertissements = []
    for nom_feuille, df in feuilles.items():
        # On retire les lignes entièrement vides, fréquentes en bas des feuilles.
        df = df.dropna(how="all")
        # Une feuille sans aucune colonne est vraiment vide : on l'ignore.
        if len(df.columns) == 0:
            continue
        # Une feuille avec des en-têtes mais sans ligne reste acceptée, avec un avertissement.
        if df.empty:
            avertissements.append(f"feuille « {nom_feuille} » : {AVERTISSEMENT_SANS_LIGNE}")
        blocs.append(bloc_depuis_dataframe(str(nom_feuille), df))
    return Document(nom=nom, type_fichier="xlsx", blocs=blocs, avertissements=avertissements)


def bloc_depuis_dataframe(nom, df):
    """Convertit un DataFrame pandas en BlocTableau aux valeurs simples."""
    # convert_dtypes évite qu'une colonne d'entiers avec un vide devienne 3.0, 4.0...
    df = df.convert_dtypes()
    colonnes = [str(c) for c in df.columns]
    lignes = [[valeur_simple(v) for v in rangee] for rangee in df.itertuples(index=False, name=None)]
    return creer_bloc_tableau(nom, colonnes, lignes)


def creer_bloc_tableau(nom, colonnes, lignes):
    """Assemble un BlocTableau avec son profil."""
    # Les nombres écrits à la française ("12,5", "4 500") sont convertis avant le profil.
    lignes = convertir_nombres_francais(colonnes, lignes)
    return BlocTableau(nom=nom, colonnes=colonnes, lignes=lignes, profil=construire_profil(colonnes, lignes))


# ---------------------------------------------------------------------------
# Profil d'un tableau (donné au LLM à la place des lignes)
# ---------------------------------------------------------------------------


def type_colonne(valeurs):
    """Devine le type d'une colonne à partir de ses valeurs non vides."""
    if not valeurs:
        return "texte"
    if all(isinstance(v, bool) for v in valeurs):
        return "booléen"
    if all(isinstance(v, int) and not isinstance(v, bool) for v in valeurs):
        return "entier"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in valeurs):
        return "décimal"
    if all(isinstance(v, str) and MOTIF_DATE.match(v) for v in valeurs):
        return "date"
    return "texte"


def profil_colonne(nom, serie):
    """Calcule le profil d'une colonne (pandas Series de valeurs simples)."""
    non_vides = serie.dropna()
    type_ = type_colonne(list(non_vides))
    exemples = [str(v) for v in non_vides.drop_duplicates().head(3)]
    minimum = maximum = None
    if type_ in ("entier", "décimal"):
        minimum = valeur_simple(non_vides.min())
        maximum = valeur_simple(non_vides.max())
    return ProfilColonne(
        nom=nom,
        type=type_,
        nb_vides=int(serie.isna().sum()),
        nb_distinctes=int(non_vides.nunique()),
        exemples=exemples,
        minimum=minimum,
        maximum=maximum,
    )


def construire_profil(colonnes, lignes):
    """Construit le profil d'un tableau, calculé par le code seul."""
    # dtype=object : pandas garde les valeurs telles quelles (pas de 3 -> 3.0).
    df = pd.DataFrame(lignes, columns=colonnes, dtype=object)
    # Accès par position : deux colonnes peuvent porter le même nom.
    profils = [profil_colonne(colonnes[i], df.iloc[:, i]) for i in range(len(colonnes))]
    return ProfilTableau(
        nb_lignes=len(lignes),
        nb_colonnes=len(colonnes),
        colonnes=profils,
        echantillon=lignes[:5],
    )


def texte_du_profil(bloc):
    """Décrit un tableau en quelques lignes de français, pour le LLM."""
    profil = bloc.profil
    lignes = [f"Tableau « {bloc.nom} » : {profil.nb_lignes} lignes, {profil.nb_colonnes} colonnes."]
    for col in profil.colonnes:
        ligne = (
            f"- {col.nom} : {col.type}, {col.nb_vides} vide(s), "
            f"{col.nb_distinctes} valeur(s) distincte(s)"
        )
        if col.exemples:
            ligne += ", exemples : " + ", ".join(col.exemples)
        if col.minimum is not None:
            ligne += f", minimum {col.minimum}, maximum {col.maximum}"
        lignes.append(ligne)
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Points d'entrée
# ---------------------------------------------------------------------------


def verifier_non_vide(document):
    """Refuse un document sans aucun bloc, avec un message clair."""
    if not document.blocs:
        message = f"Le document « {document.nom} » ne contient aucun texte ni tableau lisible."
        if document.avertissements:
            message += " (" + " ; ".join(document.avertissements) + ")"
        raise ValueError(message)


# Avertissement donné UNE fois à tout document dont au moins un bloc vient de l'OCR :
# même avec une bonne confiance moyenne, des chiffres peuvent être mal lus.
AVERTISSEMENT_OCR = (
    "Texte lu par reconnaissance optique (OCR) : vérifie les chiffres et les dates dans le document d'origine."
)


def bloc_lu_par_ocr(bloc):
    """Vrai si le texte du bloc vient de Tesseract (page scannée ou image avec texte)."""
    if bloc.type == "texte":
        return bloc.confiance is not None
    return bloc.type == "image" and bool(bloc.texte_lu.strip())


def ajouter_avertissement_ocr(document):
    """Ajoute l'avertissement OCR une seule fois si un bloc a été lu par OCR."""
    if any(bloc_lu_par_ocr(b) for b in document.blocs) and AVERTISSEMENT_OCR not in document.avertissements:
        document.avertissements.append(AVERTISSEMENT_OCR)


def a_du_texte_exploitable(document):
    """Vrai si le document a au moins un texte non vide (y compris lu par OCR) ou un tableau."""
    for bloc in document.blocs:
        if bloc.type == "tableau":
            return True
        if bloc.type == "texte" and bloc.contenu.strip():
            return True
        if bloc.type == "image" and bloc.texte_lu.strip():
            return True
    return False


def message_sans_texte(document):
    return f"Aucun texte lisible dans « {document.nom} »"


LECTEURS = {
    ".txt": lire_txt,
    ".md": lire_txt,
    ".docx": lire_docx,
    ".pdf": lire_pdf,
    ".csv": lire_csv,
    ".xlsx": lire_xlsx,
    ".png": lire_fichier_image,
    ".jpg": lire_fichier_image,
    ".jpeg": lire_fichier_image,
    ".tif": lire_fichier_image,
    ".tiff": lire_fichier_image,
    ".bmp": lire_fichier_image,
    ".webp": lire_fichier_image,
}


def lire_fichier(nom, octets):
    """Lit un fichier (nom + octets) et renvoie un Document."""
    extension = Path(nom).suffix.lower()
    lecteur = LECTEURS.get(extension)
    if lecteur is None:
        raise ValueError(
            f"Format non pris en charge : {extension or '(aucune extension)'}. "
            f"Formats acceptés : {FORMATS_ACCEPTES}."
        )
    if not octets:
        raise ValueError(f"Le fichier « {nom} » est vide.")
    try:
        document = lecteur(nom, octets)
    except ValueError:
        raise
    except Exception as erreur:
        # Fichier corrompu ou mal formé : message court, sans trace technique.
        raise ValueError(f"Fichier « {nom} » illisible ({type(erreur).__name__}).")
    verifier_non_vide(document)
    ajouter_avertissement_ocr(document)
    return document


def lire_chemin(chemin):
    """Lit un fichier sur le disque et renvoie un Document."""
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ValueError(f"Fichier introuvable : {chemin}")
    return lire_fichier(chemin.name, chemin.read_bytes())
