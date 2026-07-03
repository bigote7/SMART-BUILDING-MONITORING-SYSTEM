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
- Pandas
- NumPy
- Joblib
- One-Class SVM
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