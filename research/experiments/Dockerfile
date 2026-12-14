# Build from the repository root:
# docker build --platform linux/amd64 --build-context core=./core -t banking-experiments ./research/experiments
# docker run --rm --network none --read-only --tmpfs /tmp:exec --user "$(id -u):$(id -g)" \
#   -v "$PWD:/repo:ro" -v "$OUTPUT_DIR:/out" banking-experiments --help
# Mount a clean checkout including .git. Choose OUTPUT_DIR outside it.
FROM golang:1.25-bookworm@sha256:3b4a11519ad929d1e1d261a12cff056f0c85b735253d7d861346b9c6f8b36437 AS toolchain

FROM python:3.12-bookworm@sha256:d1f53c761efb83cc3c238a8ee02e85384c7482f2b282fcbc817e5a38e3d55cd7
COPY --from=toolchain /usr/local/go /usr/local/go
ENV PATH="/usr/local/go/bin:${PATH}" GOTOOLCHAIN=local GOMODCACHE=/opt/modules
WORKDIR /opt/deps
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt \
    && python -m pip check && python -m grpc_tools.protoc --version
COPY --from=core /go.mod /go.sum ./
RUN git config --system --add safe.directory /repo \
    && go mod download && go mod verify

ENV HOME=/tmp GOCACHE=/tmp/go-build GOPROXY=off PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
WORKDIR /repo
ENTRYPOINT ["python", "research/experiments/run.py"]
