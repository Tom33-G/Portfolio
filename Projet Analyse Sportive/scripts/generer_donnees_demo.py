"""Génère data/demo/ : profils et sommeil ENTIÈREMENT FICTIFS.

Le dataset réel est anonyme et ne contient ni profil ni sommeil. Ces fichiers
servent uniquement à démontrer le croisement de sources.
Lancer : python scripts/generer_donnees_demo.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
brut = pd.read_csv(
    RACINE / "Fichier Brute" / "day_approach_maskedID_timeseries.csv", usecols=["Athlete ID", "Date"]
)
rng = np.random.default_rng(42)  # graine fixe : fichiers identiques à chaque exécution
ids = sorted(brut["Athlete ID"].value_counts().head(8).index)

SPECIALITES = ["800 m", "1500 m", "5000 m", "10 000 m", "semi-marathon", "marathon"]
OBJECTIFS = ["battre son record", "revenir après une coupure", "finir la saison sans blessure"]
ANTECEDENTS = ["aucun", "tendinopathie d'Achille", "périostite tibiale", "lésion au mollet"]

profils = [
    {
        "athlete_id": i,
        "age": int(rng.integers(19, 36)),
        "specialite": str(rng.choice(SPECIALITES)),
        "objectif": str(rng.choice(OBJECTIFS)),
        "antecedents": str(rng.choice(ANTECEDENTS)),
        "source": "synthetique",
    }
    for i in ids
]
nuits = []
for i in ids:
    dernier = int(brut.loc[brut["Athlete ID"] == i, "Date"].max()) - 1
    base = rng.normal(7.4, 0.4)
    for jour in range(dernier - 179, dernier + 1):
        h = float(np.clip(rng.normal(base, 0.8), 4, 10.5))
        q = int(np.clip(round(3 + (h - 7.2) + rng.normal(0, 0.6)), 1, 5))
        nuits.append(
            {"athlete_id": i, "jour": jour, "heures_sommeil": round(h, 1),
             "qualite_sommeil": q, "source": "synthetique"}
        )

sortie = RACINE / "data" / "demo"
sortie.mkdir(parents=True, exist_ok=True)
pd.DataFrame(profils).to_csv(sortie / "profils.csv", index=False)
pd.DataFrame(nuits).to_csv(sortie / "sommeil.csv", index=False)
print(f"{len(profils)} profils et {len(nuits)} nuits fictives écrits dans {sortie}")
