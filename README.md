# Smart Building Monitoring System

**Auteur :** Labib Layachi  
**École :** EMSI Rabat  
**Cadre :** Projet de Fin d’Année (PFA) / Stage Chez INTELCAP 


## Description

Smart Building Monitoring System est une plateforme web de supervision intelligente des bâtiments, développée avec Django dans le cadre d’un Projet de Fin d’Année (PFA).

L’objectif du projet est de concevoir une solution data-driven capable de collecter des données issues de capteurs, de les normaliser, de les valider, de les stocker sous forme de séries temporelles, puis de les exploiter à travers une interface de supervision.

La plateforme combine plusieurs composants :

- acquisition des données via MQTT ;
- stockage dans PostgreSQL avec TimescaleDB ;
- interface d’administration pour la configuration ;
- interface opérateur pour la supervision ;
- agents métier basés sur des règles ;
- détection d’anomalies par Machine Learning ;
- forecasting des valeurs futures ;
- planification des traitements avec Celery et Celery Beat.

Le système permet ainsi de passer d’un simple monitoring descriptif vers une supervision intelligente capable d’aider l’opérateur à détecter, analyser et anticiper certaines situations dans un bâtiment intelligent.

---

## Objectifs du projet

Les principaux objectifs sont :

- collecter les mesures issues de capteurs IoT ;
- organiser les données selon une structure bâtiment, étage, salle et capteur ;
- stocker les mesures sous forme temporelle ;
- normaliser les unités de mesure ;
- valider les valeurs reçues avant stockage ;
- afficher les dernières mesures dans une interface opérateur ;
- générer des alertes métier ;
- détecter des anomalies à l’aide de modèles de Machine Learning ;
- prédire l’évolution future de certaines variables ;
- automatiser certains traitements avec Celery.

---

## Fonctionnalités principales

### Gestion administrative

- Gestion des utilisateurs
- Gestion des rôles administrateur et opérateur
- Création des bâtiments
- Création des étages
- Création des salles
- Création et configuration des capteurs
- Affectation des opérateurs aux bâtiments
- Consultation des mesures
- Consultation des alertes
- Consultation des modèles Machine Learning enregistrés

### Supervision opérateur

- Connexion opérateur (`/accounts/login/`)
- Affichage uniquement des bâtiments affectés
- Consultation des étages, salles et capteurs
- Pages transverses : Santé, Énergie, Fiabilité capteurs, Alertes, Rapport, Setup
- Vue client simplifiée pour le responsable de bureau
- Lancement du forecasting à la demande

#### Pages opérateur (URLs)

| Page | URL |
|------|-----|
| Connexion opérateur | `/accounts/login/` |
| Connexion client | `/accounts/client/login/` |
| Mes bâtiments | `/building/operator/buildings/` |
| Santé du bâtiment | `/building/operator/health/?building_id=X` |
| Énergie | `/building/operator/energy/?building_id=X` |
| Fiabilité capteurs | `/building/operator/trust/?building_id=X` |
| Alertes | `/building/operator/alerts/?building_id=X` |
| Rapport | `/building/operator/report/?building_id=X&days=7` |
| Installation | `/building/operator/setup/` |
| Vue client | `/building/client/dashboard/` |
| Rapport client | `/building/client/report/?building_id=X&days=7` |
| Étages | `/building/operator/buildings/{id}/floors/` |
| Pièces | `/building/operator/floors/{id}/rooms/` |
| Détail pièce | `/dashbord/operator/rooms/{id}/` |

### Traitement des données

- Réception des messages MQTT
- Identification du capteur par `sensor_code`
- Normalisation des valeurs
- Validation des mesures
- Stockage des données dans `SensorData`
- Exécution des agents métier
- Exécution du module de détection d’anomalies
- Enregistrement des résultats ML
- Déclenchement du forecasting à la demande

---

## Technologies utilisées

### Backend

- Python
- Django
- Django ORM

### Base de données

- PostgreSQL
- TimescaleDB

