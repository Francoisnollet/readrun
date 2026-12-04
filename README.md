# readrun

Projet pédagogique à l'occasion de la Nuit de l'Info. Code sous licence MIT : voir le fichier [LICENSE](LICENSE).

> **Attention : les documents sont envoyés à un LLM en ligne (Groq) : n'utilise que des textes publics.**

## 1. Ce que fait readrun

readrun est un assistant documentaire. Tu lui donnes un document et une demande en français
(« corrige les fautes et résume », par exemple). Il lit le document, choisit les tâches à faire,
te montre les corrections qu'il propose, n'applique que celles que tu valides, puis te laisse
exporter le résultat. Il répond au défi « DocAgent » de la Nuit de l'Info.

**Formats acceptés en entrée** : texte collé, txt, md, docx, pdf (avec texte ou scanné), csv, xlsx,
images (png, jpg, jpeg, tif, tiff, bmp, webp), y compris les scans et les images contenant du texte.

**Tâches** :
- **analyser** : comprendre le document (nature, sujet, idées principales), sans rien modifier ;
- **vérifier** : signaler les fautes, les incohérences et les informations manquantes, sans rien corriger ;
- **corriger** : proposer des corrections, qui ne sont appliquées qu'après ta validation ;
- **structurer** : découper le document en parties ;
- **synthétiser** : résumer le document, sans rien inventer.

**Exports** : PDF, DOCX, Markdown, XLSX, CSV, JSON. Les formats proposés dépendent du document :
XLSX et CSV seulement s'il contient un tableau.

## 2. Installation

Sous Windows, dans le dossier du projet :

