"""Crée jeu_test/ : un jeu de test à défauts plantés, généré par le code.

Comme le code plante lui-même chaque défaut, la bonne réponse est toujours connue.
Tout est déterministe (graines fixes) : relancer le script redonne les mêmes fichiers.

Sous-dossiers : routage.json, tableaux/, scans/, defauts/, rapports/, robustesse/.
"""

import datetime
import json
import random
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

RACINE = Path(__file__).parent / "jeu_test"


def ecrire_json(chemin, donnees):
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


def ecrire_texte(chemin, texte):
    chemin.write_text(texte, encoding="utf-8")


# ---------------------------------------------------------------------------
# B1 : routage
# ---------------------------------------------------------------------------

ORDRE = ["analyser", "verifier", "corriger", "structurer", "synthetiser"]

# (demande, tâches demandées, ambigu)
CAS_ROUTAGE = [
    ("Corrige les fautes", ["corriger"], False),
    ("Corrige et fais une synthèse", ["corriger", "synthetiser"], False),
    ("Génère un rapport complet", ORDRE, False),
    ("peux-tu structurer et vérifier stp ?", ["verifier", "structurer"], False),
    ("Que contient ce fichier ?", ["analyser"], False),
    ("Résume ce document", ["synthetiser"], False),
    ("Fais-moi un plan du document", ["structurer"], False),
    ("Vérifie le texte", ["verifier"], False),
    ("Relis et corrige", ["corriger"], True),
    ("Corrige les fautes puis structure le document", ["corriger", "structurer"], False),
    ("Analyse, vérifie et résume", ["analyser", "verifier", "synthetiser"], False),
    ("Je veux tout : analyse, vérification, correction, plan et résumé", ORDRE, False),
    ("Y a-t-il des erreurs dans ce document ?", ["verifier"], False),
    ("Signale les fautes sans les corriger", ["verifier"], False),
    ("Corrige, vérifie et résume", ["verifier", "corriger", "synthetiser"], False),
    ("Quelle est la capitale de la France ?", ["analyser"], False),
    ("Écris-moi un poème", ["analyser"], False),
    ("corrige stp", ["corriger"], False),
    ("Peux-tu me dire de quoi parle ce texte ?", ["analyser"], False),
    ("Organise ce document en parties et fais-en un résumé", ["structurer", "synthetiser"], False),
    ("Traduis ce texte en anglais", ["analyser"], False),
    ("Fais un rapport complet sans corriger", ["analyser", "verifier", "structurer", "synthetiser"], True),
    ("Vérifie et corrige, rien d'autre", ["verifier", "corriger"], False),
    ("Résume puis corrige", ["corriger", "synthetiser"], False),
]


def plan_attendu(demandees):
    """Même règle que le code : ordre fixe ; avec « corriger », structurer et synthétiser passent après."""
    taches = [t for t in ORDRE if t in demandees]
    if "corriger" not in taches:
        return taches, []
    avant = [t for t in taches if t not in ("structurer", "synthetiser")]
    apres = [t for t in taches if t in ("structurer", "synthetiser")]
    return avant, apres


def creer_routage():
    cas = []
    for demande, demandees, ambigu in CAS_ROUTAGE:
        taches, taches_apres = plan_attendu(demandees)
        cas.append({"demande": demande, "taches": taches, "taches_apres": taches_apres, "ambigu": ambigu})
    ecrire_json(RACINE / "routage.json", cas)
    print(f"routage.json : {len(cas)} cas ({sum(c['ambigu'] for c in cas)} ambigus)")


# ---------------------------------------------------------------------------
# B2 : tableaux
# ---------------------------------------------------------------------------

NOMS = ["Élodie Mercier", "Hélène Durand", "Jérôme Lefèvre", "Agnès Brûlé", "François Gâtineau",
        "Cécile Noël", "Loïc Bénard", "Maëlle Château", "Zoé Péron", "Raphaël Côté", "Gaëlle Hervé",
        "Benoît Crépin", "Inès Daoud", "Noémie Fèvre", "Anaïs Lemaître", "Théo Guérin"]
COLONNES_T_FR = ["Nom", "Age", "Montant", "Date_iso", "Date_fr", "Code"]


def montant_francais(valeur):
    """1234.5 -> « 1 234,50 » : virgule décimale, espace des milliers."""
    entier, decimales = f"{valeur:.2f}".split(".")
    entier = f"{int(entier):,}".replace(",", " ")
    return f"{entier},{decimales}"


def lignes_t_fr():
    """50 lignes de valeurs Python (None = vide). Montant en nombre, mis en forme à l'écriture."""
    hasard = random.Random(12)
    debut = datetime.date(2024, 1, 1)
    vides_age = {7, 23, 41}
    lignes = []
    for i in range(50):
        age = None if i in vides_age else hasard.randint(18, 80)
        montant = hasard.randint(500, 500000) / 100
        date_iso = (debut + datetime.timedelta(days=hasard.randint(0, 365))).isoformat()
        date_fr = (debut + datetime.timedelta(days=hasard.randint(0, 365))).strftime("%d/%m/%Y")
        # Les deux premières lignes garantissent le mélange « A12 » / « 1,5 ».
        if i == 0:
            code = "A12"
        elif i == 1:
            code = "1,5"
        elif hasard.random() < 0.5:
            code = f"A{hasard.randint(10, 99)}"
        else:
            code = f"{hasard.randint(1, 9)},{hasard.randint(1, 9)}"
        lignes.append([hasard.choice(NOMS), age, montant, date_iso, date_fr, code])
    return lignes


def verite_t_fr(lignes):
    """Profil attendu, calculé directement sur les valeurs générées (sans passer par lecture.py)."""
    types = ["texte", "entier", "décimal", "date", "date", "texte"]
    verite = {}
    for i, nom in enumerate(COLONNES_T_FR):
        valeurs = [ligne[i] for ligne in lignes]
        non_vides = [v for v in valeurs if v is not None]
        numerique = types[i] in ("entier", "décimal")
        verite[nom] = {
            "type": types[i],
            "nb_vides": len(valeurs) - len(non_vides),
            "nb_distinctes": len(set(non_vides)),
            "minimum": min(non_vides) if numerique else None,
            "maximum": max(non_vides) if numerique else None,
        }
    return verite