### IoT et communication

- MQTT
- Mosquitto
- Paho MQTT

### Machine Learning

- Scikit-learn
- PyTorch (GRU multi-tâches — anticipation énergétique)
- Pandas
- NumPy
- Joblib
- One-Class SVM
- Isolation Forest
- Random Forest
- Linear Regression

### Traitements asynchrones

- Celery
- Celery Beat
- Redis

### Frontend

- HTML
- CSS
- JavaScript
- Templates Django

### Outils de développement

- VS Code
- Git
- GitHub
- Jupyter Notebook

---

## Architecture générale

Le système suit le flux suivant :

```text
Simulateurs Python
        |
        v
Broker MQTT Mosquitto
        |
        v
Client MQTT Django
        |
        v
Normalisation et validation
        |
        v
PostgreSQL / TimescaleDB
        |
        v
Agents métier + Machine Learning
        |
        v
Interface opérateur
```

---

## Prérequis

- Python **3.11**
- PostgreSQL (TimescaleDB recommandé)
- Redis (Celery)
- Mosquitto (MQTT)

PyTorch (CPU) n'est nécessaire que pour entraîner et servir le modèle
séquentiel d'anticipation énergétique. En son absence, la chaîne reste
fonctionnelle : l'entraînement se limite aux baselines et au Random Forest
multi-tâches, qui est alors le modèle servi.

---

## Installation

```powershell
# Créer l'environnement virtuel
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Installer les dépendances
python -m pip install --upgrade pip
pip install -r requirements.txt

# Configurer l'environnement
copy .env.example .env
# Éditer .env (SECRET_KEY, DB_*, Redis, etc.)

# Migrations et serveur
python manage.py migrate
python manage.py runserver
```

Services utiles en parallèle (selon le besoin) :

```powershell
# Client MQTT
python mqtt_client.py

# Worker Celery (Windows : --pool=solo)
celery -A smart_building worker -l info --pool=solo

# Celery Beat — déclenche Trust / énergie / occupation automatiquement
celery -A smart_building beat -l info
```

Redis doit tourner (`CELERY_BROKER_URL` dans `.env`). Sans worker + beat,
Trust / anticipation / profils restent manuels (`manage.py …`).

L’interface est disponible sur http://127.0.0.1:8000/

---

## Structure du projet

```text
smart_building/     # Config Django, Celery, URLs
accounts/           # Utilisateurs et authentification
building/           # Bâtiments, étages, salles
sensors/            # Capteurs et mesures
alerts/             # Alertes
ai_engine/          # Agents métier / énergie
ml_engine/          # Anomalies, forecasting, trust
simulator/          # Simulateurs MQTT
static/             # CSS / JS
templates/          # Templates Django
docs/               # Cahier des charges
```

### Trust Score

- **V1 (prod)** : règles dans `ml_engine/trust_scoring.py` — UI `/building/operator/trust/`
- **V2 (ML)** : Isolation Forest multi-salles KETI
  - Notebook : `02_trust_v2_isolation_forest.ipynb`
  - Entraînement : `python ml_engine/train_trust_v2.py`
  - Modèle : `ml_engine/artifacts/trust_v2_iforest.joblib`

---

## Anticipation du gaspillage énergétique (axe 3)

Au-delà de la détection par règles (pièce vide ≥ 300 s et T > 26 °C), un modèle
séquentiel anticipe le gaspillage **2 h à l'avance** à partir de 2 h d'historique
multi-capteurs, et prédit conjointement la température et l'occupation futures.

- **Modèle servi** : GRU 2 couches multi-tâches (PyTorch), comparé à quatre
  références — persistance, régression logistique, Random Forest, Random Forest
  multi-tâches.
- **Métrique décisive** : F1 restreint aux **débuts d'épisode**. Le F1 global est
  trompeur car prédire la continuation d'un gaspillage en cours est trivial — la
  persistance y atteint 0,88 tout en étant nulle sur les débuts.