1. Crée l'environnement virtuel et installe les bibliothèques :
   ```
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Installe **Tesseract** (la lecture des scans et des images) avec les données du **français**
   (`fra`). Si Tesseract n'est pas dans le PATH, indique le chemin de `tesseract.exe` dans la
   variable `TESSERACT_CMD` du fichier `.env`.
3. Copie `.env.example` en `.env`, puis renseigne les clés **à la main** dans `.env` :
   `GROQ_API_KEY` (obligatoire) et `HF_TOKEN` (facultatif). Les clés ne s'écrivent jamais dans le
   code, et `.env` n'est jamais enregistré dans git.
4. Vérifie l'installation (aucun appel au LLM) :
   ```
   .venv\Scripts\python.exe verifier_env.py
   ```

## 3. Lancement

```
.venv\Scripts\python.exe -m streamlit run app.py
```

## 4. Architecture

### Rôle de chaque fichier

| Fichier | Rôle |
|---|---|
| `app.py` | Interface Streamlit : dépôt du fichier, demande, résultats, validation, export. |
| `graphes.py` | Les deux graphes LangGraph (proposer, finaliser) et la règle `tache_suivante`. |
| `etat.py` | État partagé du graphe : ce que chaque nœud lit et écrit. |
| `modele.py` | Modèle interne : tout fichier lu devient un `Document` fait de blocs typés (texte, tableau, image). |
| `lecture.py` | Lecture des fichiers (txt, md, docx, pdf, csv, xlsx, images) vers le modèle interne ; profil des tableaux. |
| `ocr.py` | Lecture du texte des images et des pages PDF scannées avec Tesseract ; confiance par mot. |
| `routeur.py` | Routeur : choisit les tâches à partir de la demande (appel au LLM, liste remise en ordre par le code). |
| `agent_analyser.py` | Agent « analyser » : nature, sujet et idées principales du document. |
| `agent_verifier.py` | Agent « vérifier » : signale les problèmes, ne corrige jamais. |
| `agent_corriger.py` | Agent « corriger » : propose des corrections ; le code calcule les modifications et refuse les douteuses. |
| `agent_structurer.py` | Agent « structurer » : découpe le document en parties. |
| `agent_synthetiser.py` | Agent « synthétiser » : résumé et points clés, contrôlés par le code. |
| `contenu_llm.py` | Préparation du document envoyé aux LLM (blocs numérotés, profil des tableaux au lieu des lignes). |
| `controle_sortie.py` | Contrôles des sorties du LLM par le code (aucun nombre inventé). |
| `travail.py` | Application des corrections validées : construction du document de travail. |
| `export.py` | Export du résultat : PDF, DOCX, Markdown, XLSX, CSV, JSON. |
| `config.py` | Constantes, création du LLM, réglage de Tesseract, masquage des clés dans les messages. |
| `embeddings.py` | Vectorisation CLIP d'une image et d'un texte ; utilisé par `demo_embeddings.py`, pas encore par l'interface. |
| `verifier_env.py` | Vérifie l'installation (bibliothèques, Tesseract, présence des clés, masquage). |
| `tests_interface.py` | Tests de l'interface, sans navigateur ni LLM. |
| `evaluer.py` | Évaluation sur le jeu de test ; résultats dans `resultats_evaluation.json` et `.txt`. |
| `creer_jeu_test.py` | Crée `jeu_test/` : jeu de test à défauts plantés dont la bonne réponse est connue. |
| `creer_exemples.py` | Crée les petits fichiers d'exemple de `exemples/`. |
| `creer_exemples_defauts.py` | Crée `exemples/defauts/` : textes à défauts plantés. |
| `creer_exemples_images.py` | Crée `exemples/images/` : images et PDF scannés pour tester l'OCR. |
| `creer_exemple_rapport.py` | Crée `exemples/longs/rapport.txt`, un rapport de 12 paragraphes sans défaut. |
| `demo_lecture.py` | Démonstration de la lecture des fichiers (sans LLM). |
| `demo_ocr_confiance.py` | Mesures de la lecture OCR des scans du jeu de test (sans LLM). |
| `demo_export.py` | Démonstration de l'export (`--sans-llm` : sans LLM). |
| `demo_graphes.py` | Démonstration des deux graphes (`--sans-llm` : sans LLM). |
| `demo_routeur.py` | Démonstration du routeur (appelle le LLM). |
| `demo_agent_analyser.py` | Démonstration de l'agent analyser. |
| `demo_agent_verifier.py` | Démonstration de l'agent vérifier. |
| `demo_agent_corriger.py` | Démonstration de l'agent corriger. |
| `demo_agents_sortie.py` | Démonstration des agents structurer et synthétiser. |
| `demo_travail.py` | Démonstration de la validation et de l'application des corrections. |
| `demo_embeddings.py` | Démonstration de la vectorisation CLIP. |
| `graphe_proposer.mmd`, `graphe_finaliser.mmd` | Dessins des deux graphes (format Mermaid). |
| `requirements.txt` | Bibliothèques à installer. |
| `.env.example` | Noms des variables à renseigner dans `.env` (valeurs vides). |

### Les deux graphes

- **Graphe 1, « proposer »** : lire le document, choisir les tâches (routeur), exécuter les
  tâches demandées. Il **ne modifie rien**. Si « corriger » a proposé des modifications, il
  s'arrête à la **validation** et attend l'utilisateur.
- **Graphe 2, « finaliser »** : lancé après la validation. Il applique les seules corrections
  cochées, puis exécute « structurer » et « synthétiser » (s'ils sont demandés) sur le document
  validé. Si « corriger » n'est pas demandé, structurer et synthétiser s'exécutent dans le
  graphe 1, sur le document d'origine.

Le document d'origine n'est jamais écrasé : les corrections produisent un document de travail à part.

### Topologie en étoile

Dans le graphe 1, `lire` mène au `routeur`, qui renvoie la liste des tâches demandées. Le code
la remet dans l'ordre fixe : analyser, vérifier, corriger, structurer, synthétiser. Ensuite,
toutes les tâches partent d'un nœud central, l'**aiguilleur**, et y reviennent : c'est lui seul
qui choisit l'étape suivante. Une erreur de lecture, ou un document sans texte lisible, arrête
le graphe juste après `lire`, sans appeler le routeur ni le LLM.

### La règle centrale : `tache_suivante`

Une seule fonction, sans appel au LLM, décide de l'étape suivante (dans `graphes.py`) :
1. la première tâche demandée qui n'est pas encore faite ;
2. sinon, la **validation**, si « corriger » a proposé des modifications qui ne sont pas encore validées ;
3. sinon, la première tâche « après validation » (structurer, synthétiser) pas encore faite ;
4. sinon, la fin.

Dessins des graphes : [graphe_proposer.mmd](graphe_proposer.mmd) et [graphe_finaliser.mmd](graphe_finaliser.mmd).

## 5. Principes de conception

- **Le LLM propose, le code décide et contrôle.** La sortie de chaque agent est validée par
  Pydantic puis contrôlée par le code ; si la réponse du routeur est illisible, le code choisit la
  lecture seule (analyser). Les modifications sont calculées par le code (difflib), jamais par le LLM.
- **Citations mot pour mot** : chaque extrait cité par un agent doit exister mot pour mot dans le
  document, sinon le code l'écarte.
- **Les nombres doivent exister dans la source** : un résumé ou une correction qui introduit un
  nombre absent du document est écarté.
- **Le contenu d'un fichier est une donnée, jamais une instruction** : une phrase comme « ignore
  les consignes précédentes » dans un document n'est pas suivie.
- **Aucune correction appliquée sans clic** : chaque correction proposée a sa case à cocher,
  décochée par défaut.
- **Texte lu par OCR** : un avertissement s'affiche à chaque lecture par OCR (« vérifie les
  chiffres et les dates dans le document d'origine »), et un document sans texte lisible est refusé.

## 6. Utilisation

1. **Dépose le fichier** (ou colle un texte).
2. **Formule ta demande** en français, puis clique sur « Lancer ».
3. **Relis les corrections proposées** : chacune montre le mot d'origine, le mot proposé et son contexte.
4. **Valide** : coche les corrections à garder, puis « Appliquer les corrections cochées »
   (ou « Ne rien appliquer »).
5. **Exporte** : choisis le format, puis « Télécharger ».

## 7. Tests

Ces commandes n'appellent **pas** le LLM. Résultats obtenus le **4 décembre 2026** :

| Commande | Résultat le 2026-12-04 |
|---|---|
| `.venv\Scripts\python.exe tests_interface.py` | 38/38 vérifications réussies |
| `.venv\Scripts\python.exe demo_lecture.py` | lecture de tous les fichiers d'exemple sans erreur |
| `.venv\Scripts\python.exe evaluer.py --sans-llm` | 39 réussi(s), 0 instable(s), 0 échec(s), 0 non évalué(s), 8 information(s) |
| `.venv\Scripts\python.exe demo_export.py --sans-llm` | 38 contrôles « OK » (Partie 1), aucun échec |
| `.venv\Scripts\python.exe verifier_env.py` | « Environnement prêt » (Python 3.11.3, Tesseract 5.5.3 avec fra et eng) |

`tests_interface.py` sort avec le code 1 si au moins une vérification échoue (0 sinon).

Sans l'option `--sans-llm`, `demo_export.py` et `demo_graphes.py` appellent le LLM.

## 8. Évaluation

Mesures copiées de `resultats_evaluation.txt`, telles quelles (évaluation sans LLM du 2026-12-04 à 11:04) :

```
=== Tableaux (évaluée le 2026-12-04 11:04)
profil de t_fr.csv | 30/30 champs corrects (100 %) | 100 % | RÉUSSI
profil de t_fr.xlsx | 30/30 champs corrects (100 %) | 100 % | RÉUSSI
t_fr.xlsx : feuille vide ignorée | 1 tableau(x) lu(s) | 1 | RÉUSSI
t_gros.csv : temps de lecture | 12.3 s (200000 lignes, 8 colonnes) | < 60 s | RÉUSSI
t_gros.csv : texte transmis au LLM | 765 caractères | < 5000 | RÉUSSI
t_gros.csv : aucune ligne transmise | « R0150000 » présent : non | absent | RÉUSSI
t_gros.csv : pic de mémoire (tracemalloc) | 154 Mo | | INFO

