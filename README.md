# Enron Discovery - Projet 2026

Plateforme d'e-Discovery construite avec Django + PostgreSQL pour analyser le corpus Enron (plus de 500 000 emails).

## 1. Contexte et objectif

L'objectif est de transformer un corpus d'emails non structure en application web d'investigation permettant de:

- naviguer dans les echanges,
- rechercher des informations critiques,
- identifier des acteurs cles,
- reconstruire des conversations (threads).

Source des donnees: Enron Email Dataset (CMU)  
https://www.cs.cmu.edu/~enron/

## 2. Stack technique

- Backend et interface: Django 5.2
- Base de donnees: PostgreSQL 16 (Docker)
- Recherche plein texte: PostgreSQL FTS (SearchVector + index GIN)
- Parsing/ingestion: Python (`email`); Pandas pour l'export tabulaire par lots
- Environnement Python: `venv`
- Versionnage: Git

## 3. Architecture du projet

```text
enron_discovery/
├── docker-compose.yml
├── manage.py
├── requirements.txt
├── README.md
├── .gitignore
├── data/
├── maildir/                               # non versionne (corpus)
├── scripts/
│   ├── email_parser.py                    # parsing MIME partagé
│   ├── parse_emails.py                    # export CSV avec Pandas
│   └── test_email_parser.py               # tests parser et export
├── polls/
│   ├── admin.py
│   ├── apps.py
│   ├── models.py
│   ├── urls.py
│   ├── views.py
│   ├── tests.py
│   ├── migrations/
│   │   ├── 0001_initial.py
│   │   ├── 0002_...
│   │   ├── 0003_...
│   │   └── 0004_...
│   ├── management/
│   │   └── commands/
│   │       └── import_enron.py            # commande principale d'import
│   └── templates/
│       ├── dashboard.html
│       ├── search.html
│       ├── thread_detail.html
│       └── influence.html                 # optionnel
└── enron_discovery/
	├── settings.py
	├── urls.py
	├── asgi.py
	└── wsgi.py
```

## 4. Modelisation SQL (MCD logique)

### 4.1 Entites

#### Employee
- `email` (unique)
- `name`

#### Folder
- `name`

#### Email
- `message_id` (unique)
- `date`
- `subject`
- `body`
- `from_employee` (FK -> Employee)
- `to_employees` (M2M -> Employee)
- `cc_employees` (M2M -> Employee)
- `bcc_employees` (M2M -> Employee)
- `in_reply_to` (FK recursive -> Email)
- `folder` (FK -> Folder)
- `search_vector` (FTS)

#### Attachment
- `email` (FK -> Email)
- `filename`
- `content_type`
- `size`

### 4.2 Contraintes et integrite
- unicite: `Employee.email`, `Email.message_id`
- cles etrangeres: expediteur, dossier, pieces jointes, thread parent
- tables M2M dediees pour To/Cc/Bcc

### 4.3 Optimisation
- index B-tree sur `date`
- index B-tree sur `message_id`
- index GIN sur `search_vector` (FTS)

## 5. Ingestion et parsing

Commande principale: `polls/management/commands/import_enron.py`

Fonctionnalites:
- parcours recursif des `.eml`
- extraction `From`, `To`, `Cc`, `Bcc`, `Date`, `Subject`, `Message-ID`, `In-Reply-To`
- décodage MIME selon le charset déclaré et sélection d'un corps `text/plain`
- nettoyage ciblé de certains blocs de réponse, signatures et disclaimers
- creation des dossiers, collaborateurs, emails, pieces jointes
- résolution différée des relations `In-Reply-To` quand un parent est importé plus tard
- mise a jour FTS (`search_vector`)
- import incrémental par `Message-ID`; une relance peut compléter les liens de threads,
  les métadonnées de pièces jointes et les vecteurs FTS absents

Les pièces jointes reconnues par leur nom de fichier ou leur disposition MIME sont
représentées par leurs métadonnées ; leur contenu binaire n'est pas stocké dans le modèle.
Le script Pandas est un export CSV analytique distinct : il n'alimente pas la base Django.

```bash
python -m scripts.parse_emails --path ./maildir --output ./data/emails.csv
```

## 6. Installation et execution

### Prerequis

- Python 3.12+
- Docker + Docker Compose

### 1) Creer et activer l'environnement virtuel

Depuis la racine du projet, entrer dans le dossier(enron_discovery) contenant manage.py

```bash
cd enron_discovery
```

Ensuite, creer un environnement virtuel et installer les dependances:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2) Demarrer PostgreSQL (Docker)

```bash
docker compose up -d
docker compose ps
```

### 3) Appliquer les migrations Django