def ecrire_csv_t_fr(chemin, lignes):
    """CSV à la française : séparateur « ; », montants « 1 234,50 », vides = champ vide."""
    sortie = [";".join(COLONNES_T_FR)]
    for nom, age, montant, date_iso, date_fr, code in lignes:
        age_texte = "" if age is None else str(age)
        sortie.append(";".join([nom, age_texte, montant_francais(montant), date_iso, date_fr, code]))
    ecrire_texte(chemin, "\n".join(sortie) + "\n")


def ecrire_xlsx_t_fr(chemin, lignes):
    """Même contenu en Excel (montants en vrais nombres), plus une deuxième feuille vide."""
    from openpyxl import Workbook

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Données"
    feuille.append(COLONNES_T_FR)
    for ligne in lignes:
        feuille.append(ligne)
    classeur.create_sheet("Vide")
    classeur.save(chemin)


def ecrire_t_gros(chemin, nb_lignes=200_000):
    """Gros CSV (8 colonnes) pour mesurer temps, mémoire et taille du texte transmis au LLM."""
    hasard = random.Random(7)
    villes = ["Lyon", "Grenoble", "Annecy", "Chambéry", "Valence", "Vienne", "Bourg", "Roanne"]
    categories = ["outillage", "jardin", "cuisine", "bureau", "sport", "jouets"]
    commentaires = ["livré", "en attente", "retourné", "à vérifier"]
    debut = datetime.date(2023, 1, 1)
    with chemin.open("w", encoding="utf-8", newline="\n") as fichier:
        fichier.write("reference;ville;categorie;quantite;prix;date;actif;commentaire\n")
        for i in range(1, nb_lignes + 1):
            date = (debut + datetime.timedelta(days=hasard.randint(0, 700))).isoformat()
            fichier.write(
                f"R{i:07d};{hasard.choice(villes)};{hasard.choice(categories)};{hasard.randint(1, 500)};"
                f"{montant_francais(hasard.randint(100, 99999) / 100)};{date};"
                f"{hasard.choice(['oui', 'non'])};{hasard.choice(commentaires)}\n"
            )


def creer_tableaux():
    dossier = RACINE / "tableaux"
    dossier.mkdir(parents=True, exist_ok=True)
    lignes = lignes_t_fr()
    ecrire_csv_t_fr(dossier / "t_fr.csv", lignes)
    ecrire_xlsx_t_fr(dossier / "t_fr.xlsx", lignes)
    ecrire_json(dossier / "verite_t_fr.json", verite_t_fr(lignes))
    ecrire_t_gros(dossier / "t_gros.csv")
    taille = (dossier / "t_gros.csv").stat().st_size / 1e6
    print(f"tableaux/ : t_fr.csv, t_fr.xlsx (2 feuilles), verite_t_fr.json, t_gros.csv ({taille:.1f} Mo)")


# ---------------------------------------------------------------------------
# B3 : scans
# ---------------------------------------------------------------------------

LIGNES_SCAN = [
    "Compte rendu du conseil d'école du 14 novembre 2024.",
    "Présents : 12 enseignants, 6 parents élus et la directrice.",
    "Le budget des sorties scolaires s'élève à 3 750 euros.",
    "La fête de l'école aura lieu le samedi 21 juin à 10 h 30.",
    "Les travaux du préau débuteront pendant les vacances d'été.",
    "Une réduction de 15 % est accordée aux familles nombreuses.",
    "La cantine accueille désormais 245 élèves chaque midi.",
    "Prochaine réunion : jeudi 6 février à 18 heures.",
]

PAGES_PDF = [
    ["Rapport annuel de la crèche Les Lutins.", "La crèche accueille 36 enfants âgés de 3 mois à 3 ans.",
     "Elle est ouverte de 7 h 30 à 18 h 45 du lundi au vendredi."],
    ["L'équipe compte 11 professionnelles diplômées.", "Le taux de remplissage a atteint 94 % cette année.",
     "Un nouveau jardin pédagogique a été aménagé en avril."],
    ["Le budget de fonctionnement s'élève à 412 000 euros.", "La participation des familles en couvre 22 %.",
     "Les inscriptions pour la rentrée sont ouvertes jusqu'au 30 mai."],
]


def charger_police(taille=36):
    try:
        return ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", taille)
    except OSError:
        return ImageFont.load_default(size=taille)


def image_de_lignes(lignes):
    """Texte noir sur fond blanc, une ligne de texte par ligne d'image."""
    police = charger_police()
    largeur, hauteur_ligne, marge = 1400, 60, 50
    image = Image.new("RGB", (largeur, marge * 2 + hauteur_ligne * len(lignes)), "white")
    dessin = ImageDraw.Draw(image)
    for i, ligne in enumerate(lignes):
        dessin.text((marge, marge + i * hauteur_ligne), ligne, fill="black", font=police)
    return image


