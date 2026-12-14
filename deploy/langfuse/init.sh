(
  set -eC
  umask 077
  {
    for name in POSTGRES_PASSWORD CLICKHOUSE_PASSWORD REDIS_PASSWORD MINIO_PASSWORD AUTH_SECRET SALT ENCRYPTION_KEY ADMIN_PASSWORD
    do
      value=$(openssl rand -hex 32)
      printf 'LF_%s=%s\n' "$name" "$value"
    done
    public=$(openssl rand -hex 16)
    secret=$(openssl rand -hex 32)
    printf 'LF_PROJECT_PUBLIC_KEY=pk-lf-%s\nLF_PROJECT_SECRET_KEY=sk-lf-%s\n' "$public" "$secret"
  } > .env
)
