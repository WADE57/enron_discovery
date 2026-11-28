---
title: "Enron Discovery"
subtitle: "Rapport de projet — Structuration des données"
author:
  - "WADE Abdou"
  - "TCHAGANO Bahissou"
date: "19 Mars 2026"
lang: fr-FR
---

# Résumé

Enron Discovery est une application web de recherche et d’exploration d’un corpus d’emails. Elle transforme des fichiers `.eml` en données relationnelles stockées dans PostgreSQL, puis propose des pages de consultation, de recherche plein texte, d’analyse par période et d’exploration des conversations.

Le projet s’appuie sur Django pour le modèle de données, l’accès à la base et le rendu des pages. Une commande Django dédiée parcourt le corpus et importe les messages, leurs participants, leurs dossiers et les métadonnées des pièces jointes. PostgreSQL fournit la recherche plein texte et les index associés.

La validation effectuée pour cette version comprend 12 tests Django réussis, trois tests unitaires du parsing/export Pandas réussis et un contrôle système Django sans anomalie. Les résultats mesurés lors de la relance complète de l'importeur, y compris les compteurs d'emails, les pièces jointes MIME détectées, les vecteurs FTS et les réponses candidates, sont détaillés plus bas.

# Contexte et objectifs

Le corpus Enron est un ensemble volumineux d’emails provenant de l’entreprise Enron. Les messages sont fournis sous forme de fichiers, souvent organisés en dossiers, et contiennent des en-têtes hétérogènes ainsi que des références aux réponses précédentes.

Le projet vise à rendre ces données consultables au moyen d’une application qui permet de :

- structurer les messages et les personnes dans une base relationnelle ;
- rechercher des termes dans le sujet et le corps des emails ;
- filtrer les résultats par expéditeur et par dates ;
- consulter les messages et reconstruire des conversations ;
- visualiser des statistiques par mois et les expéditeurs les plus actifs ;
- explorer les relations d’envoi entre expéditeurs et destinataires.

