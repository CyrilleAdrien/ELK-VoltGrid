# VoltGrid Observability — Plateforme ELK & Grafana avec Contrôle Data Quality

[![Elasticsearch](https://img.shields.io/badge/Elasticsearch-8.15.0-005571?logo=elasticsearch&logoColor=white)](https://www.elastic.co/elasticsearch)
[![Logstash](https://img.shields.io/badge/Logstash-8.15.0-005571?logo=logstash&logoColor=white)](https://www.elastic.co/logstash)
[![Kibana](https://img.shields.io/badge/Kibana-8.15.0-005571?logo=kibana&logoColor=white)](https://www.elastic.co/kibana)
[![Grafana](https://img.shields.io/badge/Grafana-11.2.0-F46800?logo=grafana&logoColor=white)](https://grafana.com/)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)

## Contexte métier

**VoltGrid** est un opérateur de bornes de recharge électrique déployé dans 10 grandes métropoles françaises (Paris, Lyon, Marseille, Bordeaux, Lille, Nantes, Toulouse, Strasbourg, Nice et Rennes).

Ce projet met en œuvre une **plateforme d'observabilité et de gouvernance de la qualité des données (Data Quality) de bout en bout**, prête à être déployée localement via Docker Compose. Elle supervise en temps réel :
- Les **microservices applicatifs** : API de paiement (`payment`), authentification RFID (`rfid-auth`), gestion des sessions de charge (`charging-session`) et télémétrie matérielle (`telemetry`).
- L'**état opérationnel du parc de bornes** : détection des pics de latence (> 1500 ms), erreurs HTTP 5xx et pannes matérielles (`FAULTED`) géolocalisées.
- La **qualité des données ingérées (Data Quality Gate)** : détection automatique des identifiants de borne manquants, puissances négatives aberrantes et trames corrompues/non parsables avant indexation.

---

## Architecture technique

```mermaid
flowchart LR
    SIM["Simulateur Python<br/>(voltgrid_sim.py)<br/>70% JSON / 30% Texte brut"] --> LOG["Fichier temps réel<br/>./logs/voltgrid.log"]
    LOG --> LS["Logstash 8.15.0<br/>Parsing JSON + Grok<br/>Règles Data Quality<br/>Enrichissement geo_point<br/>Whitelist schéma strict"]
    LS -->|"Alias voltgrid-logs"| ES["Elasticsearch 8.15.0<br/>ILM: rollover 50mb / 1d<br/>Rétention: delete 7d<br/>Mapping dynamic: strict"]
    ES --> KB["Kibana 8.15.0<br/>Dev Tools & Exploration<br/>localhost:5601"]
    ES --> GF["Grafana 11.2.0<br/>Provisioning As Code<br/>Production QoS & Data Quality<br/>localhost:3000"]
```

---

## Choix d'ingénierie clés

### 1. Gestion du cycle de vie des index (ILM)
Le script `scripts/init_es.sh` configure une politique ILM `voltgrid-ilm-policy` associée à l'index template `voltgrid-logs-template` :
- **Phase `hot`** : rollover automatique dès que l'index atteint **`50mb`** ou **`1d`** (via l'alias d'écriture `voltgrid-logs` initialisé sur `voltgrid-logs-000001`).
- **Phase `delete`** : purge automatique après **`7d`** pour maîtriser les coûts de stockage et éviter la saturation disque.
- **Topologie optimisée mono-nœud** : `number_of_shards: 1`, `number_of_replicas: 0` (cluster `green` dès le démarrage).

### 2. Mapping explicite strict (`"dynamic": "strict"`)
Plutôt que de laisser Elasticsearch inférer les types dynamiquement (source fréquente de *mapping explosions* et d'erreurs d'agrégation), le schéma est verrouillé :
- `keyword` pour les dimensions de filtrage/agrégation (`station_id`, `city`, `service`, `status`, `data_quality`, `dq_reason`).
- `integer` / `float` pour les métriques numériques (`http_status`, `latency_ms`, `power_kw`).
- `geo_point` pour la cartographie native (`location` au format `"lat,lon"`).
- `date` pour `@timestamp` et `text` pour la recherche plein texte sur `message`.
- En complément, le pipeline Logstash applique une **whitelist stricte** en fin de traitement pour garantir qu'aucun champ parasite (`@version`, `host`, champs inconnus issus de JSON malformés) ne provoque de rejet côté Elasticsearch.

### 3. Parsing multi-format & Data Quality Gate dans Logstash
Le pipeline `logstash/pipeline/logstash.conf` traite de manière transparente un flux hétérogène :
- **70% JSON structuré** (filtre `json`) et **30% texte brut API** (filtre `grok` + `date`).
- **Enrichissement géographique** : résolution automatique des coordonnées GPS par ville pour les logs texte brut afin que 100% des événements valides soient cartographiables.
- **Qualification Data Quality** : chaque document est annoté avec `data_quality` (`OK` / `KO`) et `dq_reason` :
  - `parse_error` : trame JSON tronquée ou ligne brute corrompue ne correspondant pas au pattern attendu.
  - `missing_station_id` : identifiant de station absent ou vide.
  - `negative_power` : mesure de puissance électrique négative (`power_kw < 0`).
  - `valid` : document conforme à l'ensemble des règles métier.

### 4. Observabilité "As Code" dans Grafana
Aucune configuration manuelle n'est requise après le démarrage :
- La datasource **`Elasticsearch-VoltGrid`** (`uid: elasticsearch-voltgrid`) est provisionnée automatiquement dans `grafana/provisioning/datasources/elasticsearch.yml`.
- Les 2 dashboards (`production_qos.json` et `data_quality_governance.json`) sont chargés au démarrage dans le dossier **VoltGrid** via `grafana/provisioning/dashboards/dashboards.yml`.

---

## Arborescence du projet

```text
ELK-VoltGrid/
├── docker-compose.yml                           # Stack ELK 8.15.0 + Grafana 11.2.0
├── scripts/
│   └── init_es.sh                               # Initialisation ILM, Index Template strict & alias
├── simulator/
│   └── voltgrid_sim.py                          # Simulateur temps réel (stdlib Python uniquement)
├── logstash/
│   └── pipeline/
│       └── logstash.conf                        # Pipeline ETL : parsing, DQ, enrichissement geo_point
├── logs/
│   └── .gitkeep                                 # Répertoire d'échange pour voltgrid.log
├── queries/
│   └── es_queries.md                            # 4 requêtes Query DSL prêtes pour Kibana Dev Tools
├── grafana/
│   └── provisioning/
│       ├── datasources/
│       │   └── elasticsearch.yml                # Datasource Elasticsearch-VoltGrid as code
│       └── dashboards/
│           ├── dashboards.yml                   # Provider Grafana
│           ├── production_qos.json              # Dashboard 1 : Production & QoS
│           └── data_quality_governance.json     # Dashboard 2 : Data Quality & Gouvernance
├── .gitignore
└── README.md
```

---

## Quickstart

### Prérequis
- **Docker** et **Docker Compose** (v2+)
- **Python 3.9+** (aucune dépendance externe à installer)
- `curl` et `bash`

### 1. Cloner le dépôt et démarrer la stack
```bash
git clone https://github.com/CyrilleAdrien/ELK-VoltGrid.git
cd ELK-VoltGrid
docker compose up -d
```

### 2. Initialiser Elasticsearch (ILM, Template strict & index initial)
```bash
./scripts/init_es.sh
```

### 3. Lancer le simulateur de télémétrie temps réel
```bash
# Exécution continue (Ctrl+C pour arrêter)
python3 simulator/voltgrid_sim.py

# Ou exécution bornée pour un test rapide (ex: 30 secondes)
python3 simulator/voltgrid_sim.py --duration 30
```

### 4. Accéder aux interfaces
| Service | URL | Identifiants |
| :--- | :--- | :--- |
| **Grafana** (Dashboards) | http://localhost:3000 | `admin` / `admin` |
| **Kibana** (Dev Tools & Discover) | http://localhost:5601 | Aucun (sécurité désactivée en local) |
| **Elasticsearch** (API REST) | http://localhost:9200 | Aucun |

---

## KPIs supervisés

### Dashboard 1 — Production & QoS (`VoltGrid - Production & QoS`)
| KPI | Type de visualisation | Objectif métier |
| :--- | :--- | :--- |
| **Volume de requêtes dans le temps** | Time series (Total vs HTTP 5xx) | Suivre la charge trafic et corréler les pics d'erreurs |
| **Taux d'erreur HTTP 5xx (%)** | Stat avec seuils (5% / 10%) | Mesurer le respect du SLO de disponibilité API |
| **Latence P95 par service** | Time series (`percentiles` 95) | Identifier rapidement quel microservice dégrade l'expérience conducteur |
| **Carte Geomap des bornes** | Geomap multi-couches (`geohash_grid`) | Localiser en un coup d'œil les bornes françaises et mettre en évidence les `FAULTED` en rouge |
| **Top stations `FAULTED`** | Bar gauge | Prioriser les interventions de maintenance terrain |

### Dashboard 2 — Data Quality & Gouvernance (`VoltGrid - Data Quality & Gouvernance`)
| KPI | Type de visualisation | Objectif métier |
| :--- | :--- | :--- |
| **Taux de conformité global (%)** | Gauge (seuils 85% / 92%) | Piloter la fiabilité globale du pipeline d'ingestion |
| **Répartition par `dq_reason`** | Donut chart & Bar gauge | Quantifier les causes racines (`missing_station_id`, `negative_power`, `parse_error`) |
| **Tendance des anomalies KO** | Stacked bar time series | Détecter une régression de firmware ou de contrat d'interface |
| **Journal des derniers logs `KO`** | Table détaillée (`raw_data`) | Inspecter le payload brut et le motif exact pour faciliter le débogage |

---

## Requêtes Query DSL de référence

Des requêtes Elasticsearch prêtes à l'emploi (erreurs HTTP >= 500 sur la dernière heure, percentiles P50/P95/P99 par service, répartition Data Quality et top stations `FAULTED`) sont documentées dans [`queries/es_queries.md`](queries/es_queries.md).

---

## Nettoyage complet

Pour arrêter la stack et supprimer les volumes Docker persistants :
```bash
docker compose down -v
rm -f logs/voltgrid.log
```
