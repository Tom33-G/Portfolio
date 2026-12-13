# AI-Driven Performance Engine

Application de suivi de la charge d'entraînement et du risque de blessure pour coachs et athlètes : indicateurs (ACWR, EWMA, monotonie), tableau de bord interactif et assistant qui croise **chiffres** (Text-to-SQL) et **documents** (RAG).

Données : journaux anonymisés de 74 coureurs, 49 162 journées, 583 blessures.

> Maquette pédagogique, pas un dispositif médical. Les profils et le sommeil sont **fictifs** (absents du jeu de données réel). Les fiches de `knowledge_base/` sont des exemples à faire valider.

## Architecture

```
CSV -> DuckDB (brut) -> SQL (dépliage) -> Pydantic -> Pandas (indicateurs) -> DuckDB
                                                                                |
       fiches Markdown -> ChromaDB ---> RAG hybride (LangChain + Claude) <------+
                                              |                                 |
                                              +------> Streamlit + Plotly <-----+
```

| Élément | Rôle |
|---|---|
| [app.py](app.py) | Interface Streamlit |
| [src/config.py](src/config.py) | Chemins, secrets, seuils |
| [src/schemas.py](src/schemas.py) | Contrats Pydantic |
| [src/ingestion.py](src/ingestion.py) | Construction de la base |
| [src/analytics.py](src/analytics.py) | ACWR, EWMA, monotonie, risque |
| [src/db.py](src/db.py) | Connexions DuckDB en lecture seule |
| [src/knowledge_base.py](src/knowledge_base.py) | Index ChromaDB |
| [src/text_to_sql.py](src/text_to_sql.py) | Question vers SQL contrôlé |
| [src/rag_engine.py](src/rag_engine.py) | Orchestration et replis |
| [src/charts.py](src/charts.py) | Graphiques Plotly |

Pour tout comprendre : [GUIDE_APPRENTISSAGE_PAS_A_PAS.md](GUIDE_APPRENTISSAGE_PAS_A_PAS.md).

## Installation

Python 3.11 à 3.13 (testé avec 3.13).

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Si le projet est dans un dossier synchronisé (iCloud, Dropbox), créez plutôt l'environnement ailleurs : `python3.13 -m venv ~/.venvs/sport` (environ 1 Go, des milliers de fichiers).

## Lancer

```bash
python -m src.ingestion     # construit data/sport.duckdb (sinon fait au premier lancement)
streamlit run app.py        # http://localhost:8501
pytest                      # tous les tests
pytest tests/test_analytics.py::test_acwr_calcule_a_la_main   # un seul test
```

Avec Docker :

```bash
docker build -t performance-engine .
docker run --rm -p 8501:8501 --env-file .env performance-engine
```

## Activer l'IA

Sans clé, l'application tourne en **mode démo** : recherche documentaire réelle, SQL par modèles, réponses par règles. Pour le mode complet, renseignez `ANTHROPIC_API_KEY` dans `.env` et relancez. Les questions, extraits de fiches et résultats SQL sont alors envoyés à Anthropic, et chaque question coûte deux appels.

## Exemples de questions

- Quels athlètes sont à risque élevé ?
- Fais un bilan de l'athlète 20
- Quel est le taux de blessure par zone d'ACWR ?
- Que faire si l'ACWR est élevé ?

## Limites connues

- L'ACWR distingue peu les blessures dans ces données (1,2 % à 1,7 % selon la zone).
- L'ACWR quotidien n'existe jamais juste avant une blessure (21 jours retirés du jeu de données) : l'analyse utilise un ACWR hebdomadaire.
- Les poids de la charge (zones, musculation, sport alternatif) sont des conventions à calibrer.
- La recherche documentaire par défaut est lexicale : elle ne rapproche pas les synonymes.
