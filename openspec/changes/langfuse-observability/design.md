## Context

A gRPC Step can yield an external tool request. The execution lasts until the model answers, stops, is cancelled or the pending work expires.

## Decisions

- Keep the execution span on the turn. Attach a child to each generation or tool. Attribute each cost once at generation level. Scope session correlation to the harness-generated conversation ID.
- Provide non-recording span contexts to bank callbacks. Emit static failure categories. Replace inherited resource metadata before OTLP serialization. Use synthetic data and non-sensitive tool and model names.
- Use the Go SDK batch processor and OTLP protobuf exporter with a dedicated HTTP client to isolate credentials and headers. Drop excess spans instead of waiting for storage. Use explicit startup validation and best-effort runtime delivery.
- Keep Langfuse behind a loopback UI with its own local credentials. The integration test uses a scripted provider and checks ingestion by session.

## Risks

A process crash, prolonged outage or a pending execution with no subsequent traffic can leave partial traces. Lazy expiry includes idle time. Prices cover generation only. The gRPC usage response remains authoritative. Disable export by removing the three Langfuse settings and restarting the harness.
