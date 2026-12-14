#!/bin/sh
set -eu

image=$(docker build --quiet .)
server=$(docker run --detach --publish 127.0.0.1::50051 "$image")
trap 'docker rm -f "$server" >/dev/null' EXIT
trap 'exit 1' HUP INT TERM

published=$(docker port "$server" 50051/tcp)
echo "$published"

# Share the server's loopback so Docker Desktop needs no host networking.
probe() {
    docker run --rm --network "container:$server" --entrypoint /probe "$image" "$1"
}

attempt=1
until probe 127.0.0.1:50051; do
    if [ "$attempt" -ge 5 ]; then
        docker logs "$server" >&2
        exit 1
    fi
    attempt=$((attempt + 1))
    sleep 1
done

# Linux CI also exercises the actual host port mapping.
if [ "${VERIFY_HOST_PORT:-0}" = 1 ]; then
    docker run --rm --network host --entrypoint /probe "$image" "$published"
fi

# Docker errors (125–127) must not count as an expected probe failure.
status=0
probe 127.0.0.1:1 || status=$?
if [ "$status" -ne 1 ]; then
    echo "Expected exit 1 for an unreachable endpoint, got $status" >&2
    exit 1
fi
