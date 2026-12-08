#!/usr/bin/env bash
set -euo pipefail

ES_URL="${ES_URL:-http://localhost:9200}"
ILM_POLICY="voltgrid-ilm-policy"
INDEX_TEMPLATE="voltgrid-logs-template"
WRITE_ALIAS="voltgrid-logs"
INITIAL_INDEX="voltgrid-logs-000001"

echo "==> [1/4] Waiting for Elasticsearch at ${ES_URL}..."
for i in $(seq 1 60); do
  if curl --noproxy '*' -sf "${ES_URL}/_cluster/health" | grep -qE '"status":"(green|yellow)"'; then
    echo "    Elasticsearch is ready."
    break
  fi
  if [ "$i" -eq 60 ]; then
    echo "ERROR: Elasticsearch did not become ready in time." >&2
    exit 1
  fi
  sleep 2
done

echo "==> [2/4] Creating/Updating ILM policy '${ILM_POLICY}'..."
curl --noproxy '*' -sf -X PUT "${ES_URL}/_ilm/policy/${ILM_POLICY}" \
  -H "Content-Type: application/json" \
  -d '{
    "policy": {
      "phases": {
        "hot": {
          "min_age": "0ms",
          "actions": {
            "rollover": {
              "max_size": "50mb",
              "max_age": "1d"
            }
          }
        },
        "delete": {
          "min_age": "7d",
          "actions": {
            "delete": {}
          }
        }
      }
    }
  }'
echo ""

echo "==> [3/4] Creating/Updating Index Template '${INDEX_TEMPLATE}' with strict explicit mapping..."
curl --noproxy '*' -sf -X PUT "${ES_URL}/_index_template/${INDEX_TEMPLATE}" \
  -H "Content-Type: application/json" \
  -d '{
    "index_patterns": ["voltgrid-logs-*"],
    "priority": 500,
    "template": {
      "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "index.lifecycle.name": "voltgrid-ilm-policy",
        "index.lifecycle.rollover_alias": "voltgrid-logs"
      },
      "mappings": {
        "dynamic": "strict",
        "properties": {
          "@timestamp":   { "type": "date" },
          "station_id":   { "type": "keyword" },
          "city":         { "type": "keyword" },
          "service":      { "type": "keyword" },
          "status":       { "type": "keyword" },
          "data_quality": { "type": "keyword" },
          "dq_reason":    { "type": "keyword" },
          "http_status":  { "type": "integer" },
          "latency_ms":   { "type": "float" },
          "power_kw":     { "type": "float" },
          "location":     { "type": "geo_point" },
          "message":      { "type": "text" }
        }
      }
    }
  }'
echo ""

echo "==> [4/4] Bootstrapping initial index '${INITIAL_INDEX}' with write alias '${WRITE_ALIAS}'..."
HTTP_CODE=$(curl --noproxy '*' -s -o /dev/null -w "%{http_code}" "${ES_URL}/${INITIAL_INDEX}")
if [ "${HTTP_CODE}" = "404" ]; then
  curl --noproxy '*' -sf -X PUT "${ES_URL}/${INITIAL_INDEX}" \
    -H "Content-Type: application/json" \
    -d '{
      "aliases": {
        "voltgrid-logs": {
          "is_write_index": true
        }
      }
    }'
  echo ""
else
  echo "    Index '${INITIAL_INDEX}' already exists (HTTP ${HTTP_CODE}), skipping creation."
fi

echo "==> Elasticsearch initialization complete!"
