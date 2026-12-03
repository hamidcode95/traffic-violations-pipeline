#!/usr/bin/env bash
# run_pipeline.sh - one entry point for every environment.
#
#   ./run_pipeline.sh <develop|stage|production> <command> [args]
#
# Switching environment = changing the first word. Nothing else.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

ENVIRONMENTS=(develop stage production)

usage() {
  cat <<'EOF'
Usage: ./run_pipeline.sh <environment> <command> [args]

environment : develop | stage | production

commands:
  init      create env/<environment>.env from its template (random DB password)
  up        build the image, start the database and run the pipeline once
  run       run the pipeline once (image already built)
  test      run the automated tests inside a container (unit + integration)
  queries   run sql/analysis_queries.sql against the database
  psql      open an interactive psql shell in the database container
  ps        show container status
  logs      follow the logs
  config    print the final compose configuration (secrets included - do not share!)
  down      stop the containers (database data is kept)
  destroy   stop the containers AND delete the database volume
  local     run the pipeline on this machine without Docker (needs: pip install -r requirements.txt)
  perms     apply safe file permissions to data/, logs/ and env files

examples:
  ./run_pipeline.sh develop init
  ./run_pipeline.sh develop up
  ./run_pipeline.sh stage up
  ./run_pipeline.sh develop test
  ASSUME_YES=1 ./run_pipeline.sh production up      # skip the production confirmation
EOF
}

die() { echo "ERROR: $1" >&2; exit "${2:-2}"; }

if [[ $# -lt 2 ]]; then usage; exit 2; fi
ENV_NAME="$1"; COMMAND="$2"; shift 2

valid=0
for e in "${ENVIRONMENTS[@]}"; do [[ "$e" == "$ENV_NAME" ]] && valid=1; done
[[ $valid -eq 1 ]] || die "unknown environment '$ENV_NAME' (use: ${ENVIRONMENTS[*]})"

ENV_FILE="env/${ENV_NAME}.env"
TEMPLATE="env/${ENV_NAME}.env.example"
PROJECT="tvp-${ENV_NAME}"

# containers run as your user, so files written to the bind-mounted folders are yours
export HOST_UID="$(id -u)" HOST_GID="$(id -g)"

compose() {
  command -v docker >/dev/null 2>&1 || die "docker is not installed or not in PATH" 3
  docker compose --env-file "$ENV_FILE" -p "$PROJECT" "$@"
}

require_env_file() {
  [[ -f "$ENV_FILE" ]] || die "$ENV_FILE does not exist. Create it with: ./run_pipeline.sh $ENV_NAME init"
  if grep -q '^DB_PASSWORD=CHANGE_ME' "$ENV_FILE"; then
    die "DB_PASSWORD in $ENV_FILE is still CHANGE_ME. Set a real password (or delete the file and run init)."
  fi
}

confirm_production() {
  [[ "$ENV_NAME" == "production" && "${ASSUME_YES:-0}" != "1" ]] || return 0
  read -r -p "You are about to touch PRODUCTION. Type 'production' to continue: " answer
  [[ "$answer" == "production" ]] || die "cancelled" 1
}

random_password() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 16
  else python3 -c 'import secrets; print(secrets.token_hex(16))'; fi
}

apply_permissions() {
  mkdir -p data/raw data/processed logs
  chmod 750 data/processed logs          # owner + group only
  chmod 750 data/raw
  find data/raw -type f -name '*.csv' -exec chmod 640 {} +   # input is readable, not world-readable
  [[ -f "$ENV_FILE" ]] && chmod 600 "$ENV_FILE"              # secrets: owner only
  echo "permissions applied (data/processed, logs: 750 | env file: 600 | input csv: 640)"
}

case "$COMMAND" in
  init)
    [[ -f "$ENV_FILE" ]] && die "$ENV_FILE already exists - not overwriting it"
    [[ -f "$TEMPLATE" ]] || die "template $TEMPLATE not found"
    password="$(random_password)"
    umask 077
    sed "s/^DB_PASSWORD=CHANGE_ME/DB_PASSWORD=${password}/" "$TEMPLATE" > "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    echo "created $ENV_FILE with a random DB password (file mode 600, ignored by Git)."
    echo "next: ./run_pipeline.sh $ENV_NAME up"
    ;;
  perms)
    apply_permissions
    ;;
  up)
    require_env_file; confirm_production; apply_permissions
    compose build pipeline
    compose run --rm pipeline "$@"     # starts the db, waits until it is healthy, runs once
    echo
    echo "done. outputs: data/processed/ | logs: logs/ | database keeps running (stop: ./run_pipeline.sh $ENV_NAME down)"
    ;;
  run)
    require_env_file; confirm_production
    compose run --rm pipeline "$@"
    ;;
  test)
    require_env_file; apply_permissions
    compose build tests
    compose --profile test run --rm tests "$@"
    ;;
  queries)
    require_env_file
    compose up -d db
    compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/analysis_queries.sql
    ;;
  psql)
    require_env_file
    compose up -d db
    compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    ;;
  ps)     require_env_file; compose ps ;;
  logs)   require_env_file; compose logs -f --tail=100 "$@" ;;
  config) require_env_file; compose config ;;
  down)   require_env_file; compose down ;;
  destroy)
    require_env_file
    echo "This deletes ALL database data of the '$ENV_NAME' environment."
    read -r -p "Type the environment name ('$ENV_NAME') to confirm: " answer
    [[ "$answer" == "$ENV_NAME" ]] || die "cancelled" 1
    compose down -v
    ;;
  local)
    require_env_file
    set -a; source "$ENV_FILE"; set +a
    # outside Docker the database is reached through the published host port
    export DB_HOST=127.0.0.1 DB_PORT="${DB_HOST_PORT:-5432}"
    unset OUTPUT_DIR LOG_DIR INPUT_CSV
    python3 -m src.pipeline "$@"
    ;;
  *)
    usage; die "unknown command '$COMMAND'"
    ;;
esac