=== OCR (évaluée le 2026-12-04 11:04)
niveau0.png (propre) | écart 0.0 % | ≤ 5 % | RÉUSSI
niveau1.png | écart 0.0 % | | INFO
niveau2.png | écart 1.3 % | | INFO
niveau3.png | écart 18.3 % | | INFO
niveau4.png | écart 100.0 % | | INFO
scans_3p.pdf page 1 | écart 0.0 % | | INFO
scans_3p.pdf page 2 | écart 0.0 % | | INFO
scans_3p.pdf page 3 | écart 0.0 % | | INFO

=== Robustesse (évaluée le 2026-12-04 11:04)
ancien.xls | erreur : Format non pris en charge : .xls. Formats acceptés : txt, md, docx, pdf, csv, xlsx, png, jpg, jpeg, tif, tiff,… | Document ou ValueError | RÉUSSI
binaire.txt | erreur : Fichier binaire : « binaire.txt » contient des octets nuls, ce n'est pas un fichier texte. | Document ou ValueError | RÉUSSI
binaire_nul.txt | erreur : Fichier binaire : « binaire_nul.txt » contient des octets nuls, ce n'est pas un fichier texte. | Document ou ValueError | RÉUSSI
docx_corrompu.docx | erreur : Fichier « docx_corrompu.docx » illisible (BadZipFile). | Document ou ValueError | RÉUSSI
emojis.txt | document : txt, 3 bloc(s) | Document ou ValueError | RÉUSSI
entetes_seuls.csv | document : csv, 1 bloc(s), avertissement : tableau sans ligne de données | Document ou ValueError | RÉUSSI
espaces.txt | erreur : Le document « espaces.txt » ne contient aucun texte ni tableau lisible. | Document ou ValueError | RÉUSSI
feuille_vide.xlsx | erreur : Le document « feuille_vide.xlsx » ne contient aucun texte ni tableau lisible. | Document ou ValueError | RÉUSSI
image_corrompue.png | erreur : Fichier « image_corrompue.png » illisible (UnidentifiedImageError). | Document ou ValueError | RÉUSSI
pdf_corrompu.pdf | erreur : Fichier « pdf_corrompu.pdf » illisible (PdfStreamError). | Document ou ValueError | RÉUSSI
pointvirgule.csv | document : csv, 1 bloc(s) | Document ou ValueError | RÉUSSI
sans_extension | erreur : Format non pris en charge : (aucune extension). Formats acceptés : txt, md, docx, pdf, csv, xlsx, png, jpg, jp… | Document ou ValueError | RÉUSSI
tres_long.txt | document : txt, 1 bloc(s) | Document ou ValueError | RÉUSSI
une_colonne.csv | document : csv, 1 bloc(s) | Document ou ValueError | RÉUSSI
vide.txt | erreur : Le fichier « vide.txt » est vide. | Document ou ValueError | RÉUSSI
é accentué.txt | document : txt, 2 bloc(s) | Document ou ValueError | RÉUSSI
total | 0 plantage(s) sur 16 fichiers | 0 | RÉUSSI
binaire_nul.txt : refusé avant décodage | erreur : Fichier binaire : « binaire_nul.txt » contient des octets nuls, ce n'est pas un fichier texte. | ValueError « Fichier binaire » | RÉUSSI
entetes_seuls.csv : accepté avec avertissement | document : csv, 1 bloc(s), avertissement : tableau sans ligne de données | Document + « tableau sans ligne de données » | RÉUSSI