- **Filtre Trust** : aucune prédiction n'est exposée si le capteur de température
  ou de présence de la pièce est suspect ou hors service.
- **Interface** : `/building/operator/energy/` — carte du modèle, métriques,
  tableau comparatif, pastilles « risque anticipé » et Trust par pièce.

```powershell
py -3.11 manage.py train_energy_waste            # entraîner, comparer, publier
py -3.11 manage.py train_energy_waste --source both --days 45
py -3.11 manage.py anticipate_energy_waste       # alertes préventives (manuel)
```

Automatisation (Celery Beat, Redis requis) :

| Tâche | Intervalle | Rôle |
|---|---|---|
| `ml_engine.tasks.tick_live_sensors_task` | 2 min | mesures fraîches (« Dernière MAJ ») si pas de MQTT |
| `ml_engine.tasks.refresh_trust_scores_task` | 10 min | Trust Score de tous les capteurs actifs |
| `ml_engine.tasks.anticipate_energy_waste_task` | 15 min | alertes préventives gaspillage 2 h |
| `ml_engine.tasks.refresh_occupancy_profiles_task` | 15 min | profils occupation jour × heure |

```powershell
celery -A smart_building worker -l info --pool=solo
celery -A smart_building beat -l info

# Sans Celery : rafraîchir les mesures une fois
py -3.11 manage.py tick_live_sensors
```

- Notebook : `05_energy_waste_anticipation.ipynb`
- Documentation détaillée : [`docs/AXE3_ANTICIPATION_ENERGIE.md`](docs/AXE3_ANTICIPATION_ENERGIE.md)
- Artefacts : `ml_engine/artifacts/energy_waste_gru.pt`,
  `energy_waste_multitask.joblib`
- API : `/api/energy/overview/` (état + prédictions), `/api/energy/model/`
  (carte modèle + comparaison)

---

## Démo opérateur (salles, historique, alertes)

Compte : `operateur` / `Operateur123!`

```powershell
# Enrichit le bâtiment existant (idempotent) : 2 étages, 4 salles, capteurs, 3 jours
py -3.11 manage.py seed_demo_building

# 7 jours d'historique
py -3.11 manage.py seed_demo_building --days 7

# Régénère uniquement les mesures des salles démo (ne wipe PAS toute la base)
py -3.11 manage.py seed_demo_building --reset-data
```

Salles créées / réutilisées :

| Salle | Étages | Capteurs | Scénario démo |
|---|---|---|---|
| Bureau 101 | 1 | `TEMP_001`, `MOTION_001`, `HUM_001`, `CO2_001`, `LIGHT_001` | série normale + MQTT live |
| Réunion 102 | 1 | `TEMP_102` … `LIGHT_102` | gaspillage (vide + T > 26 °C) + alerte énergie |
| Openspace 201 | 2 | `TEMP_201` … `LIGHT_201` | humidité figée → Trust suspect |
| Classe 202 | 2 | `TEMP_202` … `LIGHT_202` | alerte occupation |

Puis, pour le live MQTT (Bureau 101 uniquement) :

```powershell
python mqtt_client.py
python simulator/sensor_simulator.py   # TEMP_001
python simulator/sensor_move.py        # MOTION_001
python simulator/sensor_humidity.py    # HUM_001
python simulator/sensor_co2.py         # CO2_001
python simulator/sensor_light.py       # LIGHT_001
```

Pour simuler une autre salle, change `SENSOR_CODE` et `TOPIC` dans le simulateur
(ex. `TEMP_102` → `building/<id>/room/<id>/temperature/TEMP_102`). Le client MQTT
résout le capteur par `sensor_code`, donc le topic est surtout indicatif.

Alertes (bouton **Résoudre** sur les alertes persistées `open`) :
http://127.0.0.1:8000/building/operator/alerts/

Pour que Trust / anticipation / occupation se mettent à jour seuls : Redis +
`celery -A smart_building worker -l info --pool=solo` et
`celery -A smart_building beat -l info`.
