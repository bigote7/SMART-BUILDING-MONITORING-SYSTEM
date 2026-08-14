# Axe 3 — Anticipation du gaspillage énergétique par apprentissage profond

> Anticipation du gaspillage énergétique par apprentissage profond sur séries
> temporelles multi-capteurs.

## 1. Périmètre

**Dans le périmètre.** Détection par règles, anticipation par apprentissage sur
les séries de capteurs déjà présents (température, humidité, CO₂, présence),
comparaison à des baselines, exposition du risque futur dans l'interface
opérateur, garde-fou de fiabilité (Trust).

**Hors périmètre.** Mesure de consommation électrique instrumentée (compteurs,
sous-comptage par circuit) et intégration à une GTB propriétaire. Le
« gaspillage » est donc défini par un proxy comportemental et non par des kWh.

## 2. Définition du gaspillage

Règle métier du produit, portée par `ai_engine/rules.py` :

| Constante | Valeur | Rôle |
|---|---|---|
| `NO_MOTION_THRESHOLD` | 300 s | durée d'absence minimale |
| `TEMP_ENERGY_THRESHOLD` | 26 °C | température jugée excessive |
| `ENERGY_ALERT_COOLDOWN_MINUTES` | 30 min | anti-répétition des alertes |

> Gaspillage à l'instant *t* = pièce vide depuis ≥ 300 s **et** T(*t*) > 26 °C.

## 3. Formulation du problème d'apprentissage

Échantillonnage : un pas toutes les **5 minutes**.

- **Entrée** : fenêtre de **24 pas (2 h)** × **8 canaux** — température, humidité,
  CO₂, présence, durée d'absence normalisée, dépassement de seuil, heure encodée
  en sinus/cosinus.
- **Horizon** : **24 pas (2 h)**.
- **Cibles** (apprises conjointement) :

| Tâche | Type | Cible à l'horizon |
|---|---|---|
| `waste` | classification binaire | un épisode de gaspillage survient-il dans les 2 h ? |
| `temp` | régression | température |
| `occ` | régression | taux d'occupation moyen |

Le multi-tâches est fonctionnel : prévoir la température et l'occupation
contraint l'encodeur à représenter la dynamique thermique de la pièce, ce que
l'étiquette binaire de gaspillage — rare et discontinue — ne suffit pas à
imposer. Les deux sorties de régression sont par ailleurs affichées à
l'opérateur (« T prévue »).

## 4. Données

Deux sources, combinables (`--source sim | db | both`) :

**Simulation** (`ml_engine/energy_sim.py`) — modèle thermique explicite plutôt
que bruit aléatoire :

- température extérieure = tendance saisonnière + cycle diurne + aléa météo à
  retour à la moyenne (écart-type ≈ 1,5 °C, corrélation ≈ 16 h) ;
- régulateur **à bande morte** : bande de confort 21,5–23,5 °C en heures
  d'ouverture, bande de repli 18–28 °C sinon (chauffage anti-gel, pas de froid) ;
- inertie thermique par archétype de pièce (`office`, `meeting`, `classroom`,
  `openspace`) ;
- rafraîchissement nocturne libre **physique** : actif seulement lorsque
  l'extérieur est plus froid que la pièce ;
- scénarios de défaillance tirés jour par jour : `thermostat_forgotten`
  (consigne haute maintenue après fermeture), `weekend_setback_fail` (repli de
  week-end non appliqué), `passive_drift` (dérive vers un extérieur chaud).

Chaque pièce reçoit une **phase saisonnière tirée au sort** : sans cela, le
segment de test de toutes les pièces tomberait sur la même période de l'année et
le taux de positifs y serait artificiellement différent de l'entraînement.

Ce réglage produit des températures de 16 à 29 °C, environ 20 % de pas en
gaspillage et ~45 épisodes par pièce sur 28 jours — avec des **quasi-épisodes**
(montée en température sans franchissement du seuil) qui empêchent la tâche
d'être triviale.

**Historique réel** (`make_db_frame`) — mesures de la base rééchantillonnées à
5 min. Température et présence sont requises ; humidité et CO₂ sont remplacées
par une valeur neutre si le capteur est absent, exactement comme en production.

## 5. Protocole d'évaluation

