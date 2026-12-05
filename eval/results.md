# Evaluation results

- Date: 2026-12-05
- Model: `qwen/qwen3.8-27b` (Groq)
- Questions: 25
- Metric: execution accuracy (agent result set vs reference SQL result set)

## History

| Run | Backend | Score |
|---|---|---|
| 2026-12-05, first measurement | SQLite | 19/25 = 76.0 % |
| 2026-12-05, after prompt pass 1 (ranking measure, status filter, anti-join example) | SQLite | 23/25 = 92.0 % |
| 2026-12-05, after prompt pass 2 (group-by-id rule, fact-table anti-join) + PostgreSQL support | **PostgreSQL 16 (production)** | **24/25 = 96.0 %** |
| 2026-12-05, same code, same day | SQLite | 24/25 = 96.0 % |

Both targeted failures of the 92 % run are fixed (Q13 top customer,
Q25 products never sold — they pass on both backends). The single
remaining failure in both runs is Q17, and it is not a semantic error:
the generated SQL is correct, but two categories tie at 630 units sold
('Agroalimentaire' and 'Sport & Plein air'); the reference and the
agent break the tie in opposite orders, and the strict ordered
comparison (the reference SQL has an ORDER BY) counts it as a failure.

## Latest run — PostgreSQL 16 (production configuration)

Agent connected as the read-only role `text2sql_ro` to the database
`text2sql` (PostgreSQL 16, Azure VM). Reference SQL runs against the
canonical SQLite dataset — both backends hold the identical seeded
dataset (same generator, same seed, same row counts).

## Score: 24/25 — execution accuracy 96.0%

Mean attempts per question: 1.00 (max 3; >1 means the agent had to self-correct)

| # | Question | Result | Attempts | Note |
|---|----------|--------|----------|------|
| 1 | Combien de commandes ont été passées au total ? | ✅ PASS | 1 |  |
| 2 | Quel est le chiffre d'affaires total ? | ✅ PASS | 1 |  |
| 3 | Quelles sont les 5 villes qui comptent le plus de clients ? | ✅ PASS | 1 |  |
| 4 | Quel est le produit le plus vendu en quantité ? | ✅ PASS | 1 |  |
| 5 | Quel est le chiffre d'affaires par mois en 2026 ? | ✅ PASS | 1 |  |
| 6 | How many orders were placed in each city? | ✅ PASS | 1 |  |
| 7 | Quel est le panier moyen des commandes terminées ? | ✅ PASS | 1 |  |
| 8 | Quels sont les 5 produits qui génèrent le plus de chiffre d'affaires ? | ✅ PASS | 1 |  |
| 9 | Quel est le chiffre d'affaires par catégorie de produits ? | ✅ PASS | 1 |  |
| 10 | Combien de clients habitent à Casablanca ? | ✅ PASS | 1 |  |
| 11 | Quel est le prix moyen des produits de la catégorie Électronique ? | ✅ PASS | 1 |  |
| 12 | Combien de commandes pour chaque statut ? | ✅ PASS | 1 |  |
| 13 | Quel client a dépensé le plus au total ? | ✅ PASS | 1 |  |
| 14 | Quelle quantité totale d'huile d'argan a été vendue ? | ✅ PASS | 1 |  |
| 15 | Quel est le chiffre d'affaires du mois de mars 2026 ? | ✅ PASS | 1 |  |
| 16 | How many orders were placed in December 2026? | ✅ PASS | 1 |  |
| 17 | Quelles sont les 3 catégories les plus vendues en quantité ? | ❌ FAIL | 1 | result set differs from reference |
| 18 | Quel est le produit le plus cher du catalogue ? | ✅ PASS | 1 |  |
| 19 | How many products are in the catalog? | ✅ PASS | 1 |  |
| 20 | Quel est le chiffre d'affaires par segment de client ? | ✅ PASS | 1 |  |
| 21 | Quelle ville génère le plus de chiffre d'affaires ? | ✅ PASS | 1 |  |
| 22 | Combien de lignes de commande y a-t-il au total ? | ✅ PASS | 1 |  |
| 23 | Combien de commandes le client qui commande le plus a-t-il passées ? | ✅ PASS | 1 |  |
| 24 | Quel est le nombre de commandes par mois ? | ✅ PASS | 1 |  |
| 25 | Quels produits n'ont jamais été vendus ? | ✅ PASS | 1 |  |

## Latest run — SQLite (development configuration)

## Score: 24/25 — execution accuracy 96.0%

Mean attempts per question: 1.00 (max 3; >1 means the agent had to self-correct)

| # | Question | Result | Attempts | Note |
|---|----------|--------|----------|------|
| 1 | Combien de commandes ont été passées au total ? | ✅ PASS | 1 |  |
| 2 | Quel est le chiffre d'affaires total ? | ✅ PASS | 1 |  |
| 3 | Quelles sont les 5 villes qui comptent le plus de clients ? | ✅ PASS | 1 |  |
| 4 | Quel est le produit le plus vendu en quantité ? | ✅ PASS | 1 |  |
| 5 | Quel est le chiffre d'affaires par mois en 2026 ? | ✅ PASS | 1 |  |
| 6 | How many orders were placed in each city? | ✅ PASS | 1 |  |
| 7 | Quel est le panier moyen des commandes terminées ? | ✅ PASS | 1 |  |
| 8 | Quels sont les 5 produits qui génèrent le plus de chiffre d'affaires ? | ✅ PASS | 1 |  |
| 9 | Quel est le chiffre d'affaires par catégorie de produits ? | ✅ PASS | 1 |  |
| 10 | Combien de clients habitent à Casablanca ? | ✅ PASS | 1 |  |
| 11 | Quel est le prix moyen des produits de la catégorie Électronique ? | ✅ PASS | 1 |  |
| 12 | Combien de commandes pour chaque statut ? | ✅ PASS | 1 |  |
| 13 | Quel client a dépensé le plus au total ? | ✅ PASS | 1 |  |
| 14 | Quelle quantité totale d'huile d'argan a été vendue ? | ✅ PASS | 1 |  |
| 15 | Quel est le chiffre d'affaires du mois de mars 2026 ? | ✅ PASS | 1 |  |
| 16 | How many orders were placed in December 2026? | ✅ PASS | 1 |  |
| 17 | Quelles sont les 3 catégories les plus vendues en quantité ? | ❌ FAIL | 1 | result set differs from reference |
| 18 | Quel est le produit le plus cher du catalogue ? | ✅ PASS | 1 |  |
| 19 | How many products are in the catalog? | ✅ PASS | 1 |  |
| 20 | Quel est le chiffre d'affaires par segment de client ? | ✅ PASS | 1 |  |
| 21 | Quelle ville génère le plus de chiffre d'affaires ? | ✅ PASS | 1 |  |
| 22 | Combien de lignes de commande y a-t-il au total ? | ✅ PASS | 1 |  |
| 23 | Combien de commandes le client qui commande le plus a-t-il passées ? | ✅ PASS | 1 |  |
| 24 | Quel est le nombre de commandes par mois ? | ✅ PASS | 1 |  |
| 25 | Quels produits n'ont jamais été vendus ? | ✅ PASS | 1 |  |