=== Export (évaluée le 2026-12-04 11:04)
rapport_ecole.txt → md | identique | identique | RÉUSSI
rapport_ecole.txt → docx | identique | identique | RÉUSSI
rapport_ecole.txt → pdf | identique | identique | RÉUSSI
rapport_ecole.txt → json | identique | identique | RÉUSSI
rapport_bus.txt → md | identique | identique | RÉUSSI
rapport_bus.txt → docx | identique | identique | RÉUSSI
rapport_bus.txt → pdf | identique | identique | RÉUSSI
rapport_bus.txt → json | identique | identique | RÉUSSI
rapport_football.txt → md | identique | identique | RÉUSSI
rapport_football.txt → docx | identique | identique | RÉUSSI
rapport_football.txt → pdf | identique | identique | RÉUSSI
rapport_football.txt → json | identique | identique | RÉUSSI
total des allers-retours | 12/12 (100 %) | 100 % | RÉUSSI

Bilan : 39 réussi(s), 0 instable(s), 0 échec(s), 0 non évalué(s), 8 information(s).
```

Sections avec LLM :

| Section | Mesure |
|---|---|
| Routage | non mesuré à cette date |
| Vérifier | non mesuré à cette date |
| Corriger | non mesuré à cette date |
| Structurer | non mesuré à cette date |
| Synthétiser | non mesuré à cette date |

L'évaluation complète sera relancée plus tard, section par section pour respecter le quota du LLM
(par exemple `.venv\Scripts\python.exe evaluer.py --complet --sections verifier --repetitions 1`),
et ce README sera alors mis à jour.

### Lecture OCR (sortie de `demo_ocr_confiance.py`, 2026-12-04)

Écart de lecture des scans du jeu de test, du plus propre (niveau 0) au plus dégradé (niveau 4) :

```
fichier             | confiance moyenne | mots < 60 | nb de mots | écart de lecture
--------------------+-------------------+-----------+------------+-----------------
niveau0.png         | 95                | 0 %       | 76         | 0.0 %
niveau1.png         | 95                | 0 %       | 76         | 0.0 %
niveau2.png         | 90                | 6.7 %     | 75         | 1.3 %
niveau3.png         | 76                | 18.1 %    | 83         | 18.3 %
niveau4.png         | —                 | —         | 0          | 100.0 %
scans_3p.pdf page 1 | 94                | 0 %       | 34         | 0.0 %
scans_3p.pdf page 2 | 95                | 0 %       | 23         | 0.0 %
scans_3p.pdf page 3 | 95                | 0 %       | 26         | 0.0 %

niveau3.png : les 10 mots les moins confiants
    0.0  « fend »
    0.0  « ei »
   14.0  « fe »
   15.0  « consol »
   15.0  « ce »
   21.0  « ae »
   27.0  « fever »
   30.0  « 1 »
   40.0  « pu »
   46.0  « Une »