### Découpage

Découpage **chronologique à l'intérieur de chaque pièce**, avec **purge de 24
pas** aux frontières de segments (60 % entraînement / 15 % validation / 20 %
test, la purge absorbant le reste). Deux fuites sont ainsi évitées : le
chevauchement des fenêtres et l'étiquette qui regarde 2 h dans le futur.

Le seuil de décision est réglé **sur la validation** (maximisation du F1), jamais
sur le test.

### Métriques

| Métrique | Pourquoi |
|---|---|
| F1, précision, rappel, PR-AUC | qualité globale de classification |
| **F1 débuts d'épisode** | F1 restreint aux instants où la pièce n'est *pas encore* en gaspillage |
| **Délai d'anticipation (min)** | avance moyenne de l'alarme sur le début d'épisode observé |
| % épisodes anticipés | couverture de l'anticipation |
| MAE température / occupation | qualité des têtes de régression |

Deux points méthodologiques déterminants :

**Le F1 global est trompeur.** Lorsqu'un épisode est déjà en cours, prédire sa
continuation est trivial : la persistance atteint ainsi un F1 de ~0,88 sans
anticiper quoi que ce soit. Le **F1 sur les débuts d'épisode** isole la valeur
réelle du modèle — la persistance y vaut **0,00 par construction**.

**Le délai se mesure sur les épisodes observés**, pas sur l'étiquette décalée.
Mesurer l'avance de l'alarme contre l'étiquette (déjà projetée 2 h en avant)
récompenserait un modèle qui alerte en permanence : c'était le défaut de la
première version de la métrique, qui renvoyait 30 min pour une régression
logistique imprécise et 0 min pour un Random Forest correct.

## 6. Modèles

| Clé | Modèle | Entrée |
|---|---|---|
| `persistence` | l'état courant persiste à l'horizon | — |
| `logistic_regression` | logistique (risque) + linéaire (température) | descripteurs agrégés |
| `random_forest` | Random Forest mono-tâche | descripteurs agrégés |
| `rf_multitask` | Random Forest, 3 têtes | descripteurs agrégés |
| `gru_multitask` | **GRU 2 couches, 3 têtes** | séquence brute (24 × 8) |

Le GRU (`ml_engine/energy_waste_dl.py`) : encodeur récurrent → `LayerNorm` →
couche dense partagée → trois têtes. Perte = `BCEWithLogits` pondérée par le
déséquilibre de classes (`pos_weight`) + `SmoothL1` sur les deux régressions.
Optimiseur AdamW, écrêtage de gradient, `ReduceLROnPlateau`, arrêt précoce.

**Sélection de l'époque** : PR-AUC de validation **restreinte aux débuts
d'épisode**. La PR-AUC globale sature autour de 0,98 — les continuations
d'épisode, triviales, dominent l'échantillon — et ne distingue plus les époques,
ce qui conduisait l'arrêt précoce à retenir un état quasi non entraîné.

### Choix du champion

Score de sélection = `0.5 × F1 + 0.5 × F1_débuts + bonus de délai`. Les
architectures candidates sont validées sur **plusieurs jeux simulés (graines
différentes)** : une configuration qui ne gagne que sur une graine n'est pas
retenue (`ml_engine/tune_energy_waste.py`).

Seuls `rf_multitask` et `gru_multitask` sont servis en production : ce sont les
seuls à fournir également la température et l'occupation prévues. Si une baseline
remporte la comparaison, l'entraînement le signale et sert malgré tout le
multi-tâches.

## 7. Intégration produit

### Filtre Trust

Aucune prédiction n'est exposée si le capteur de **température ou de présence**
de la pièce est `suspect` ou `offline` (le pire statut des deux décide).
Anticiper sur des mesures non fiables produirait de fausses alertes. Le
dashboard affiche le nombre de pièces ainsi masquées, et la case « Masquer Trust
suspect » permet de filtrer côté interface.

Ce filtre complète — sans le remplacer — le garde-fou global du flux MQTT, qui
ignore les agents lorsqu'une mesure est jugée non fiable.

### Chaîne d'exécution

