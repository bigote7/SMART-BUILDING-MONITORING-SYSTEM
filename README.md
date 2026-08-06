# Smart Building Monitoring System

## Description

Smart Building Monitoring System est une plateforme web de supervision intelligente des bâtiments, développée avec Django dans le cadre d’un Projet de Fin d’Études.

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

- Connexion opérateur
- Affichage uniquement des bâtiments affectés
- Consultation des étages
- Consultation des salles
- Affichage des capteurs d’une salle
- Affichage des dernières valeurs reçues
- Affichage de l’état du capteur
- Affichage des alertes
- Affichage des anomalies détectées
- Lancement du forecasting à la demande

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

# Worker Celery
celery -A smart_building worker -l info

# Celery Beat
celery -A smart_building beat -l info
```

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
py -3.11 manage.py anticipate_energy_waste       # alertes préventives
```

- Notebook : `05_energy_waste_anticipation.ipynb`
- Documentation détaillée : [`docs/AXE3_ANTICIPATION_ENERGIE.md`](docs/AXE3_ANTICIPATION_ENERGIE.md)
- Artefacts : `ml_engine/artifacts/energy_waste_gru.pt`,
  `energy_waste_multitask.joblib`
- API : `/api/energy/overview/` (état + prédictions), `/api/energy/model/`
  (carte modèle + comparaison)