La source du corpus est le [Enron Email Dataset de Carnegie Mellon University](https://www.cs.cmu.edu/~enron/). La taille globale du corpus est décrite comme supérieure à 500 000 emails dans la documentation du projet. Ce chiffre ne représente pas nécessairement le nombre de messages importés dans la base utilisée pour la démonstration.

# Architecture technique

L’application suit une architecture web classique :

1. Le navigateur envoie une requête HTTP.
2. Django associe l’URL à une vue.
3. La vue interroge les modèles Django, qui accèdent à PostgreSQL.
4. Django rend un template HTML et renvoie la réponse au navigateur.
5. La commande d’import alimente séparément PostgreSQL à partir du corpus de fichiers.

| Composant | Rôle |
|---|---|
| Python 3.12 | Langage de l’application et de l’import |
| Django 5.2 | Modèles, vues, routes, templates, migrations et tests |
| PostgreSQL 16 | Stockage relationnel et recherche plein texte |
| Docker Compose | Démarrage local de PostgreSQL |
| `psycopg2-binary` | Connexion de Django à PostgreSQL |
| Pandas | Export tabulaire CSV par lots pour l'analyse exploratoire |
| Chart.js | Graphique mensuel du tableau de bord, chargé côté navigateur |

La base PostgreSQL de développement est exposée sur le port hôte `5433` par défaut. Les paramètres de connexion peuvent être surchargés avec `DB_HOST` et `DB_PORT`. Les valeurs de développement ne constituent pas une configuration de production.

# Modèle conceptuel des données

## Entités principales

| Entité | Attributs principaux | Rôle |
|---|---|---|
| **Employee** | `id`, `email` (unique), `name` | Personne identifiée par son adresse email |
| **Folder** | `id`, `name` | Dossier d’origine du message dans l’arborescence |
| **Email** | `id`, `message_id` (unique), `date`, `subject`, `body`, `search_vector` | Message importé et indexable |
| **Attachment** | `id`, `filename`, `content_type`, `size` | Métadonnées d’une pièce jointe associée à un email |

![MCD synthétique des entités et cardinalités du projet](rapport_mcd.png)

## Relations et cardinalités

| Relation | Cardinalités | Implémentation |
|---|---|---|
| Un employé envoie des emails | Un email a exactement un expéditeur ; un employé peut envoyer zéro à plusieurs emails | Clé étrangère `Email.from_employee` |
| Un email a des destinataires **To** | Un email peut avoir zéro à plusieurs destinataires ; un employé peut recevoir plusieurs emails | Relation plusieurs-à-plusieurs `to_employees` |
| Un email a des destinataires **Cc** | Même cardinalité que To | Relation plusieurs-à-plusieurs `cc_employees` |
| Un email a des destinataires **Bcc** | Même cardinalité que To | Relation plusieurs-à-plusieurs `bcc_employees` |
| Un dossier contient des emails | Un email peut ne pas avoir de dossier ou en avoir un ; un dossier peut contenir plusieurs emails | Clé étrangère nullable `Email.folder` |
| Un email répond à un autre email | Une réponse peut avoir zéro ou un parent ; un email peut avoir plusieurs réponses | Clé étrangère récursive `Email.in_reply_to` |
| Un email possède des pièces jointes | Un email peut avoir zéro à plusieurs pièces jointes ; une pièce jointe appartient à un email | Clé étrangère `Attachment.email` |

Les trois catégories de destinataires sont conservées séparément : elles n’ont pas la même signification dans les en-têtes d’un message. Les relations plusieurs-à-plusieurs sont matérialisées par les tables de liaison générées par Django.

## Modèle relationnel et intégrité

Les modèles Django imposent l’unicité des adresses des employés et des identifiants `message_id`. Les clés étrangères maintiennent les relations entre messages, expéditeurs, dossiers et pièces jointes.

La suppression d’un employé entraîne la suppression des emails dont il est l’expéditeur. La suppression d’un dossier ou d’un parent de conversation conserve les emails concernés en mettant la relation correspondante à `NULL`. La suppression d’un email entraîne celle de ses pièces jointes. Les destinataires To, Cc et Bcc sont stockés dans trois relations distinctes.

Cette séparation réduit la répétition des informations relatives aux personnes et aux messages. Elle constitue une structure relationnelle normalisée adaptée aux fonctionnalités du projet. Les contraintes métier supplémentaires, telles que la déduplication d’une pièce jointe par empreinte de contenu, ne sont pas implémentées.

# Indexation et recherche

Le modèle `Email` contient des index sur la date, l’identifiant du message et le champ PostgreSQL `search_vector`. L’index GIN sur `search_vector` est destiné à accélérer les recherches plein texte.

À l’import, le champ de recherche est alimenté à partir du sujet et du corps avec `SearchVector("subject", "body")`. La vue de recherche applique `SearchQuery` et classe les résultats avec `SearchRank`. Elle accepte également un filtre sur l’adresse de l’expéditeur et des bornes de dates.

La configuration linguistique de la recherche n’est pas explicitement fixée dans l’appel à `SearchVector` ou `SearchQuery` ; elle dépend donc de la configuration PostgreSQL/Django par défaut. Une pondération différente du sujet et du corps n’est pas implémentée. Aucun benchmark de durée ou de charge n’a été réalisé : les index sont des choix d’optimisation de conception, pas une preuve de performance mesurée.

# Pipeline d’importation

La commande `polls/management/commands/import_enron.py` reçoit le chemin racine du corpus avec l’option obligatoire `--path`. Elle parcourt récursivement les fichiers et utilise le parseur MIME partagé de `scripts/email_parser.py`, basé sur la bibliothèque Python `email` et `BytesParser(policy=policy.default)`.

## Étapes de traitement

1. Vérification du chemin et décompte des fichiers présents.
2. Chargement en mémoire des `message_id` déjà présents pour éviter les réinsertions.
3. Création ou récupération du dossier correspondant au répertoire courant.
4. Lecture du fichier `.eml` et extraction des en-têtes expéditeur, destinataires, date, sujet, identifiant et réponse.
5. Création ou récupération des employés ; un expéditeur de remplacement est utilisé si l’en-tête expéditeur est absent.
6. Extraction du premier corps texte `text/plain` non vide, décodé selon le charset MIME déclaré ; les octets non décodables sont remplacés. Certains blocs de réponse, signatures et disclaimers sont retirés à l’aide de motifs ciblés.
7. Validation des dates : les dates non analysables ou hors de la plage 1990–2010 sont enregistrées comme nulles.
8. Création de l’email et association distincte des destinataires To/Cc/Bcc.
9. Enregistrement idempotent des métadonnées des pièces jointes reconnues par leur nom ou leur disposition MIME ; le contenu binaire n’est pas stocké.
10. Alimentation du champ de recherche plein texte, puis résolution différée des relations `In-Reply-To` par lots, y compris pour les messages déjà présents en base.
11. Affichage d’un bilan comprenant notamment les messages importés, déjà présents, ignorés, en erreur, les dates invalides, les liens de thread résolus, les parents introuvables et les champs FTS manquants.

L’import est incrémental par `message_id`, mais les enregistrements de messages sont créés individuellement : le code ne met pas en œuvre `bulk_create` pour les emails. Les liens de thread sont mis à jour avec `bulk_update` par lots.

Lors d’une relance, les emails déjà présents ne voient pas leurs champs principaux (sujet, corps, date et participants) réécrits. La nouvelle logique MIME s’applique aux nouveaux emails ; une correction rétroactive des corps déjà importés nécessite une réimportation dans une base reconstruite ou une procédure de mise à jour dédiée.

## Export tabulaire Pandas

Le script `python -m scripts.parse_emails` partage le parseur MIME et écrit un CSV à l’aide de DataFrames Pandas limités à des lots de 5 000 lignes. C’est une voie d’export et d’analyse exploratoire distincte : elle n’alimente pas directement les modèles Django ni la base PostgreSQL. L’import principal repose sur le module Python `email` et l’ORM Django, pas sur Pandas ; le critère d’un pipeline Pandas d’ingestion est donc seulement partiellement couvert par le projet.

## Limites du pipeline

- Si un message parent n’est absent à la fois de la base et des sources parcourues, sa relation ne peut pas être résolue ; ces cas sont comptabilisés comme parents introuvables.
- Le parseur sélectionne le premier corps texte `text/plain` non vide ; les messages ne contenant que du HTML ne sont pas convertis en texte.
- Le nettoyage de signature et de disclaimer est fondé sur quelques motifs connus et ne supprime pas toutes les signatures du corpus.
- Les pièces jointes ne sont conservées que sous forme de métadonnées.
- Les emails déjà présents ne sont pas automatiquement re-parsés pour remplacer leurs champs principaux.
- La commande valide les dates selon une plage choisie pour ce corpus ; cette règle doit être réévaluée si d’autres sources sont importées.

# Fonctionnalités de l’application

| Page | Fonctionnement |
|---|---|
| Accueil (`/`) | Affiche les volumes d’emails et d’employés ainsi que les cinq principaux expéditeurs |
| Tableau de bord (`/dashboard/`) | Agrège les emails par mois dans la plage 1990–2010, affiche les dix principaux expéditeurs et un graphique mensuel |
| Recherche (`/search/`) | Recherche plein texte, filtres expéditeur et dates, classement par pertinence et pagination de 20 résultats |
| Détail d’un thread (`/thread/<id>/`) | Remonte au message racine puis collecte récursivement les réponses et les affiche chronologiquement |
| Graphe d’influence (`/influence/`) | Présente sous forme de tableau les 100 paires expéditeur–destinataire To les plus fréquentes ; filtre facultatif par adresse |
| Liste des emails (`/emails/`) | Affiche les emails par date, avec pagination de 50 éléments |
| Administration (`/admin/`) | Interface Django d’administration |

Le « graphe d’influence » actuel est une liste tabulaire, et non une visualisation de réseau. Son calcul s’appuie sur les destinataires To ; les relations Cc et Bcc n’y sont pas incluses. La recherche d’expéditeur utilise une correspondance partielle d’adresse.

# Installation et utilisation

Depuis le dossier parent qui contient le sous-dossier `enron_discovery`, les commandes de démarrage local sont :

```bash
cd enron_discovery
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
docker compose up -d
python manage.py migrate
```

Après avoir téléchargé et extrait le corpus dans un répertoire `maildir`, lancer l’import :

```bash
python manage.py import_enron --path ./maildir
```

Pour compter les lignes importées et lancer l’application :

```bash
python manage.py shell -c "from polls.models import Email, Employee, Attachment; print('Emails:', Email.objects.count(), 'Employés:', Employee.objects.count(), 'Pièces jointes:', Attachment.objects.count())"
python manage.py runserver
```

L’application est ensuite accessible sur `http://127.0.0.1:8000/`. Les pages principales sont `/dashboard/`, `/search/`, `/influence/`, `/emails/` et `/admin/`.

`makemigrations` n’est pas requis à chaque installation : il faut le lancer lorsqu’un changement de modèle doit produire une nouvelle migration. Pour une base neuve avec les migrations déjà fournies, `migrate` suffit.

# Vérifications et tests

## Éléments confirmés

- `python manage.py check` : aucune anomalie détectée.
- Les tests Django ont été exécutés contre PostgreSQL 16 dans un conteneur Python 3.12 et une base de test dédiée.
- Les tests autonomes du parseur MIME et de l’export Pandas ont été exécutés avec le Python 3.12 de l’environnement du projet.
- Les compteurs de la base de développement et les compteurs d’une relance de l’importeur sont indiqués ci-dessous séparément.

La suite de tests valide les comportements couverts par ses cas de test. Elle ne constitue pas un benchmark et ne démontre pas à elle seule l’exhaustivité de toutes les données du corpus.

## Tests automatisés

Le fichier `polls/tests.py` contient douze tests couvrant l’accueil, le tableau de bord, la recherche par mot-clé, expéditeur et dates, la pagination, les threads, l’influence, la liste des emails, la résolution différée et un import MIME intégral sur un jeu de fichiers réduit.

Commande à exécuter depuis `enron_discovery` avec PostgreSQL démarré :

```bash
source .venv/bin/activate
docker compose up -d
TEST_DB_NAME=test_enron_discovery python manage.py test polls -v 2
```

Résultat observé : **12 tests Django réussis**. L’exécution fournie depuis l’environnement du projet a utilisé une base PostgreSQL isolée nommée `test_enron_discovery`, créée puis supprimée par Django.

Dans cet environnement, `makemigrations` n’a détecté aucun changement de modèle et `migrate` n’avait aucune migration à appliquer à la base de développement.

Trois tests unitaires ont également réussi pour le décodage d’un charset ISO-8859-1, l’extraction d’un corps texte et d’une pièce jointe MIME, et l’export CSV Pandas :

```bash
python -m unittest scripts.test_email_parser -v
```

Un contrôle manuel avec le serveur de développement a également confirmé des réponses HTTP 200 sur `/`, `/search/` et `/dashboard/`. Le chemin `/favicon.ico` renvoie 404, car aucune icône dédiée n’est fournie.

## Résultats de l’import

La base de développement contenait avant la relance de l’importeur **517 401 emails**, **87 403 employés**, **0 pièce jointe enregistrée**, **0 vecteur FTS manquant** et **0 relation parent renseignée**. Le répertoire source contenait **517 401 fichiers**.

La relance complète a parcouru les **517 401 fichiers** : **0 nouvel email**, **517 401 déjà présents**, **0 ignoré** et **0 erreur de parsing**. Elle a trouvé **0 réponse candidate**, créé **0 lien de thread**, relevé **0 parent introuvable** et terminé avec **0 vecteur FTS vide**. L’état final demeure **517 401 emails**, **87 403 employés**, **0 pièce jointe enregistrée** et **0 relation parent**. L’index `email_fts_gin_idx` sur `search_vector` a également été confirmé dans le catalogue PostgreSQL.

Le résultat de zéro pièce jointe est vérifié comme absence de partie MIME de premier niveau reconnue par le parseur, mais ne prouve pas l’absence de pièces jointes dans l’ensemble du corpus. Une recherche textuelle trouve des chaînes `Content-Disposition` et `filename` dans des fichiers ; l’inspection d’un exemple (`platter-p/sent_items/14.`) montre que ces en-têtes MIME sont inclus dans le corps d’un message transféré dont le type MIME racine est `text/plain`. Ils ne constituent donc pas des pièces jointes MIME directes pour l’importeur. De même, certains fichiers contiennent des lignes `In-Reply-To` ou `References` dans des messages cités, mais aucune de ces valeurs n’a été exposée comme en-tête du message racine par le parseur ; le bilan n’a donc trouvé aucune réponse candidate. La reconstruction des threads est validée par le test d’intégration synthétique, tandis que le corpus réel ne fournit actuellement aucun lien racine à exploiter.

# Limites et améliorations envisagées

1. **Threads du corpus** : le parseur n’a trouvé aucune réponse candidate dans les en-têtes racine et aucune relation n’est enregistrée. Des chaînes `In-Reply-To` et `References` apparaissent dans des contenus cités ; elles ne suffisent pas à reconstruire les conversations sans analyse dédiée de ces messages imbriqués.
2. **Corps HTML** : ajouter éventuellement une conversion HTML-vers-texte pour les messages sans partie `text/plain`.
3. **Nettoyage des signatures** : étendre les motifs avec des exemples vérifiés du corpus et conserver des tests de non-régression.
4. **Recherche plein texte** : définir explicitement la configuration linguistique et mesurer la pertinence sur un jeu de requêtes choisi.
5. **Performances** : mesurer l’import et les requêtes sur un environnement et un volume documentés avant d’annoncer un gain.
6. **Analyse des interactions** : inclure éventuellement Cc/Bcc et remplacer la table actuelle par un vrai graphe interactif.
7. **Mise en production** : externaliser les secrets, désactiver le mode debug, ajouter l’authentification requise et utiliser un serveur WSGI/ASGI de production plutôt que `runserver`.
8. **Index redondant possible** : `message_id` est unique et possède également un index déclaré ; évaluer puis supprimer l’index additionnel si la base confirme qu’il est redondant.

# Conclusion

Enron Discovery met en œuvre le parsing de fichiers email, une modélisation relationnelle, le stockage PostgreSQL, la recherche plein texte et une interface Django. Le parseur MIME partagé assure le traitement des corps texte et des métadonnées des pièces jointes ; l’importeur effectue une passe différée pour reconstruire les liens de réponse. Pandas est utilisé dans une voie distincte d’export CSV.

Les tests automatisés ont réussi dans un environnement PostgreSQL dédié et les compteurs d’import consignés ci-dessus décrivent l’état réellement observé. Les limites concernant les parents absents, le contenu HTML, les signatures et les performances restent explicitement documentées.

# Références

- Carnegie Mellon University, [Enron Email Dataset](https://www.cs.cmu.edu/~enron/).
- Django, [Documentation de la version 5.2](https://docs.djangoproject.com/en/5.2/).
- PostgreSQL, [Full Text Search](https://www.postgresql.org/docs/16/textsearch.html).
- Python, [Package `email`](https://docs.python.org/3/library/email.html).
- Code du projet : modèles `polls/models.py`, vues `polls/views.py`, commande `polls/management/commands/import_enron.py` et tests `polls/tests.py`.
