# Workflow Gateway — signed event intake and invoice routing

A Python HTTP API and transactional SQLite system for deterministic routing of synthetic invoice events. Verifies HMAC signatures with timestamps, rejects invalid payloads, makes repeated deliveries idempotent, and gates invoices of $1,000 or more behind review. It does not send money or integrate with real accounts.

## Discovery brief
A finance operations team asks for an agent to approve invoices. Before introducing AI, map invoice intake, validation, duplicate detection, routing, exceptions, approval and downstream reconciliation. For structured invoices and fixed thresholds, a conventional workflow is safer, cheaper and easier to audit than an LLM. If later invoices arrive as unstructured documents, evaluate extraction separately, keeping approvals deterministic.

```mermaid
flowchart LR
  W[Signed webhook] --> V[Validate signature and schema]
  V --> D[Deduplicate in SQLite]
  D --> R{Amount at least $1000?}
  R -->|no| Q[Routed state]
  R -->|yes| H[Pending review]
  H -->|approve| Q
  H -->|reject| X[Rejected state]
```

## Run (Python 3.11+, standard library)
```bash
python -m unittest discover -v
export WEBHOOK_SECRET='replace-with-local-secret'
export REVIEW_KEY='replace-with-different-local-key'
python gateway.py
```
In a second terminal (with the same webhook secret): `python send_demo.py`. On Windows PowerShell use `$env:WEBHOOK_SECRET='...'` and `$env:REVIEW_KEY='...'`. Copy the event ID from the output. Then:
```bash
curl -X POST http://127.0.0.1:8080/review -H "X-Review-Key: $REVIEW_KEY" -H 'Content-Type: application/json' -d '{"event_id":"REPLACE_ID","decision":"approve","reviewer":"local-operator"}'
curl -H "X-Review-Key: $REVIEW_KEY" http://127.0.0.1:8080/metrics
```

## API specification
| Method / path | Input | Output |
|---|---|---|
| POST /webhooks/invoices | event_id, type=invoice.received, amount_cents (positive integer), X-Timestamp and X-Signature | 202 new, 200 duplicate, 401 invalid signature, 409 conflicting event, 400 invalid data |
| POST /review | event_id, decision (approve/reject), reviewer, X-Review-Key | 200 transitioned, 401 unauthorized, 409 invalid state |
| GET /health | none | status |
| GET /metrics | X-Review-Key | counts by state, mean review duration |
Signature: hex HMAC-SHA256 over timestamp string + `.` + exact body bytes; timestamps must be within five minutes of server time. Event IDs are retained for deduplication. A routed state is an internal record, not an executed payment or downstream delivery.

## ADR-001 — deterministic rather than agentic
Use integer cents, schema validation, a signed event boundary and database transactions. A unique event ID prevents duplicate processing, and reused IDs with different content raise a conflict. An authenticated (shared local key) review route enforces transitions. This single-process prototype avoids distributed queues until throughput or availability requirements justify them. Future integration: transactional outbox, retry worker, dead-letter handling and reconciliation with an ERP; don't claim exactly-once delivery across distributed systems.

## Business value and limitations
Measure duplicate handling, exception rate, time to review and throughput against actual baselines. Test suite covers signature replay/tampering, duplicate and conflicting events, invalid payloads, approval/rejection, and HTTP route boundaries. CI executes tests on pushes; Docker exposes the demo on port 8080 (publish to localhost only). Production needs TLS, real identity/RBAC, authenticated reviewer identity, secret rotation, audit retention, queues, load testing, monitoring and deployment security. No real invoices are processed. This is an AI-assisted portfolio starter; review and extend it before presenting it as your work.