```bash
python manage.py makemigrations
python manage.py migrate
```

### 4) Importer les emails

Si le corpus se trouve dans `./maildir` à la racine du projet :

```bash
python manage.py import_enron --path ./maildir
```

Sinon, remplace `./maildir` par le chemin réel du dossier du corpus. Le chemin
exemple doit exister ; la commande ne peut pas importer un chemin fictif.

### 5) Lancer le serveur

```bash
python manage.py runserver
```

Configuration PostgreSQL (`docker-compose.yml` + `settings.py`) :
- DB: `enron_db`
- User: `enron`
- Mot de passe de développement défini dans Docker Compose
- Hôte local par défaut: `127.0.0.1`
- Port hôte par défaut: `5433` (surcharge possible avec `DB_HOST` et `DB_PORT`)

## 7. URLs principales

- Dashboard: `http://127.0.0.1:8000/dashboard/`
- Recherche avancee: `http://127.0.0.1:8000/search/`
- Thread detail: `http://127.0.0.1:8000/thread/<email_id>/`
- Graphe d'influence (optionnel): `http://127.0.0.1:8000/influence/`
- Admin Django: `http://127.0.0.1:8000/admin/`

## 8. Fonctionnalites web (cahier des charges)

### Dashboard global
- volume des emails par mois
- top 10 expediteurs les plus actifs

### Moteur de recherche avancee
- recherche par mots-cles (FTS PostgreSQL)
- filtre expediteur
- filtre plage de dates
- pagination des resultats

### Explorateur de threads
- affichage d'un email
- reconstitution chronologique de la conversation (racine + reponses)

### Graphe d'influence (optionnel)
- connexions expediteur -> destinataire les plus frequentes
- filtre optionnel par utilisateur

## 9. Verification rapide post-import

Compter les emails importes:

```bash
python3 manage.py shell -c "from polls.models import Email,Employee,Attachment; print('Emails:', Email.objects.count(), 'Employees:', Employee.objects.count(), 'Attachments:', Attachment.objects.count())"
```

Compter les fichiers source:

```bash
find ./maildir -type f | wc -l
```

## 9bis. Qualite des donnees et correction des dates

Le corpus Enron est connu pour contenir des problemes d'integrite (messages rediges, adresses corrigees, en-tetes heterogenes). Pour eviter les dates aberrantes dans les graphiques (ex: annee 2044 issue d'un parsing ambigu), l'import applique une validation simple:

- date invalide ou non parsable => `NULL`
- annee hors plage plausible du corpus (`1990-2010`) => `NULL`

Cette regle est appliquee a l'import et au dashboard mensuel pour conserver des statistiques coherentes.

## 10. Tests

La suite comprend 12 tests Django dans `polls/tests.py` pour les vues, le parsing MIME,
les pièces jointes et la résolution différée des threads. Trois tests autonomes dans
`scripts/test_email_parser.py` couvrent le décodage MIME,
la détection des pièces jointes et l'export Pandas.

- page d'accueil (`home`)
- dashboard (`dashboard`)
- recherche avancée (`search_emails`)
- explorateur de threads (`thread_detail`)
- graphe d'influence (`influence_graph`)
- liste paginée des emails (`email_list`)

### Lancer les tests

Depuis la racine du projet:

```bash
source .venv/bin/activate
docker compose up -d
TEST_DB_NAME=test_enron_discovery python manage.py test polls -v 2
```

Le nom dédié évite de toucher à une base de test préexistante. Django crée cette
base pour l'exécution puis la supprime à la fin.

Exécuter un test spécifique

```bash
python manage.py test polls.tests.EnronViewsTestCase.test_search_by_keyword_fts -v 2
```

Les tests autonomes du parseur se lancent avec :

```bash
python -m unittest scripts.test_email_parser -v
```

<!-- ## 10. Couverture des objectifs du sujet

- Modelisation SQL normalisee: OK
- Contraintes (FK, unicite): OK
- Optimisation FTS (GIN): OK
- Ingestion/parsing des `.eml`: OK
- Gestion `In-Reply-To`: OK
- Dashboard: OK
- Recherche avancee: OK
- Explorateur de threads: OK
- Graphe d'influence: optionnel, implemente

## 11. Remarques de rendu

- ne pas versionner la base de donnees
- ne pas versionner `maildir/`
- conserver un historique Git propre (commits atomiques)
- inclure une courte modelisation (MCD) dans le document demande -->

## 12. Auteur(s)

Projet realise dans le cadre du cours de Structuration des Donnees (2026).

Redige par [WADE Abdou](https://github.com/WADE57) et [TCHAGANO Bahissou](https://github.com/TCHAGANO).
