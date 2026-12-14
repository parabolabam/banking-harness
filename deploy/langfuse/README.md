# Local Langfuse v3

Run these commands in `deploy/langfuse` with Docker Compose v2, OpenSSL and curl. Use synthetic development data only. The web UI binds to loopback. Backing services use a private Compose network. Anyone with Docker access can inspect container environment variables.

## First startup

Generate a git-ignored, owner-only file once. Keep it with the volumes. Regenerating it can lock you out or prevent decryption. The commands refuse to overwrite a file.

```sh
sh init.sh
```

## Start and check

```sh
docker compose config --quiet && docker compose up -d
docker compose ps
export LANGFUSE_BASE_URL=http://127.0.0.1:3000
curl -fsS --retry 30 --retry-delay 3 --retry-connrefused --max-time 5 "$LANGFUSE_BASE_URL/api/public/health"
```

Open [Langfuse](http://127.0.0.1:3000) and sign in as `developer@example.test` using `LF_ADMIN_PASSWORD` from the local file. Confirm the **Banking Harness** project exists. Initialization creates missing resources on startup. If migrations or ingestion fail, inspect `docker compose logs --tail=100 langfuse-web worker` locally. Keep logs and expanded Compose configuration private.

## Verify a trace

Export only the project keys to the harness process. Disable shell tracing before running this snippet.

```sh
export LANGFUSE_PUBLIC_KEY="$(sed -n 's/^LF_PROJECT_PUBLIC_KEY=//p' .env)"
export LANGFUSE_SECRET_KEY="$(sed -n 's/^LF_PROJECT_SECRET_KEY=//p' .env)"
```

For a host process, keep the loopback base URL above. For a container, add these options to its existing `docker run` command before the image name.

```sh
--network banking-harness-langfuse_default \
-e LANGFUSE_BASE_URL=http://langfuse-web:3000 \
-e LANGFUSE_PUBLIC_KEY -e LANGFUSE_SECRET_KEY
```

Run the ingestion check from this directory with Go 1.25+. It uses a local scripted Responses server, makes a real gRPC call and polls Langfuse for both observations in the new session.

```sh
(cd ../../core && VERIFY_LANGFUSE=1 go test -count=1 -run '^TestLangfuseCompose$' ./cmd/harness)
```
 In the project's Traces view, check for a new trace and its model call, allowing time for asynchronous ingestion. A health response alone does not verify ingestion. Stop with `docker compose down` to preserve named volumes.

## References

- [Upstream Compose deployment](https://langfuse.com/self-hosting/deployment/docker-compose)
- [Headless initialization](https://langfuse.com/self-hosting/administration/headless-initialization)
- [Health endpoints](https://langfuse.com/self-hosting/configuration/health-readiness-endpoints)