```text
MQTT → Trust (garde-fou global) → EnergyAgent (règles)  → Alert(category=energy)
                                                         │
Balayage périodique ─→ modèle champion ─→ filtre Trust ──┤
                                                         v
                          get_energy_overview → page /building/operator/energy/
                                              → API /api/energy/overview/
```

### Alertes préventives

`ai_engine/energy_anticipation.py` crée des alertes `EnergyForecastAgent`
(catégorie `energy`) lorsque la probabilité dépasse 0,6, avec trois garde-fous :
filtre Trust, pas de doublon si le gaspillage est déjà constaté par les règles,
et cooldown propre à l'agent. Le balayage est **périodique** et non déclenché à
chaque mesure MQTT : une inférence séquentielle par pièce serait trop coûteuse
sur le chemin temps réel.

### Interface opérateur

Page `/building/operator/energy/` :

- carte du modèle servi : libellé, fenêtre, horizon, seuil, et les six métriques
  clés ;
- bouton « Comparer aux baselines » → tableau comparatif complet (données
  `/api/energy/model/`), champion mis en évidence ;
- cartes de pièces : pastille « Anticipé *n* % · T→ *x* °C » et pastille Trust ;
- filtres « Risque anticipé (2 h) » et « Masquer Trust suspect » ;
- KPI « Risque anticipé » et compteur de pièces masquées par Trust.

### Registre des modèles
 
`EnergyWasteModelRegistry` (migration `0006_energy_waste_registry`) historise
chaque entraînement — type, source, seuil, toutes les métriques, tailles de
segments — et marque le champion actif (`activate()`). Le service charge en
priorité le modèle actif du registre, puis retombe sur les artefacts disque.

## 8. Commandes

```powershell
# Entraîner, comparer, publier le champion (simulation)
py -3.11 manage.py train_energy_waste

# Inclure l'historique réel de la base
py -3.11 manage.py train_energy_waste --source both --days 45

# Sans apprentissage profond (baselines + RF multi-tâches seulement)
py -3.11 manage.py train_energy_waste --no-dl

# Forcer le modèle servi
py -3.11 manage.py train_energy_waste --champion rf_multitask

# Alertes préventives (manuel ; en prod : Celery toutes les 15 min)
py -3.11 manage.py anticipate_energy_waste --dry-run
celery -A smart_building worker -l info --pool=solo
celery -A smart_building beat -l info

# Sélection d'architecture du GRU
py -3.11 -m ml_engine.tune_energy_waste
```

## 9. Fichiers

| Fichier | Rôle |
|---|---|
| `ml_engine/energy_sim.py` | simulateur thermique et scénarios de défaillance |
| `ml_engine/energy_waste.py` | dataset, découpage purgé, métriques, baselines, RF multi-tâches |
| `ml_engine/energy_waste_dl.py` | GRU multi-tâches (PyTorch) |
| `ml_engine/energy_waste_service.py` | chargement du champion, filtre Trust, prédiction par pièce |
| `ml_engine/tune_energy_waste.py` | sélection d'architecture multi-graines |
| `ml_engine/models.py` | `EnergyWasteModelRegistry` |
| `ai_engine/energy_logic.py` | règles partagées, cooldown |
| `ai_engine/energy_anticipation.py` | alertes préventives |
| `ai_engine/energy_service.py` | agrégation du dashboard |
| `ai_engine/views.py` | `/api/energy/overview/`, `/api/energy/model/` |
| `05_energy_waste_anticipation.ipynb` | notebook laboratoire |

Artefacts : `ml_engine/artifacts/energy_waste_multitask.joblib`,
`energy_waste_gru.pt`, `energy_waste_meta.json`, `energy_waste_gru_meta.json`.

## 10. Limites connues

- Le gaspillage est un **proxy comportemental** (vide + T élevée), pas une
  consommation mesurée : sans compteur, l'économie en kWh n'est pas quantifiable.
- Les métriques publiées reposent majoritairement sur des données **simulées** ;
  l'historique réel doit atteindre plusieurs semaines par pièce avant de porter
  seul l'évaluation.
- Le délai d'anticipation est estimé sur un nombre d'épisodes de test limité
  (quelques dizaines) : sa variance est plus élevée que celle du F1.
- La régression de température du GRU reste moins précise que celle du Random
  Forest : l'encodeur récurrent privilégie l'objectif de classification.