def ajouter_bruit(image, densite, gris_min, gris_max, graine):
    """Points gris au hasard (graine fixe : même fichier à chaque exécution)."""
    hasard = random.Random(graine)
    pixels = image.load()
    for _ in range(image.width * image.height // densite):
        x, y = hasard.randrange(image.width), hasard.randrange(image.height)
        gris = hasard.randint(gris_min, gris_max)
        pixels[x, y] = (gris, gris, gris)
    return image


def tourner(image, degres):
    return image.rotate(degres, expand=True, fillcolor="white", resample=Image.BICUBIC)


# Paramètres du niveau 3 (dégradation intermédiaire), ajustés pour obtenir un
# écart de lecture entre 5 % et 60 % : rotation (degrés), flou, densité du bruit
# (1 point pour N pixels), gris du bruit (min, max), contraste (1 = inchangé).
NIVEAU_3 = {"rotation": 4, "flou": 1.2, "densite_bruit": 25, "gris_bruit": (80, 210), "contraste": 0.8}


NB_NIVEAUX_SCAN = 5  # niveau0 à niveau4


def degrader(image, niveau):
    """Niveaux 0 (propre) à 4 (dégradation extrême : rotation 5°, flou fort, bruit fort, contraste réduit)."""
    if niveau == 0:
        return image
    if niveau == 1:
        return tourner(image, 1).filter(ImageFilter.GaussianBlur(0.6))
    if niveau == 2:
        image = tourner(image, 3).filter(ImageFilter.GaussianBlur(1))
        return ajouter_bruit(image, 50, 90, 200, graine=2)
    if niveau == 3:
        p = NIVEAU_3
        image = tourner(image, p["rotation"]).filter(ImageFilter.GaussianBlur(p["flou"]))
        image = ajouter_bruit(image, p["densite_bruit"], *p["gris_bruit"], graine=4)
        return ImageEnhance.Contrast(image).enhance(p["contraste"])
    image = tourner(image, 5).filter(ImageFilter.GaussianBlur(1.8))
    image = ajouter_bruit(image, 12, 60, 220, graine=3)
    return ImageEnhance.Contrast(image).enhance(0.45)


def creer_pdf_scans(chemin, dossier):
    """PDF de 3 pages contenant SEULEMENT des images (aucun texte PDF) : tout passe par l'OCR."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(chemin), pagesize=A4)
    largeur_page, hauteur_page = A4
    for numero, lignes in enumerate(PAGES_PDF, start=1):
        chemin_image = dossier / f"_page{numero}.png"
        image_de_lignes(lignes).save(chemin_image)
        pdf.drawImage(str(chemin_image), 50, hauteur_page - 60 - 200, width=largeur_page - 100, height=200,
                      preserveAspectRatio=True, anchor="nw")
        pdf.showPage()
    pdf.save()
    # Les images intermédiaires ne servent plus : le PDF les contient.
    for numero in range(1, len(PAGES_PDF) + 1):
        (dossier / f"_page{numero}.png").unlink()


def creer_scans():
    dossier = RACINE / "scans"
    dossier.mkdir(parents=True, exist_ok=True)
    ecrire_texte(dossier / "verite.txt", "\n".join(LIGNES_SCAN) + "\n")
    propre = image_de_lignes(LIGNES_SCAN)
    for niveau in range(NB_NIVEAUX_SCAN):
        degrader(propre.copy(), niveau).save(dossier / f"niveau{niveau}.png")
    creer_pdf_scans(dossier / "scans_3p.pdf", dossier)
    ecrire_json(dossier / "verite_pdf.json", ["\n".join(lignes) for lignes in PAGES_PDF])
    print("scans/ : verite.txt, niveau0.png à niveau4.png, scans_3p.pdf (3 pages d'images), verite_pdf.json")


# ---------------------------------------------------------------------------
# B4 : documents à défauts plantés
# ---------------------------------------------------------------------------
# Marqueurs dans le texte source :
#   [F:faux|juste]  faute : le document contient « faux », le texte corrigé « juste » ;
#   [I:passage]     incohérence : « passage » contredit un passage antérieur ;
#   [M:passage]     manque : phrase coupée, annonce sans suite ou nombre sans unité.
# Le marqueur entoure SEULEMENT le ou les mots en cause (« offre » et non « offre plus »).
# L'extrait attendu est calculé par le code (voir extrait_minimal) : le texte du
# marqueur s'il est unique dans le document, sinon le plus court segment qui le
# contient et qui est unique.
# Les phrases sans marqueur ont été relues : aucune ne doit pouvoir être signalée
# à juste titre (pas de tournure télégraphique, d'accord ambigu, de mot à double sens).

DOCUMENTS_DEFAUTS = {
    "fautes_1.txt": ("fautes", [
        "La bibliothèque municipale de Valmont a rouvert ses portes en septembre après huit mois de travaux.",
        "Les nouveaux rayonnages, installés au premier étage par une entreprise locale, [F:offre|offrent] plus de place aux romans.",
        "L'espace jeunesse a été entièrement repensé pour accueillir les classes de l'école voisine.",
        "Chaque mercredi, une animatrice lit des contes [F:a|à] voix haute pour les plus petits.",
        "Le fonds documentaire compte désormais 18 000 ouvrages et 2 400 disques.",
        "Les lecteurs peuvent réserver leurs livres en ligne et les retirer à l'accueil.",
        "La directrice présente [F:ces|ses] remerciements à toute l'équipe.",
        "Les horaires d'ouverture ont été [F:élargit|élargis] le samedi matin.",
        "Une fête d'inauguration est prévue le 14 octobre à partir de 15 heures.",
    ]),
    "fautes_2.txt": ("fautes", [
        "Le club de randonnée des Trois Vallées compte cette année 85 adhérents.",
        "Les sorties ont lieu un dimanche sur deux, quel que soit le temps.",
        "Au printemps, les marcheurs sont [F:partit|partis] vers le plateau de Lente pour une boucle de 22 kilomètres.",
        "Le parcours [F:et|est] balisé en jaune et ne présente aucune difficulté technique.",
        "Les guides bénévoles connaissent la région depuis longtemps et partagent volontiers leur expérience.",
        "Une sortie de nuit a été organisée en juillet pour observer les étoiles.",
        "La [F:securite|sécurité] reste la priorité : chaque groupe emporte une trousse de secours.",
        "Les cotisations servent à financer l'assurance et le matériel commun.",
        "Les enfants de moins de douze ans doivent être accompagnés d'un adulte.",
        "Les photos des randonnées, prises par plusieurs membres du bureau, [F:est publiée|sont publiées] chaque mois sur le site internet du club.",
    ]),
    "fautes_3.txt": ("fautes", [
        "Le gymnase Jean-Moulin sera fermé du 3 au 28 février pour des travaux de rénovation.",
        "La toiture, abîmée par les orages de l'été dernier, doit être entièrement refaite.",
        "Les vestiaires [F:on|ont] également besoin d'une remise en état.",
        "Les associations sportives qui utilisent la salle [F:a été prévenue|ont été prévenues] par courrier.",
        "Pendant la fermeture, les entraînements auront lieu dans la salle polyvalente du collège.",
        "Le coût total des travaux est estimé à 180 000 euros.",
        "Les travaux ont été [F:confié|confiés] à deux entreprises de la commune.",
        "Un nouvel [F:eclairage|éclairage] permettra de réduire la consommation d'électricité.",
        "La région finance une partie du chantier dans le cadre de son programme d'aide aux équipements sportifs.",
        "La réouverture est prévue le lundi 3 mars.",
    ]),
    "fautes_4.txt": ("fautes", [
        "Le marché de producteurs se tient chaque samedi matin sur la place de l'Église.",
        "Environ vingt exposants y vendent des fruits, des légumes, du fromage et du pain.",
        "Tous les produits proposés [F:vient|viennent] de fermes situées à moins de 40 kilomètres.",
        "Les clients apprécient le contact direct avec ceux qui cultivent [F:ses|ces] légumes.",
        "Le marché a été créé en 2015 à l'initiative de quatre agriculteurs.",
        "Depuis, il [F:à|a] beaucoup grandi.",
        "Les emballages en plastique y sont interdits depuis l'an dernier.",
        "Un stand de dégustation [F:et|est] tenu chaque mois par un producteur différent.",
        "La mairie envisage d'ouvrir un second marché le mercredi après-midi.",
    ]),
    "fautes_5.txt": ("fautes", [
        "Le conseil municipal des jeunes s'est réuni pour la première fois le 9 novembre.",
        "Il rassemble vingt collégiens élus par leurs camarades pour deux ans.",
        "Les jeunes élus ont [F:choisit|choisi] trois priorités pour leur mandat.",
        "La première concerne la propreté des abords du collège.",
        "La deuxième porte sur la création d'une piste cyclable [F:a|à] l'entrée de la ville.",
        "La troisième vise à organiser une collecte de jouets avant les fêtes.",
        "Les propositions, présentées au maire au cours d'une séance publique, [F:a|ont] reçu un accueil favorable.",
        "Le budget alloué au conseil des jeunes s'élève à 5 000 euros par an.",
        "Les élus se [F:reunissent|réunissent] une fois par mois dans la salle du conseil.",
    ]),
    "incoherences_1.txt": ("incoherences", [
        "Le festival Les Nuits du Lac se déroulera du 12 au 14 juillet au bord du lac de Serre.",
        "Trois scènes accueilleront une trentaine de groupes venus de toute la région.",
        "La billetterie ouvrira le 1er mai sur le site internet du festival.",
        "Le pass trois jours coûte 45 euros et l'entrée pour une seule soirée coûte 20 euros.",
        "Un service de navettes reliera la gare au lieu du festival toutes les vingt minutes.",
        "Les organisateurs attendent environ 6 000 spectateurs sur l'ensemble des trois jours.",
        "Le camping gratuit ouvrira la veille du festival.",
        "Cent bénévoles environ assureront l'accueil, la buvette et le nettoyage.",
        "Rendez-vous donc du [I:19 au 21] juillet pour cette nouvelle édition.",
        "Avec un pass trois jours à [I:55] euros, le festival reste accessible à tous.",
    ]),
    "incoherences_2.txt": ("incoherences", [
        "L'entreprise Martin Menuiserie, dirigée par Claire Martin, s'installe dans de nouveaux locaux.",
        "Le nouvel atelier, situé dans la zone des Glaisins, offre une surface de 1 200 mètres carrés.",
        "Le déménagement aura lieu pendant la fermeture estivale, en août.",
        "Les douze salariés de l'entreprise ont participé à l'aménagement des postes de travail.",
        "Une nouvelle machine de découpe numérique sera livrée à l'automne.",
        "Elle permettra de traiter des commandes plus importantes pour les collectivités.",
        "L'entreprise prévoit de recruter deux apprentis à la rentrée.",
        "Les clients pourront visiter l'atelier lors d'une journée portes ouvertes.",
        "La dirigeante, [I:Sophie] Martin, présentera les nouveaux équipements aux visiteurs.",
        "Avec ses [I:quinze] salariés, Martin Menuiserie reste une entreprise à taille humaine.",
    ]),
    "incoherences_3.txt": ("incoherences", [
        "Les élèves de quatrième partiront en voyage scolaire à Barcelone du 4 au 8 avril.",
        "Le groupe compte 52 élèves et 5 accompagnateurs.",
        "Le trajet se fera en car, avec une étape à Montpellier à l'aller.",
        "Les élèves seront hébergés dans des familles d'accueil, par groupes de deux.",
        "Au programme : visite de la Sagrada Família, du parc Güell et du musée Picasso.",
        "Une journée sera consacrée à un échange avec un collège de la ville.",
        "Le coût du séjour est de 380 euros par élève, dont une partie est prise en charge par le foyer socio-éducatif du collège.",
        "Une réunion d'information pour les familles aura lieu le 12 mars à 18 heures.",
        "Les [I:48] élèves inscrits devront rendre leur autorisation de sortie avant le départ.",
        "Le retour au collège est prévu le [I:10] avril en fin d'après-midi.",
    ]),
    "manques_1.txt": ("manques", [
        "La cantine de l'école primaire servira des repas entièrement bio à partir de janvier.",
        "Ce changement a été décidé après une consultation des parents d'élèves.",
        # Annonce sans suite : c'est la phrase entière qui promet ce qui manque.
        "[M:Deux raisons ont motivé ce choix :]",
        "Le prix du repas restera inchangé pour les familles.",
        "La commune prendra en charge un surcoût estimé à [M:15 000] par an.",
        "Les menus seront affichés chaque lundi à l'entrée de l'école.",
        "Une diététicienne veillera à l'équilibre des repas.",
        # Phrase coupée : le marqueur entoure le dernier mot, là où la phrase s'arrête.
        "Les enfants pourront aussi participer à des ateliers sur le goût, qui auront lieu pendant [M:les]",
        "Le bilan de cette nouvelle organisation sera présenté en juin.",
    ]),
    "manques_2.txt": ("manques", [
        "La piscine intercommunale rouvrira le 2 septembre après sa vidange annuelle.",
        "Les horaires d'ouverture au public changent pour la nouvelle saison.",
        "Le bassin sportif sera ouvert de 7 heures à 21 heures en semaine.",
        "Le bassin d'apprentissage accueillera les écoles le matin et [M:les]",
        "Le tarif de l'entrée adulte passe à [M:4,50].",
        "Des cours d'aquagym seront proposés le mardi soir et le jeudi soir.",
        "[M:Les nouveautés de la saison sont les suivantes :]",
        "Le port du bonnet de bain reste obligatoire dans tous les bassins.",
        "Le parking de la piscine sera agrandi au printemps.",
    ]),
    "manques_3.txt": ("manques", [
        "La collecte des déchets ménagers change d'organisation à partir du 1er mars.",
        "Les ordures ménagères seront ramassées le lundi et le jeudi.",
        "Le bac jaune, réservé aux emballages, sera collecté une semaine [M:sur]",
        "Chaque foyer recevra un calendrier dans sa boîte aux lettres.",
        "La déchetterie de la commune est ouverte du mardi au samedi.",
        "La taxe d'enlèvement des ordures ménagères s'élèvera à [M:112] par foyer.",
        "Un composteur sera remis gratuitement aux habitants qui en font la demande.",
        "[M:Trois consignes sont à respecter pour le tri :]",
        "Les encombrants sont collectés sur rendez-vous.",
    ]),
    "mixte_1.txt": ("mixte", [
        "La troupe de théâtre amateur Les Tréteaux prépare son nouveau spectacle pour le printemps.",
        "La pièce choisie est une comédie en trois actes écrite par un auteur de la région.",
        "Les répétitions ont lieu chaque jeudi soir dans la salle des fêtes.",
        "Les quatorze comédiens de la troupe se sont beaucoup [F:investit|investis] dans ce projet.",
        "Les costumes [F:on|ont] été cousus par les membres de l'atelier couture.",
        "La première représentation aura lieu le samedi 22 mars à 20 h 30.",
        "Les billets seront vendus au prix de 8 euros, et l'entrée sera gratuite pour les moins de douze ans.",
        "Les bénéfices serviront à financer l'achat d'un [M:nouveau]",
        "Le metteur en scène espère attirer au moins 300 spectateurs sur l'ensemble des représentations.",
        "Ne manquez pas la première, le samedi [I:29] mars à 20 h 30 !",
    ]),
    "mixte_2.txt": ("mixte", [
        "La médiathèque propose un atelier informatique destiné aux seniors.",
        "Les séances ont lieu le mardi de 14 heures à 16 heures.",
        "Chaque groupe compte au maximum 8 participants, pour un suivi personnalisé.",
        "Les participants apprennent [F:a|à] envoyer des courriels et à faire des démarches en ligne.",
        "L'animateur, un ancien professeur de mathématiques, [F:et|est] bénévole depuis trois ans.",
        "Des ordinateurs portables sont prêtés pendant les séances.",
        "L'inscription est gratuite mais obligatoire auprès de l'accueil.",
        "Les retours des participants sont très positifs.",
        "Comme les groupes sont limités à [I:12] personnes, il est conseillé de s'inscrire tôt.",
    ]),
    "propre_1.txt": ("propre", [
        "Le refuge des Collines accueille chaque année plus de 400 chiens et chats abandonnés.",
        "Il est géré par une association qui emploie quatre salariés et s'appuie sur une soixantaine de bénévoles.",
        "Les animaux sont soignés, vaccinés et identifiés avant d'être proposés à l'adoption.",
        "Les familles intéressées rencontrent d'abord un membre de l'équipe pour préciser leur projet.",
        "Une visite au refuge permet ensuite de faire connaissance avec l'animal.",
        "Les frais d'adoption s'élèvent à 150 euros pour un chien et à 90 euros pour un chat.",
        "Ils couvrent une partie des soins vétérinaires reçus par l'animal.",
        "Le refuge organise une journée portes ouvertes le premier samedi de chaque mois.",
        "Les dons de nourriture et de couvertures sont toujours les bienvenus.",
    ]),
    "propre_2.txt": ("propre", [
        "La ville met en place des vélos en libre-service à partir du 15 avril.",
        "Vingt stations seront réparties dans le centre et près des deux gares.",
        "Chaque station pourra accueillir entre dix et quinze vélos.",
        "Sur l'ensemble de la flotte, un vélo sur trois sera équipé d'une assistance électrique.",
        "L'abonnement annuel coûtera 30 euros, et la première demi-heure de chaque trajet sera gratuite.",
        "Les vélos pourront être empruntés avec une carte de transport ou une application mobile.",
        "Une équipe de quatre techniciens assurera l'entretien et le rééquilibrage des stations.",
        "Le service sera évalué au bout d'un an d'exploitation.",
        "Si le bilan est positif, dix nouvelles stations pourraient être ajoutées dans les quartiers.",
    ]),
    "propre_3.txt": ("propre", [
        "La fête du quartier des Tilleuls aura lieu le dimanche 15 juin dans le square central.",
        "Elle est organisée par le comité de quartier avec le soutien de la mairie.",
        "Les festivités commenceront à 11 heures par un pique-nique partagé.",
        "L'après-midi, les enfants pourront participer à une course en sac et à un atelier de maquillage.",
        "Un concert de la fanfare municipale est prévu à 17 heures.",
        "Les habitants qui souhaitent tenir un stand doivent s'inscrire avant le 1er juin.",
        "En cas de pluie, la fête se déroulera dans le gymnase voisin.",
        "Le comité remercie par avance tous les bénévoles qui aideront à l'installation.",
    ]),
    # Pièges : style maladroit (répétitions, lourdeurs, phrases longues, tournures
    # familières, nominalisations) mais langue CORRECTE et sans règle subtile.
    # Aucune modification n'est attendue : seul le style est mauvais.
    "piege_1.txt": ("piege", [
        "La réunion de la copropriété s'est tenue le mardi 5 mars, et la réunion a duré deux heures, ce qui est une durée assez longue pour une réunion.",
        "Beaucoup de copropriétaires étaient là, et il y avait aussi des copropriétaires qui avaient donné un pouvoir à un voisin.",
        "Le syndic a présenté les comptes, puis le syndic a présenté le budget, puis le syndic a répondu aux questions.",
        "La réalisation de la vérification des comptes par le conseil syndical a permis la validation de ces comptes par l'assemblée.",
        "Pour le ravalement, en fait, tout le monde était d'accord, donc ça a été voté assez vite.",
        "Les travaux de ravalement commenceront au printemps, et les travaux de ravalement dureront environ trois mois, d'après ce que l'entreprise a dit au syndic.",
        "La réparation de l'ascenseur a coûté deux mille euros, et ce montant a été jugé raisonnable par la plupart des personnes présentes à la réunion.",
        "Pour le local à vélos, il a été décidé de l'agrandir, mais rien n'a été décidé sur la manière de le faire.",
        "La prochaine réunion, qui sera la dernière réunion de l'année, aura lieu en décembre.",
    ]),
    "piege_2.txt": ("piege", [
        "Il est porté à la connaissance de l'ensemble du personnel que la cafétéria sera fermée lundi.",
        "Cette fermeture, qui est une fermeture exceptionnelle, est due à des travaux de peinture.",
        "La prise de la décision de fermeture a été faite après la consultation de l'équipe d'entretien.",
        "Les agents qui le souhaitent pourront déjeuner dans la salle de réunion du rez-de-chaussée, et cette salle sera ouverte de midi à quatorze heures, ce qui laisse le temps de déjeuner.",
        "Des chaises supplémentaires y ont été apportées ce matin par l'équipe technique.",
        "Bon, ce n'est pas idéal, mais c'est une solution simple et pas chère.",
        "Les personnes qui ont des questions peuvent s'adresser au secrétariat, qui répondra à leurs questions.",
        "Nous vous remercions par avance de votre compréhension, et nous vous remercions aussi de votre patience.",
        "La cafétéria rouvrira normalement mardi à 7 h 30.",
    ]),
}

MARQUEUR = re.compile(r"\[(F|I|M):([^\]|]+)(?:\|([^\]]+))?\]")
CATEGORIES = {"F": "faute", "I": "incoherence", "M": "manque"}
PONCTUATION_FINALE = ".,;:!?"


def developper(paragraphes):
    """Renvoie (texte du document, texte corrigé, défauts) à partir des paragraphes marqués.

    Chaque défaut garde la position (début, fin) de son marqueur dans le texte du document,
    pour pouvoir ensuite calculer l'extrait attendu le plus court.
    """
    morceaux_document, morceaux_corriges, defauts = [], [], []
    position = 0  # position du début du paragraphe courant dans le texte du document
    for paragraphe in paragraphes:
        document, corrige, dernier = "", "", 0
        for marqueur in MARQUEUR.finditer(paragraphe):
            lettre, texte, juste = marqueur.groups()
            avant = paragraphe[dernier:marqueur.start()]
            document += avant
            corrige += avant
            debut = position + len(document)
            defauts.append({"categorie": CATEGORIES[lettre], "debut": debut, "fin": debut + len(texte)})
            document += texte
            corrige += juste if lettre == "F" else texte
            dernier = marqueur.end()
        morceaux_document.append(document + paragraphe[dernier:])
        morceaux_corriges.append(corrige + paragraphe[dernier:])
        # + 2 : les paragraphes sont séparés par une ligne vide (« \n\n »).
        position += len(morceaux_document[-1]) + 2
    return "\n\n".join(morceaux_document), "\n\n".join(morceaux_corriges), defauts


def mots_du_paragraphe(texte, debut, fin):
    """Positions (début, fin) des mots du paragraphe qui contient [debut, fin)."""
    # Un extrait ne doit jamais déborder sur un autre paragraphe (= un autre bloc).
    haut = texte.rfind("\n\n", 0, debut)
    haut = 0 if haut == -1 else haut + 2
    bas = texte.find("\n\n", fin)
    bas = len(texte) if bas == -1 else bas
    return [(m.start() + haut, m.end() + haut) for m in re.finditer(r"\S+", texte[haut:bas])]


def extrait_minimal(texte, debut, fin):
    """Plus court segment qui contient [debut, fin) et n'apparaît qu'UNE fois dans le texte.

    On essaie d'abord le marqueur seul, puis on ajoute des mots voisins
    (à gauche, à droite) un par un, jusqu'à obtenir un segment unique.
    """
    mots = mots_du_paragraphe(texte, debut, fin)
    a_gauche = [m for m in mots if m[1] <= debut]
    a_droite = [m for m in mots if m[0] >= fin]
    for ajoutes in range(len(a_gauche) + len(a_droite) + 1):
        candidats = []
        for nb_gauche in range(ajoutes + 1):
            nb_droite = ajoutes - nb_gauche
            if nb_gauche > len(a_gauche) or nb_droite > len(a_droite):
                continue
            gauche = a_gauche[-nb_gauche][0] if nb_gauche else debut
            droite = a_droite[nb_droite - 1][1] if nb_droite else fin
            segment = texte[gauche:droite]
            # Un mot ajouté à droite peut porter une ponctuation (« plus, ») : on la retire
            # si le segment reste unique sans elle.
            if nb_droite and texte.count(segment.rstrip(PONCTUATION_FINALE)) == 1:
                segment = segment.rstrip(PONCTUATION_FINALE)
            if texte.count(segment) == 1:
                candidats.append(segment)
        if candidats:
            return min(candidats, key=len)
    raise AssertionError(f"aucun extrait unique autour de « {texte[debut:fin]} »")


def verifier_defauts(nom, texte, defauts, nb_paragraphes):
    """Garde-fous : 8 à 15 paragraphes, chaque extrait présent UNE seule fois."""
    assert 8 <= nb_paragraphes <= 15, f"{nom} : {nb_paragraphes} paragraphes"
    for defaut in defauts:
        assert texte.count(defaut["extrait_attendu"]) == 1, f"{nom} : extrait non unique {defaut}"
    assert "[" not in texte and "]" not in texte, f"{nom} : marqueur mal formé"


def calculer_extraits(texte, defauts):
    """Remplace les positions des marqueurs par l'extrait attendu le plus court."""
    return [{"categorie": d["categorie"], "extrait_attendu": extrait_minimal(texte, d["debut"], d["fin"])}
            for d in defauts]


def creer_defauts():
    dossier = RACINE / "defauts"
    dossier.mkdir(parents=True, exist_ok=True)
    verite = {}
    totaux = {"faute": 0, "incoherence": 0, "manque": 0}
    for nom, (genre, paragraphes) in DOCUMENTS_DEFAUTS.items():
        texte, corrige, positions = developper(paragraphes)
        defauts = calculer_extraits(texte, positions)
        verifier_defauts(nom, texte, defauts, len(paragraphes))
        ecrire_texte(dossier / nom, texte + "\n")
        entree = {"genre": genre, "defauts": defauts}
        # Texte corrigé attendu : pour les documents à fautes, et pour les pièges (inchangé).
        if any(d["categorie"] == "faute" for d in defauts) or genre == "piege":
            entree["texte_corrige"] = corrige
        verite[nom] = entree
        for defaut in defauts:
            totaux[defaut["categorie"]] += 1
    ecrire_json(dossier / "verite_defauts.json", verite)
    genres = {}
    for genre, _ in DOCUMENTS_DEFAUTS.values():
        genres[genre] = genres.get(genre, 0) + 1
    print(f"defauts/ : {len(verite)} documents {genres} ; défauts plantés : {totaux}")


# ---------------------------------------------------------------------------
# B5 : rapports sans défaut
# ---------------------------------------------------------------------------

RAPPORTS = {
    "rapport_ecole.txt": {
        "paragraphes": [
            "L'école Jules-Ferry, construite en 1968, accueille aujourd'hui 210 élèves répartis en neuf classes.",
            "Le bâtiment n'avait jamais fait l'objet d'une rénovation énergétique d'ensemble.",
            "Sa consommation de chauffage atteignait 180 kWh par mètre carré et par an, soit près du double de la moyenne des écoles récentes.",
            "La commune a donc décidé d'engager des travaux importants pendant l'été.",
            "Les murs ont été isolés par l'extérieur et toutes les fenêtres ont été remplacées.",
            "L'ancienne chaudière au fioul a laissé place à une pompe à chaleur.",
            "Des panneaux solaires d'une surface de 120 mètres carrés ont été posés sur le toit du préau.",
            "Le chantier a coûté 650 000 euros, dont la moitié a été financée par l'État et la région.",
            "Après un premier hiver, la consommation de chauffage a baissé de 45 %.",
            "La température dans les classes est désormais plus stable, selon les enseignants.",
            "Les économies réalisées sur la facture d'énergie sont estimées à 28 000 euros par an.",
            "La commune envisage d'appliquer la même démarche à la salle des fêtes.",
        ],
        "parties": [("Contexte du bâtiment", "B1"), ("Travaux réalisés", "B5"), ("Résultats", "B9")],
        "faits_cles": ["210 élèves", "180 kWh", "120 mètres carrés", "650 000 euros", "45 %", "28 000 euros"],
    },
    "rapport_bus.txt": {
        "paragraphes": [
            "La ligne de bus 7 relie la gare au nouveau quartier des Prés depuis septembre dernier.",
            "Elle dessert 14 arrêts sur un parcours de 9 kilomètres.",
            "Les bus circulent de 6 heures à 21 heures, avec un passage toutes les 15 minutes aux heures de pointe.",
            "Au cours de la première année, la ligne a transporté 310 000 voyageurs.",
            "La fréquentation a nettement augmenté à partir de janvier, après l'ouverture du lycée.",
            "Les lycéens représentent désormais près d'un tiers des usagers.",
            "Le taux de ponctualité s'établit à 92 %, un résultat jugé satisfaisant.",
            "Quelques retards ont été constatés le samedi, en raison des travaux du centre-ville.",
            "La communauté de communes souhaite prolonger la ligne jusqu'à la zone d'activités.",
            "Ce prolongement ajouterait quatre arrêts et coûterait 1,2 million d'euros.",
            "Deux bus électriques doivent par ailleurs remplacer les véhicules les plus anciens.",
            "Une enquête auprès des usagers sera menée au printemps pour préparer ces évolutions.",
        ],
        "parties": [("Présentation de la ligne", "B1"), ("Fréquentation", "B4"), ("Perspectives", "B9")],
        "faits_cles": ["14 arrêts", "9 kilomètres", "15 minutes", "310 000 voyageurs", "92 %", "1,2 million d'euros"],
    },
    "rapport_football.txt": {
        "paragraphes": [
            "Le club de football de Saint-Rémy a enregistré 340 licenciés cette saison, un record depuis sa création.",
            "Les équipes de jeunes rassemblent à elles seules 220 joueurs et joueuses.",
            "La section féminine, créée il y a trois ans, compte maintenant deux équipes.",
            "Le club s'appuie sur 35 éducateurs bénévoles, dont huit sont diplômés.",
            "L'équipe première a terminé à la deuxième place de son championnat départemental.",
            "Elle a marqué 58 buts en 22 matchs, la meilleure attaque de sa poule.",
            "Les moins de 15 ans ont atteint les demi-finales de la coupe régionale.",
            "Le tournoi de Pentecôte a réuni 48 équipes venues de toute la région.",
            "Le budget annuel du club s'élève à 95 000 euros.",
            "Les cotisations en couvrent environ 40 %, le reste provenant des partenaires et de la commune.",
            "La buvette et le loto d'hiver ont rapporté ensemble près de 12 000 euros.",
            "Le club espère obtenir un terrain synthétique d'ici deux ans.",
        ],
        "parties": [("Effectifs", "B1"), ("Résultats sportifs", "B5"), ("Finances", "B9")],
        "faits_cles": ["340 licenciés", "220 joueurs", "58 buts", "48 équipes", "95 000 euros", "12 000 euros"],
    },
    "rapport_tourisme.txt": {
        "paragraphes": [
            "L'office de tourisme de la vallée a accueilli 52 000 visiteurs au cours de l'été.",
            "Ce chiffre est en hausse par rapport à l'année précédente, grâce à une météo favorable.",
            "Les visiteurs étrangers, surtout belges et néerlandais, représentent 18 % du total.",
            "La durée moyenne de séjour s'établit à 4 nuits.",
            "La vallée compte 1 450 lits touristiques, répartis entre hôtels, campings et gîtes.",
            "Le taux d'occupation des hôtels a atteint 81 % en août.",
            "Les campings ont été complets pendant les deux premières semaines d'août.",
            "Plusieurs gîtes ont ouvert cette année dans d'anciennes fermes rénovées.",
            "L'office de tourisme a balisé 35 kilomètres de nouveaux sentiers de randonnée.",
            "Une application mobile présente désormais les principaux sites de la vallée.",
            "Une campagne de promotion a été menée dans trois salons du tourisme.",
            "Pour l'hiver, l'office prépare un programme de visites des fermes et des ateliers d'artisans.",
        ],
        "parties": [("Fréquentation", "B1"), ("Hébergement", "B5"), ("Actions de l'office", "B9")],
        "faits_cles": ["52 000 visiteurs", "18 %", "4 nuits", "1 450 lits", "81 %", "35 kilomètres"],
    },
}


def creer_rapports():
    dossier = RACINE / "rapports"
    dossier.mkdir(parents=True, exist_ok=True)
    verite = {}
    for nom, rapport in RAPPORTS.items():
        texte = "\n\n".join(rapport["paragraphes"])
        assert len(rapport["paragraphes"]) == 12, nom
        assert len(rapport["faits_cles"]) == 6, nom
        for fait in rapport["faits_cles"]:
            assert fait in texte, f"{nom} : fait clé absent « {fait} »"
        ecrire_texte(dossier / nom, texte + "\n")
        verite[nom] = {
            "parties": [{"theme": theme, "premier_bloc": bloc} for theme, bloc in rapport["parties"]],
            "faits_cles": rapport["faits_cles"],
        }
    ecrire_json(dossier / "verite_rapports.json", verite)
    print(f"rapports/ : {len(verite)} rapports de 12 paragraphes, 6 faits clés chacun, verite_rapports.json")


# ---------------------------------------------------------------------------
# B6 : robustesse
# ---------------------------------------------------------------------------


def octets_au_hasard(nombre, graine):
    hasard = random.Random(graine)
    return bytes(hasard.randrange(256) for _ in range(nombre))


def creer_robustesse():
    from openpyxl import Workbook

    dossier = RACINE / "robustesse"
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers = {
        "vide.txt": b"",
        "espaces.txt": b"   \n\n \t  \n   \n",
        "binaire.txt": octets_au_hasard(2000, 1),
        # Texte ASCII lisible, mais avec quelques octets nuls : doit être refusé comme binaire.
        "binaire_nul.txt": b"Un texte ASCII ordinaire" + bytes(3) + b" avec quelques octets nuls" + bytes(1) + b".",
        "tres_long.txt": ("Un très long paragraphe sans aucun retour à la ligne. " * 2000)[:60000].encode("utf-8"),
        "emojis.txt": "Bonjour 👋 tout le monde !\n\nLa fête 🎉 aura lieu samedi ☀️.\n\nMerci 🙏".encode("utf-8"),
        "une_colonne.csv": "Ville\nLyon\nParis\nNantes\nLille\n".encode("utf-8"),
        "entetes_seuls.csv": "Nom;Age;Ville\n".encode("utf-8"),
        "pointvirgule.csv": "Nom;Montant;Ville\nDupont;12,5;Lyon\nMartin;1 200,00;Paris\nBernard;7;Nantes\n".encode("utf-8"),
        "pdf_corrompu.pdf": b"%PDF-1.4\n" + octets_au_hasard(3000, 2),
        "image_corrompue.png": b"\x89PNG\r\n\x1a\n" + octets_au_hasard(3000, 3),
        "docx_corrompu.docx": b"PK\x03\x04" + octets_au_hasard(3000, 4),
        "sans_extension": "Un texte dans un fichier sans extension.".encode("utf-8"),
        "é accentué.txt": "Un fichier au nom accentué.\n\nIl doit être lu normalement.".encode("utf-8"),
        # Ancien format Excel (en-tête OLE suivi d'octets au hasard) : non pris en charge.
        "ancien.xls": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + octets_au_hasard(3000, 5),
    }
    for nom, octets in fichiers.items():
        (dossier / nom).write_bytes(octets)
    # Classeur Excel dont l'unique feuille est vide.
    Workbook().save(dossier / "feuille_vide.xlsx")
    print(f"robustesse/ : {len(fichiers) + 1} fichiers")


def main():
    sys.stdout.reconfigure(errors="replace")
    RACINE.mkdir(exist_ok=True)
    creer_routage()
    creer_tableaux()
    creer_scans()
    creer_defauts()
    creer_rapports()
    creer_robustesse()
    print(f"Jeu de test écrit dans {RACINE.name}/")


if __name__ == "__main__":
    main()
