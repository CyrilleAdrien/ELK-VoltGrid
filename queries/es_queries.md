# Requêtes Elasticsearch Query DSL — VoltGrid Observability

Ces 4 requêtes sont prêtes à être copiées et exécutées directement dans **Kibana Dev Tools** (`http://localhost:5601/app/dev_tools#/console`) sur l'alias `voltgrid-logs`.

---

## 1. Filtrage des erreurs HTTP >= 500 sur la dernière heure

Utilise le contexte `filter` (sans calcul de score `_score`, donc mis en cache par Elasticsearch) pour isoler rapidement les incidents serveur (`500`, `502`, `503`) survenus au cours des 60 dernières minutes, triés du plus récent au plus ancien.

```json
GET voltgrid-logs/_search
{
  "size": 25,
  "sort": [
    { "@timestamp": { "order": "desc" } }
  ],
  "query": {
    "bool": {
      "filter": [
        {
          "range": {
            "@timestamp": {
              "gte": "now-1h",
              "lte": "now"
            }
          }
        },
        {
          "range": {
            "http_status": {
              "gte": 500
            }
          }
        }
      ]
    }
  },
  "_source": [
    "@timestamp",
    "station_id",
    "city",
    "service",
    "http_status",
    "latency_ms",
    "status",
    "message"
  ]
}
```

---

## 2. Agrégation `percentiles` (P50, P95, P99) de `latency_ms` par `service`

Calcule les indicateurs de latence SLA/SLO (médiane P50, P95 et queue de distribution P99) pour chaque microservice applicatif (`payment`, `rfid-auth`, `charging-session`, `telemetry`) avec `size: 0` pour ne retourner que les résultats agrégés.

```json
GET voltgrid-logs/_search
{
  "size": 0,
  "query": {
    "bool": {
      "filter": [
        { "exists": { "field": "service" } },
        { "exists": { "field": "latency_ms" } }
      ]
    }
  },
  "aggs": {
    "by_service": {
      "terms": {
        "field": "service",
        "size": 10
      },
      "aggs": {
        "latency_percentiles": {
          "percentiles": {
            "field": "latency_ms",
            "percents": [50, 95, 99]
          }
        },
        "avg_latency": {
          "avg": {
            "field": "latency_ms"
          }
        }
      }
    }
  }
}
```

---

## 3. Répartition des anomalies Data Quality par `dq_reason`

Mesure le volume d'événements non conformes (`data_quality: "KO"`) ventilé par motif de rejet (`missing_station_id`, `negative_power`, `parse_error`), ainsi que la répartition globale `OK` vs `KO`.

```json
GET voltgrid-logs/_search
{
  "size": 0,
  "aggs": {
    "global_data_quality": {
      "terms": {
        "field": "data_quality",
        "size": 5
      }
    },
    "ko_anomalies": {
      "filter": {
        "term": {
          "data_quality": "KO"
        }
      },
      "aggs": {
        "by_dq_reason": {
          "terms": {
            "field": "dq_reason",
            "size": 10,
            "order": { "_count": "desc" }
          }
        }
      }
    }
  }
}
```

---

## 4. Top stations en état `FAULTED`

Identifie les bornes de recharge générant le plus d'incidents `FAULTED`, enrichies de leur ville, de leur latence moyenne lors des pannes et de la date du dernier incident enregistré.

```json
GET voltgrid-logs/_search
{
  "size": 0,
  "query": {
    "bool": {
      "filter": [
        { "term": { "status": "FAULTED" } },
        { "exists": { "field": "station_id" } }
      ]
    }
  },
  "aggs": {
    "top_faulted_stations": {
      "terms": {
        "field": "station_id",
        "size": 10,
        "order": { "_count": "desc" }
      },
      "aggs": {
        "city": {
          "terms": {
            "field": "city",
            "size": 1
          }
        },
        "avg_fault_latency_ms": {
          "avg": {
            "field": "latency_ms"
          }
        },
        "last_incident": {
          "max": {
            "field": "@timestamp"
          }
        }
      }
    }
  }
}
```
