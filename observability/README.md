# Local observability stack (D-4.7)

The control plane emits one OTel tree per ticket:

```
ticket
└── stage_run
    ├── gen_ai.chat
    ├── mcp.tool
    └── gate_check
```

## Run locally

1. Start the collector, Prometheus and Phoenix:

   ```sh
   docker compose -f observability/docker-compose.observability.yml up -d
   ```

2. Point the API at the collector and scrape it:

   ```sh
   export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
   export STUDIO_AUDIT_CHAIN_KEY=...   # see scripts/init_env.sh
   uv run uvicorn studio_api.app:app --port 8000
   ```

3. Open Phoenix at `http://127.0.0.1:6006` to inspect the trace, and Prometheus at
   `http://127.0.0.1:9090` to see the alert rules from
   `observability/prometheus/alerts.yml`.

The collector also forwards OTLP/HTTP to Langfuse when `LANGFUSE_OTLP_ENDPOINT` and
`LANGFUSE_OTLP_AUTH` are set. Alert rules cover tamper attempts, an invalid audit
chain, dropped egress, and 75/90/100% budget usage.
