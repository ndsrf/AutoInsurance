#!/bin/sh
# Copia y restauración en frío de los cuatro volúmenes. Uso: backup.sh copiar|restaurar <carpeta>
# Van juntos a propósito: sin las claves de `kms-keys`, los datos cifrados no se pueden leer.
# Este script no borra nada: restaurar exige volúmenes vacíos.
set -eu

VOLUMES="postgres-data minio-data auth-keys kms-keys"
IMAGE=postgres:16-alpine
project=${COMPOSE_PROJECT_NAME:-aip}
mode=${1:?copiar o restaurar}
dir=${2:?carpeta}

case "$mode" in
  copiar)
    mkdir -p "$dir"
    dir=$(cd "$dir" && pwd)
    docker compose stop
    for v in $VOLUMES; do
      docker run --rm -v "${project}_$v:/volume:ro" -v "$dir:/backup" "$IMAGE" tar -C /volume -czf "/backup/$v.tgz" .
    done
    (cd "$dir" && sha256sum ./*.tgz > SHA256SUMS)
    docker compose up -d --wait
    echo "Copia en $dir. Contiene las claves de cifrado: guárdala como un secreto."
    ;;
  restaurar)
    dir=$(cd "$dir" && pwd)
    (cd "$dir" && sha256sum -c SHA256SUMS)
    for v in $VOLUMES; do
      if docker volume inspect "${project}_$v" >/dev/null 2>&1; then
        echo "El volumen ${project}_$v ya existe. Vacía antes los datos actuales con 'make reset'." >&2
        exit 1
      fi
    done
    docker compose create
    for v in $VOLUMES; do
      docker run --rm -v "${project}_$v:/volume" -v "$dir:/backup:ro" "$IMAGE" tar -C /volume -xzf "/backup/$v.tgz"
    done
    docker compose up -d --wait
    echo "Restaurado desde $dir."
    ;;
  *)
    echo "Uso: $0 copiar|restaurar <carpeta>" >&2
    exit 2
    ;;
esac
