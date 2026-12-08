# Guide d'apprentissage pas à pas

Ce guide explique comment le projet est construit, comment t'en servir, et comment refaire la même chose sur un autre sujet. Garde les fichiers ouverts à côté en lisant.

## Sommaire

1. [Utiliser l'application](#1-utiliser-lapplication)
2. [Le flux de bout en bout](#2-le-flux-de-bout-en-bout)
3. [Dans quel ordre construire](#3-dans-quel-ordre-construire)
4. [Fichier par fichier](#4-fichier-par-fichier)
5. [Les concepts clés](#5-les-concepts-clés)
6. [La leçon la plus importante : la fuite de données](#6-la-leçon-la-plus-importante--la-fuite-de-données)
7. [Réutiliser la maquette](#7-réutiliser-la-maquette)
8. [Exercices et dépannage](#8-exercices-et-dépannage)

---

## 1. Utiliser l'application

```bash
python3.13 -m venv ~/.venvs/sport      # hors d'iCloud : environ 1 Go de petits fichiers
source ~/.venvs/sport/bin/activate
pip install -r requirements.txt
python -m src.ingestion
pytest
streamlit run app.py
```

| Onglet | Ce qu'on y fait |
|---|---|
| Équipe | Voir qui est en alerte, au dernier état connu |
| Athlète | Suivre charge, ACWR/EWMA, monotonie, ressenti, sommeil (fictif) |
| Charge et blessures | Vérifier si les zones de risque disent vraiment quelque chose |
| Assistant IA | Poser une question, voir le SQL et les fiches utilisés |
| SQL libre | S'entraîner au SQL sans pouvoir rien casser |
| Données | Contrôler la qualité |

Le jeu de données s'arrête à des jours différents selon les athlètes : « dernier état » n'est pas « aujourd'hui ».

## 2. Le flux de bout en bout

```
 DONNÉES                                             DOCUMENTS
 Fichier Brute/*.csv    data/demo/*.csv              knowledge_base/*.md
        |                     |                             |
        v                     |                             v
 [1] DuckDB : tables brutes   |                      [A] découpe par titre
        |                     |                             |
        v                     |                             v
 [2] SQL : 1 ligne de 7 jours |                      [B] texte -> vecteur
     devient 7 lignes         |                             |
        |                     |                             v
        v                     v                      [C] ChromaDB
 [3] Pydantic : valide, corrige, rejette                    |
        |                                                   |
        v                                                   |
 [4] Pandas : charge, ACWR, EWMA, risque                    |
        |                                                   |
        v                                                   |
 [5] data/sport.duckdb ------------------+                  |
        |                                |                  |
        |                        question en français       |
        |                                |                  |
        |                                v                  v
        |                     [6] Text-to-SQL  +  recherche de fiches
        |                                |
        |                                v
        |                     [7] Claude (ou règles locales)
        |                         -> Diagnostic structuré
        v                                v
 [8] Streamlit + Plotly : graphiques, alertes, réponse
```

Retiens la forme, pas le sport : **brut → validé → calculé → stocké → montré / interrogé**. Elle vaut pour presque tout projet data.

## 3. Dans quel ordre construire

Une brique à la fois, testée avant de passer à la suivante. Chaque étape donne quelque chose de montrable.

| Étape | À faire | Fini quand |
|---|---|---|
| 0. Explorer | Compter lignes, doublons, valeurs bizarres | Tu sais ce qu'est **une ligne** |
| 1. Stocker | CSV → DuckDB | `SELECT COUNT(*)` donne le bon nombre |
| 2. Valider | Modèles Pydantic | `pytest tests/test_schemas.py` passe |
| 3. Calculer | Fonctions pures | Un exemple **calculé à la main** passe |
| 4. Montrer | Un seul graphique Streamlit | Un non-informaticien le comprend |
| 5. Documenter | Fiches + ChromaDB | La bonne fiche sort en premier |
| 6. Interroger | Text-to-SQL avec garde-fous | `DROP TABLE` est refusé |
| 7. Relier | RAG hybride + mode démo | Ça répond sans clé API |
| 8. Livrer | README, Docker, GitHub | Ça tourne chez quelqu'un d'autre |

Trois règles :

- **L'étape 0 n'est pas optionnelle.** C'est là qu'on a vu que `-0.01` veut dire « repos », et que le suffixe `.6` est le jour le plus récent.
- **L'IA vient en dernier.** Elle répond mal sur des données fausses, avec aplomb.
- **Un commit par étape** : tu peux toujours revenir en arrière.

## 4. Fichier par fichier

### Comment les modules dépendent les uns des autres

```
config  <-- tout le monde
schemas <-- ingestion, text_to_sql, rag_engine
db      <-- ingestion, text_to_sql, rag_engine, app
analytics <-- ingestion, app
knowledge_base, text_to_sql <-- rag_engine <-- app
charts  <-- app
```

Les flèches vont dans un seul sens : pas de cercle. `analytics` ne connaît ni la base ni l'écran, donc il se teste avec un petit DataFrame.

### Ce que fait chaque fichier

- **`src/config.py`** : tous les réglages. `Settings` lit les variables d'environnement puis `.env`. La clé est un `SecretStr` : un `print` affiche `**********`.
- **`src/schemas.py`** : la forme exacte des données. Entrées (`JourEntrainement`, `ProfilAthlete`, `NuitSommeil`) et sorties de l'IA (`PlanSQL`, `Diagnostic`).
- **`src/db.py`** : seul endroit qui ouvre une connexion de lecture. `requete(sql, params)` renvoie un DataFrame.
- **`src/ingestion.py`** : le pipeline. `construire_base()` se lit de haut en bas, étapes numérotées.
- **`src/analytics.py`** : les formules sportives.
- **`src/knowledge_base.py`** : fiches → vecteurs → Chroma.
- **`src/text_to_sql.py`** : question → SQL → contrôle → résultat.
- **`src/rag_engine.py`** : `MoteurRAG().demander(question)` enchaîne tout.
- **`src/charts.py`** : DataFrame → figure Plotly.
- **`app.py`** : l'écran, sans calcul métier.
- **`scripts/generer_donnees_demo.py`** : crée les profils et le sommeil fictifs, toujours identiques (graine fixe).
- **`tests/`** : `conftest.py` construit une base temporaire ; aucun test n'utilise ta base ni ta clé.

### Les tables

| Table ou vue | Une ligne = | Sert à |
|---|---|---|
| `brut_jour`, `brut_semaine` | une ligne du CSV | Repartir de la source |
| `charge_quotidienne` | un athlète, un jour | Entraînement validé |
| `indicateurs` | un athlète, un jour | ACWR, EWMA, risque |
| `indicateurs_semaine` | un athlète, un événement | ACWR 7:21 |
| `evenements` | un athlète, un jour observé | Blessé (1) ou non (0) |
| `profils`, `sommeil` | un athlète / une nuit | Démonstration (fictif) |
| `rejets`, `qualite` | une ligne refusée / un contrôle | Confiance |
| `v_dernier_etat` | un athlète | Tableau d'équipe |
| `v_blessure_indicateurs` | un événement | Lien charge / blessure |

### Lire et écrire dans DuckDB depuis Python

```python
import duckdb
from src.db import requete, ecrire_table

# Lire (paramètre avec ?, jamais de valeur collée dans le texte SQL)
df = requete("SELECT jour, acwr FROM indicateurs WHERE athlete_id = ?", [20])

# Écrire un DataFrame dans une table (seulement dans le pipeline)
with duckdb.connect("data/essai.duckdb") as con:
    ecrire_table(con, "ma_table", df)
```

## 5. Les concepts clés

### 5.1 Pydantic : valider et nettoyer

Un modèle est un contrat. Chaque ligne y passe et il y a trois issues :

| Situation | Exemple | Décision |
|---|---|---|
| Codage spécial | effort = `-0.01` | Converti en `None` |
| Invraisemblable mais réparable | 30 km de sprint | Plafonné à 5, `corrige = True` |
| Impossible | `km_total = -3` | Rejeté, avec la raison, dans `rejets` |

```python
km_total: float = Field(ge=0, le=200)        # bornes

@field_validator("effort_percu", mode="before")   # transforme AVANT de vérifier
@model_validator(mode="after")                    # vérifie plusieurs champs ensemble
```

Point fin : `0.0` est une vraie mesure, `-0.01` n'en est pas une. Les confondre fausse les moyennes.

### 5.2 DuckDB : une base analytique dans un fichier

Pas de serveur. DuckDB range les données **par colonne**, donc une moyenne sur une colonne ne lit que celle-ci : c'est rapide pour l'analyse.

**Déplier les colonnes `.1` à `.6`.** Dans le CSV, une ligne contient 7 jours :

```
Athlète | Date | total km | total km.1 | ... | total km.6
   0    |  0   |   5.8    |    0.0     | ... |    0.0
              (Date - 7)   (Date - 6)        (Date - 1)
```

`sql_depliage()` génère un bloc `SELECT` par jour, les empile avec `UNION ALL`, puis `SELECT DISTINCT` supprime les répétitions dues aux fenêtres qui se chevauchent. Près de 300 000 lignes deviennent 49 162 journées uniques, sans contradiction. Attention : dans le fichier semaine, l'ordre est **inversé** (sans suffixe = semaine la plus récente).

**Fonction fenêtre**, l'équivalent SQL de `rolling()` :

```sql
AVG(charge) OVER (PARTITION BY athlete_id, segment ORDER BY jour
                  ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
```

Un test vérifie que Pandas et SQL donnent le même ACWR : deux méthodes indépendantes, c'est une excellente preuve.

**Écriture sûre** : la base est construite dans un fichier temporaire, puis remplace l'ancienne d'un coup. Si ça plante au milieu, l'ancienne est intacte.

### 5.3 Charge, ACWR, EWMA, seuils

**Charge** (en « équivalents km faciles »). `km_total` contient déjà les km intenses, donc on n'ajoute que le surcoût :

```
charge = km_total + 1 x km_Z3-4 + 2 x km_Z5 + 3 x km_sprint
       + 8 x heures de sport alternatif + 3 x séances de musculation
```

Ces poids sont des conventions, dans `config.py`.

**ACWR classique** = moyenne 7 jours / moyenne 28 jours. Exemple : 21 jours à 10, puis 7 jours à 20.

```
aiguë     = 20
chronique = (21 x 10 + 7 x 20) / 28 = 12,5
ACWR      = 20 / 12,5 = 1,6  -> élevé
```

**EWMA** : chaque jour pèse un peu moins que le suivant.

```
EWMA(j) = lambda x charge(j) + (1 - lambda) x EWMA(j-1)     lambda = 2 / (N + 1)
N = 7  -> lambda = 0,25        N = 28 -> lambda = 0,069
```

En Pandas : `s.ewm(span=N, adjust=False).mean()`. Elle réagit plus vite à un pic ; on attend 28 jours avant de l'afficher, le temps qu'elle se stabilise.

**Monotonie** = moyenne / écart-type sur 7 jours. **Contrainte** = charge de la semaine x monotonie.

| Ratio | Zone |
|---|---|
| < 0,8 | Sous-charge |
| 0,8 à 1,3 | Faible |
| > 1,3 à 1,5 | Modéré |
| > 1,5 | Élevé |

Niveau final : le **plus défavorable** de l'ACWR et de l'EWMA ; une monotonie > 2 donne au moins « modéré » ; la sous-charge seule compte comme « faible ».

Deux protections : un jour absent est **inconnu**, pas un repos (on repart à zéro après un trou) ; et pas de ratio si la charge habituelle est presque nulle.

### 5.4 Le RAG hybride

Un LLM ne connaît ni tes données ni tes protocoles. Le RAG les lui donne au moment de la question.

| Question | Source |
|---|---|
| « Que faire si l'ACWR est élevé ? » | Fiches → ChromaDB |
| « Combien de blessures ? » | Chiffres → SQL |
| « Bilan de l'athlète 20 » | Les deux |

Pourquoi pas tout dans ChromaDB ? Un moteur vectoriel retrouve des **textes proches**, il ne sait pas **calculer** une moyenne.

**Documents.** Chaque section devient un vecteur ; on cherche les plus proches de la question. Par défaut, un vecteur « lexical » (mots hachés) : instantané et sans téléchargement, mais il ne sait pas que « fatigue » et « épuisement » se ressemblent. `EMBEDDINGS=minilm` utilise un modèle neuronal (surtout entraîné sur l'anglais). Modifier une fiche recrée l'index tout seul, grâce à l'empreinte dans le nom de collection.

**Text-to-SQL.** Claude reçoit le schéma (lu dans la base) et le sens métier des tables, et renvoie un `PlanSQL`. Le SQL d'un LLM est traité comme du code **non fiable**, avec quatre barrières :

1. un seul `SELECT`, vérifié sur l'arbre syntaxique (pas par mots-clés) ;
2. uniquement les tables de `TABLES` ;
3. connexion en lecture seule, sans accès aux fichiers, réglages verrouillés ;
4. 200 lignes et 15 secondes au maximum.

**LangChain** relie les morceaux : `prompt | llm.with_structured_output(Diagnostic, method="json_schema")`. La réponse est un objet Pydantic, pas un texte à découper. `method="json_schema"` est obligatoire ici : la méthode par défaut force un outil, ce que `claude-opus-5-5` refuse.

**Le niveau d'alerte n'est jamais choisi par l'IA.** Il vient du calcul. L'IA explique, le code décide.

**Repli.** Pas de clé, panne, SQL refusé : des règles locales répondent et un message l'indique.

### 5.5 Streamlit et Plotly

Streamlit **réexécute tout `app.py` à chaque clic**. Trois conséquences :

- `@st.cache_data` garde les résultats de requêtes ;
- `@st.cache_resource` garde les objets lourds (moteur RAG) ;
- `st.session_state` garde ce qui doit survivre (la dernière réponse).

`st.form` évite de tout relancer à chaque lettre tapée. Plotly construit une figure (`add_scatter`, `add_hrect` pour les zones), Streamlit l'affiche avec `st.plotly_chart`.

## 6. La leçon la plus importante : la fuite de données

Pendant la construction, première vérification : taux de blessure par zone d'ACWR.

```
faible 0 %   modéré 0 %   élevé 0 %   indéterminé 5,5 %
```

Les 583 blessures étaient **toutes** dans « indéterminé ». Trop beau pour être vrai. Explication : les auteurs du jeu de données ont retiré les 21 jours précédant chaque blessure, sauf la fenêtre de 7 jours. Avant une blessure, l'historique fait donc toujours 7 jours, et l'ACWR sur 28 jours n'existe jamais.

Un modèle entraîné là-dessus aurait « prédit » les blessures en regardant si l'ACWR manque. Score superbe, utilité nulle.

Solution : un ACWR 7:21 tiré du fichier hebdomadaire, calculable de la même façon pour tous. Résultat honnête : 1,2 % à 1,7 % selon la zone, avec un intervalle de la zone élevée qui recoupe les autres. **L'ACWR seul distingue peu les blessures ici.**

À retenir :

- un résultat parfait est d'abord un soupçon ;
- demande-toi toujours « est-ce que je connaissais cette valeur **avant** l'événement ? » ;
- une valeur manquante peut trahir la réponse ;
- montre l'incertitude (intervalle de confiance), pas seulement la moyenne.

## 7. Réutiliser la maquette

### Ce qui change, ce qui reste

| Fichier | Action |
|---|---|
| `db.py` | **Garder** |
| `rag_engine.py` | Garder la structure ; adapter les prompts et `_CONSEILS` |
| `knowledge_base.py` | **Garder** (adapter les mots vides) |
| `text_to_sql.py` | Garder les contrôles ; remplacer `TABLES` et `plan_demo` |
| `ingestion.py` | Garder `valider` et l'écriture sûre ; réécrire le SQL |
| `config.py` | Nouveaux chemins et seuils |
| `schemas.py`, `analytics.py` | **Réécrire** : c'est le métier |
| `charts.py`, `app.py` | Adapter |
| `knowledge_base/*.md` | **Remplacer** |

### Transposer l'idée

| Sport | Finance | Mobilité | Santé | E-commerce |
|---|---|---|---|---|
| Athlète | Client | Véhicule | Patient | Client |
| Charge du jour | Dépenses du jour | Km du jour | Tension du jour | Achats du jour |
| ACWR 7/28 | Dépenses 7 j / 28 j | Usage 7 j / 28 j | Écart à l'habitude | Activité 7 j / 28 j |
| Blessure | Défaut de paiement | Panne | Complication | Départ du client |
| Protocoles | Règles internes | Manuels d'entretien | Recommandations | Politique commerciale |

### Checklist

- [ ] **1. Copier** le dossier sans `data/*.duckdb`, `data/chroma/`, `.env`, `Fichier Brute/` ni `data/demo/`
- [ ] **2. Explorer** : qu'est-ce qu'une ligne ? la clé ? les valeurs spéciales ? y a-t-il des trous, et pourquoi ?
- [ ] **3. `config.py`** : chemins, seuils
- [ ] **4. `schemas.py`** : un modèle par type de ligne, et `tests/test_schemas.py`
- [ ] **5. `ingestion.py`** : SQL de chargement ; vérifier les comptes et l'unicité de la clé
- [ ] **6. `analytics.py`** : d'abord un exemple calculé à la main dans un test, ensuite la fonction
- [ ] **7. Vérifier les fuites** (section 6)
- [ ] **8. `app.py`** : un onglet, un graphique, puis le reste
- [ ] **9. `knowledge_base/`** : fiches courtes, un sujet par titre `##`, validées par un expert
- [ ] **10. `TABLES`** dans `text_to_sql.py` : n'exposer que le nécessaire, rien de sensible
- [ ] **11. Prompts** de `rag_engine.py`
- [ ] **12. `pytest`** au vert, puis **Docker**
- [ ] **13. GitHub** (ci-dessous)

### Tester avec Pytest

```bash
pytest                              # tout
pytest tests/test_analytics.py      # un fichier
pytest -k ewma                      # les tests dont le nom contient « ewma »
pytest -x --lf                      # relancer les échecs, s'arrêter au premier
```

Bon réflexe : casse volontairement une formule et vérifie qu'un test devient rouge. Sinon, il ne protège rien.

### Pousser sur GitHub

Ce projet vit dans un dépôt Git dont la racine est le dossier **parent**, partagé avec ton portfolio. Place-toi ici et ajoute seulement ce dossier :

```bash
git switch -c performance-engine
git status --short .              # .env ne doit PAS apparaître
git add .
git diff --cached --stat          # relire ce qui part
git commit -m "Ajoute l'AI-Driven Performance Engine"
git push -u origin performance-engine
```

Pour un projet neuf : `git init`, puis `gh repo create mon-projet --private --source . --push` après le premier commit. Vérifie toujours que tu as le droit de publier les données. Une clé API poussée par erreur doit être **révoquée**, même si tu la supprimes ensuite.

## 8. Exercices et dépannage

Exercices, du plus simple au plus dur :

1. Change `SEUIL_ELEVE` à 1,4 et observe quels tests échouent, et pourquoi.
2. Ajoute une fiche `07_hydratation.md` et interroge-la.
3. Ajoute à `plan_demo` la question « quel athlète se repose le plus ? », avec son test.
4. Ajoute un contrôle dans `_controles`.
5. Ajoute un graphique de répartition de l'intensité.
6. Entraîne un modèle de prédiction, en séparant les données **par athlète**.

| Problème | Solution |
|---|---|
| `ModuleNotFoundError: src` | Lancer depuis la racine du projet, avec `python -m src.ingestion` |
| `pip` échoue sur ChromaDB | Utiliser Python 3.11 à 3.13 |
| Base verrouillée | Fermer les autres programmes qui ont ouvert `sport.duckdb` en écriture |
| Données modifiées mais écran inchangé | Relancer `python -m src.ingestion`, puis « Clear cache » dans le menu Streamlit |
| Toujours en mode démo | Clé dans `.env` (pas `.env.example`), puis relancer Streamlit |
| Lenteur ou conflits iCloud | Mettre `DATA_DIR` hors d'iCloud dans `.env` |
