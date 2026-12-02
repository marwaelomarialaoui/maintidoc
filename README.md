# MaintiDoc – assistant documentaire multimodal pour la maintenance textile

Projet intégrateur – module IA générative multimodale, EMSI 2026 (Pr. Mariam Cherrabi).
Équipe **ELOMARIALAOUI-ZAHR** : Marwa Elomari Alaoui, Amira Zahr – dépôt : https://github.com/marwaelomarialaoui/maintidoc

MaintiDoc aide un technicien de maintenance (machines à coudre, métiers à tisser) à comprendre un défaut ou un voyant à partir d'une question et d'une photo, avec des résultats sourcés (document, page, élément). Il ne pilote aucune machine, ne garantit aucun diagnostic et ne remplace pas un technicien habilité. Tous les documents, équipements, utilisateurs et tickets sont **fictifs**.

## État du projet
| Livrable | Contenu | Statut |
|---|---|---|
| L1 | Cadrage, corpus (43 fichiers), architecture | rendu |
| L2 | Ingestion, indexation texte + images (Qdrant), recherche multimodale, contrôle d'accès, évaluation, veille | rendu (tag `v0.2-L2`) |
| L3 | Génération de la réponse, ticket, outils | à venir |

## Installation (Windows 11, PowerShell)
Prérequis : **Python 3.12**, Git, Docker Desktop, Tesseract OCR (données « fra » et « eng »), Visual C++ Redistributable.
```powershell
git clone https://github.com/marwaelomarialaoui/maintidoc.git
cd maintidoc
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # puis remplir POSTGRES_PASSWORD, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD (valeurs locales de votre choix)
docker compose up -d            # démarre Qdrant 1.20.2, PostgreSQL 16 et MinIO
python scripts\check_env.py     # doit tout afficher en vert
python scripts\verifier_corpus.py corpus   # doit afficher « OK »
```
Le premier lancement télécharge les modèles (plusieurs Go, 5 à 10 minutes selon la connexion).

## Utilisation (dans l'ordre)
```powershell
python scripts\ingest.py --corpus corpus --ocr tesseract     # extraction, OCR, découpage -> data\ingestion\
python scripts\indexer.py --encodeur-image B                 # indexation dans Qdrant (texte + images)
python scripts\stocker.py                                    # originaux -> MinIO, métadonnées -> PostgreSQL
uvicorn src.api:app --port 8000                              # terminal 1 : API
streamlit run src/app.py                                     # terminal 2 : interface http://localhost:8501
pytest                                                       # 12 tests de contrôle d'accès
python scripts\evaluer_recherche.py                          # évaluation des 20 questions -> eval\
```
Dans l'interface, choisir un utilisateur fictif (`tech_couture`, `tech_tissage`, `responsable`), poser une question et/ou déposer une photo. Les photos de test se créent avec `python scripts\creer_photos_test.py`.

## Modèles et outils (versions réellement utilisées)
| Rôle | Choix | Licence | Raison |
|---|---|---|---|
| Base vectorielle | Qdrant 1.20.2 (Docker) | Apache 2.0 | imposée |
| Métadonnées | PostgreSQL 16 (Docker) | PostgreSQL License | imposé |
| Fichiers (pages, figures) | MinIO (image `cgr.dev/chainguard/minio`, Docker) | AGPL v3 | imposé ; les images officielles ont été retirées de Docker Hub et Quay en 2026 |
| Embeddings texte | BAAI/bge-m3, mode dense, 1 024 dimensions | MIT | imposé ; français |
| Extraction PDF | PyMuPDF 2.2 | AGPL / commerciale (à vérifier avant tout usage hors cours) | imposé |
| OCR | Tesseract (fra) via pytesseract 0.3.13 | Apache 2.0 | CER 1,6 % / WER 7,7 % ; 5 s pour 4 pages ; 126 Mo (EasyOCR : 3,8 % / 12,2 % ; 151 s ; 3 850 Mo) |
| Encodeur texte-image | B : xlm-roberta-base-ViT-B-32 (laion5b_s13b_b90k, open_clip) | MIT | Recall@1 83 %, Recall@3 92 %, MRR 0,88 (A : 58 %, 75 %, 0,69) |
| Fusion | RRF, k = 60 | – | scores incomparables entre listes |
| API / interface | FastAPI 0.165.0, Streamlit 1.67.0 | MIT / Apache 2.0 | – |

