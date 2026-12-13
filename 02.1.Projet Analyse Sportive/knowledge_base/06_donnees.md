# Comprendre les données de l'application
Description du jeu de données utilisé.

## Origine des données
Journaux d'entraînement anonymisés de 74 coureurs, publiés avec l'étude de Lövdal et coll. (2021) sur la prédiction de blessures. Les dates sont remplacées par un index de jour.

## Pourquoi l'ACWR est absent avant une blessure
Le jeu de données exclut les jours qui précèdent chaque blessure, sauf la fenêtre de 7 jours. L'ACWR quotidien sur 28 jours y est donc impossible. Pour étudier le lien entre charge et blessure, l'application utilise un ACWR hebdomadaire sur 21 jours.

## Données fictives
Les profils et le sommeil sont synthétiques. Ils démontrent le croisement de sources et ne décrivent aucun athlète réel.
