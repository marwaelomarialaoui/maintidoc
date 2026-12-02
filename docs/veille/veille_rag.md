# Veille RAG — MaintiDoc (L2)
Équipe ELOMARIALAOUI-ZAHR — EMSI — Livrable 2

## 1. Méthode
Nous avons cherché des sources sur arXiv, sur le site de l'éditeur ACM et dans la documentation officielle de Qdrant. Chaque source a été ouverte dans le navigateur le 02/12/2026 et lue (résumé, formules ou résultats clés) ; la liste complète avec dates et adresses est dans `sources_veille.csv`. Un assistant IA (Claude) nous a aidés à repérer des pistes de recherche ; les sources ont ensuite été ouvertes et vérifiées par nous, et les titres et dates corrigés d'après les pages elles-mêmes.

## 2. Fiche 1 — Principe du RAG et état de l'art (S1, S4)
- **Ce que disent les sources.** Lewis et al. (2020, NeurIPS) combinent un modèle de génération pré-entraîné (mémoire « paramétrique ») avec un index de passages interrogé par un récupérateur neuronal (mémoire « non paramétrique »). Les réponses sont plus factuelles et on peut remonter à la source. Gao et al. (2023) classent les systèmes RAG en trois familles (Naïve, Avancé, Modulaire) et décrivent trois briques : récupération, génération, augmentation.
- **Ce que nous en faisons.** MaintiDoc est un RAG de type « avancé » dont nous livrons, au L2, la partie récupération. Chaque résultat garde sa source (document, page, élément). La génération de la réponse n'est pas demandée au L2.

## 3. Fiche 2 — Embeddings multilingues (S2)
- **Ce que dit la source.** Chen et al. (2024) présentent M3-Embedding (BGE-M3) : plus de 100 langues, trois modes de recherche (dense, multi-vecteur, sparse) et des textes jusqu'à 8 192 tokens, grâce à une distillation de connaissance entre les modes.
- **Ce que nous en faisons.** Nous utilisons BGE-M3 en mode dense (vecteur de 1 024 dimensions) pour le texte français des fiches. Licence MIT vérifiée sur la fiche Hugging Face.

## 4. Fiche 3 — RAG multimodal sur documents (S3)
- **Ce que dit la source.** Faysse et al. (ICLR 2025) proposent ColPali : au lieu d'extraire le texte, le modèle encode directement l'image de chaque page (multi-vecteurs avec appariement tardif) et garde ainsi figures, tableaux et mise en page. Le benchmark ViDoRe sert à mesurer cette approche.
- **Ce que nous en faisons.** Nous gardons une extraction classique (PyMuPDF, OCR Tesseract) et indexons les figures avec un encodeur texte-image multilingue (CLIP xlm-roberta, licence MIT). ColPali est écarté car il demande un modèle vision-langage lourd, alors que notre poste n'a pas de GPU.

## 5. Fiche 4 — Fusion de classements et contrôle d'accès (S5, S6)
- **Ce que disent les sources.** Cormack, Clarke et Büttcher (SIGIR 2009) : le score RRF d'un document est la somme, sur tous les classements, de 1 / (k + rang). Avec k = 60, fixé lors d'un essai pilote (valeur « presque optimale » mais « pas critique »), RRF fait en moyenne 4 à 5 % mieux que Condorcet, CombMNZ et le meilleur système seul, sans aucun score calibré. La documentation Qdrant décrit les filtres sur le payload : la clause `must` n'est vraie que si toutes ses conditions le sont (équivalent d'un ET), `should` demande qu'au moins une condition soit vraie ; quand plusieurs valeurs portent sur un même champ, elle conseille `match any`, plus rapide.
- **Ce que nous en faisons.** Nos trois listes (texte, image, photo) ont des scores incomparables : nous les fusionnons par RRF avec k = 60. Le contrôle d'accès est un filtre `must` avec `match any` sur le champ `groupes_acces`, appliqué dans la requête Qdrant elle-même (et vérifié de nouveau après).

## 6. Pratiques identifiées
| Pratique | Source | Statut | Justification |
|---|---|---|---|
| Découpage par section avec le titre en préfixe | S4 | Appliquée | Chaque passage garde son contexte ; les tableaux et figures restent des éléments à part. |
| Embeddings denses multilingues (BGE-M3) | S2 | Appliquée | Corpus en français, modèle sous licence MIT, 1 024 dimensions. |
| Fusion RRF texte + image + photo | S5 | Appliquée | Scores incomparables entre listes ; seule la position compte ; k = 60. |
| Filtre d'accès dans la requête (`must` + `match any`) | S6 | Appliquée | Un document interdit n'est jamais renvoyé, même par erreur ; 12 tests, 0 fuite. |
| Sparse + multi-vecteur de BGE-M3 | S2 | Reportée | Le dense suffit au L2 (Recall@5 de 0,94) ; à tester au L3 si les questions exactes (références) échouent. |
| Reranking après récupération | S4 | Reportée | Demande un modèle de plus (CPU lent) ; utile surtout avec la génération du L3. |
| ColPali (pages en images) | S3 | Écartée | Modèle vision-langage trop lourd sans GPU ; extraction classique plus économe. |

## 7. Conclusion
La veille confirme nos choix principaux : récupération avec sources citées, BGE-M3 pour le texte français, fusion RRF et filtrage dans la base. Elle nous montre aussi des pistes pour la suite : recherche hybride dense + sparse, reranking et indexation de pages entières par ColPali si du matériel GPU devient disponible. Nous ne les avons pas appliquées au L2 car notre mesure (20 questions) ne montre pas encore de besoin et que notre machine fonctionne sans GPU.