Détail des mesures : `eval/benchmark_outils.csv`. Temps d'indexation mesurés : 216,9 s pour le texte, 13,5 s pour les images (CPU uniquement).

## Résultats de l'évaluation (18 questions notées sur 20 ; 2 questions d'accès testent les refus)
| Configuration | Recall@5 | MRR@10 |
|---|---|---|
| Texte seul | 0,944 | 0,889 |
| Texte + images (RRF) | 0,944 | 0,761 |

Aucune fuite de document interdit n'a été constatée. Détail : `eval/resultats_evaluation.csv`, `eval/metriques_recherche.csv`, analyse dans le rapport.

## Contrôle d'accès
Les groupes viennent de `corpus/inventaire.csv` et `config/utilisateurs.yaml`. Le filtre `groupes_acces` est appliqué dans la requête Qdrant (`must` + `match any`), puis revérifié sur les résultats. En cas de doute, l'accès est refusé (403 pour une page ou une image interdite).

## Stockage : Qdrant, PostgreSQL et MinIO (conforme au cahier des charges)
| Donnée | Où | Rôle |
|---|---|---|
| Vecteurs texte et images + métadonnées de filtrage | Qdrant | recherche et contrôle d'accès (filtre sur `groupes_acces`) |
| Métadonnées des documents et des éléments (tables `documents`, `elements`) | PostgreSQL 16 | référentiel, issu de `inventaire.csv` via l'ingestion |
| Originaux : pages (PNG) et figures (PNG) | MinIO (bucket `maintidoc`) | l'API les lit ici quand `STOCKAGE=minio` ; repli sur le disque si MinIO est arrêté |

`python scripts\stocker.py` remplit MinIO et PostgreSQL à partir de `data/ingestion/`. Le contrôle d'accès reste appliqué avant toute lecture, quel que soit le stockage. Les mots de passe sont dans `.env` (jamais dans le dépôt).

## Limites connues
- Calcul sur CPU seulement : chargement des modèles lent (plusieurs minutes) et 3,9 Go de mémoire pour l'encodeur B.
- Évaluation de petite taille (18 questions notées) : les écarts de MRR sont à lire avec prudence.
- Les questions « photo » sont résolues aussi par le texte seul ; la fusion avec les images fait baisser le MRR (voir le rapport).
- Quatre images du corpus sont des doublons.
- Corpus synthétique : aucune valeur de réglage constructeur n'est affirmée.

## Structure
```
maintidoc/
├── README.md, requirements.txt, docker-compose.yml, .env.example, .gitignore, pytest.ini
├── config/utilisateurs.yaml     utilisateurs et groupes fictifs
├── corpus/                      43 fichiers + inventaire.csv + prompts_corpus.md
├── src/ingestion, indexation, recherche, acces, stockage.py, api.py, app.py
├── scripts/                     ingest, indexer, evaluer_recherche, benchmarks, check_env, ...
├── tests/test_acces.py          12 tests de contrôle d'accès
├── eval/                        questions_test.csv, résultats, benchmarks, captures/
└── docs/                        diagrammes (L1), veille/ (L2)
```

## Répartition du travail
- **Marwa Elomari Alaoui** : mise en place et exécution technique sur son poste (Python, Docker, Qdrant, Tesseract), ingestion et OCR, indexation texte et images, moteur de recherche (RRF), API et interface, contrôle d'accès et 12 tests, benchmarks (OCR, encodeurs) ; responsable du corpus de la famille 2 (métiers à tisser).
- **Amira Zahr** : lecture et vérification des sources de la veille ; évaluation des 20 questions et captures ; relecture du rapport, du README et des résultats ; responsable du corpus de la famille 1 (machines à coudre).

## Licence et avertissement
Projet pédagogique. Données entièrement fictives ; aucun diagnostic n'est garanti.