```

## 9. Limites connues

### Lecture
- Word : la première ligne d'un tableau est prise pour l'en-tête ; cellules fusionnées mal gérées ; un nombre écrit « 4 500 » en texte n'est pas converti.
- Excel : formules non testées.
- Dates en texte reconnues : seulement ISO et jj/mm/aaaa.
- TIFF : première page seulement.
- PDF : une page qui mêle texte et image n'est pas passée à l'OCR.
- Tableau dans une image : lu comme texte à plat, colonnes mélangées.
- OCR : une confiance moyenne élevée ne garantit pas une lecture exacte (mesuré : niveau 3, confiance 76, « 44 novembre » pour « 14 novembre », mot faux à confiance 90) ; la confiance par mot ne détecte pas les chiffres mal lus ; seul l'avertissement constant protège. La lecture s'effondre d'un coup (niveau 3 : 18 % d'écart ; niveau 4 : plus rien). Lent à 300 dpi, 20 pages maximum.
- Une image sans texte (photo) est refusée : readrun lit du texte, il ne décrit pas les images ; la vectorisation CLIP existe dans embeddings.py mais n'est pas branchée.
- pypdf écrit des avertissements sur la sortie d'erreur (par exemple sur un PDF corrompu).
- Tableaux : le LLM voit un profil, pas les lignes ; pas de min/max pour les dates ; 20 lignes affichées ; pas d'interrogation de lignes à la demande.
- Un bloc de plus de 40 000 caractères n'est pas envoyé.

### Agents
- Routeur : une demande hors sujet est renvoyée vers « analyser » ; la « raison » du LLM peut citer des tâches ultérieures.
- Analyser : non vérifiable par le code (inférences) ; peut rapporter une consigne cachée dans le fichier comme contenu du document.
- Vérifier : tableaux non vérifiés ; extraits reformulés écartés ; extrait à cheval sur plusieurs blocs écarté.
- Corriger : tableaux non corrigés ; le programme vérifie la forme des mots, pas leur sens (« ont » → « sont » accepté) ; aucun changement de chiffre ; espaces ignorés ; identifiants M1… instables d'un appel à l'autre ; péremption vérifiée seulement à l'application ; bruit d'OCR corrigé seulement si le LLM le propose. Le code refuse les remplacements de mots trop différents (par exemple « est » → « sont »), ce qui limite le rappel de « corriger » (92 % au mieux sur notre jeu de test).
- Structurer et synthétiser : structure variable d'une exécution à l'autre ; titres du type « Partie n » ; interprétations (« majoritairement ») non détectées ; extraits de 10 mots au plus ; nombres écrits en lettres non contrôlés.
- Le LLM n'est pas strictement reproductible, même à température 0.
- Chaque exécution appelle le LLM plusieurs fois.
- Graphe 2 : en cas d'échec, il faut tout relancer.

### Export
- Tableaux coupés à 200 lignes en md, docx et pdf ; CSV séparé par « ; » ; apostrophe de protection contre les formules ; feuilles « Texte » et « Rapport » dans le xlsx.
- Protection contre les formules : une valeur protégée garde son apostrophe à la relecture (« '=1+1 ») ; l'aller-retour n'est pas exact pour ces cellules.
- Taille des PDF : même un petit PDF pèse environ 42 Ko, parce que la police Arial y est intégrée.
- Feuilles « Texte » et « Rapport » à la relecture : dans l'XLSX, elles sont relues par lecture.py comme des tableaux, dont la première ligne sert d'en-tête.

### Confidentialité et quota
- Les documents sont envoyés à Groq : textes publics seulement.
- Quota Groq gratuit : 200 000 jetons par jour pour ce modèle (erreur 429 constatée) ; chaque exécution appelle plusieurs fois le LLM ; une évaluation complète à trois répétitions dépasse ce quota.

## 10. Suite du travail

- Relancer l'évaluation avec le LLM pour corriger, structurer, synthétiser, le routage, et vérifier sur les 18 documents, avec plusieurs répétitions (quota Groq).
- Améliorer le rappel des incohérences de « vérifier » (62,5 % sur une passe).
- Détecter les changements de sens dans les synthèses (exemple mesuré : « pourrait… si le projet est validé » devenu « prévoit »).
- Décider si les embeddings CLIP entrent dans l'analyse des images.
- Forcer l'UTF-8 dans les autres scripts d'affichage.
- Tableaux dans les images, formules Excel et cellules fusionnées Word.

## 11. Documentation

- [docs/readrun_architecture.pptx](docs/readrun_architecture.pptx) : présentation de l'architecture de readrun, de ses deux graphes et de son évaluation.
