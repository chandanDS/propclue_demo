#!/usr/bin/env bash
# Load seed/propclue_catalogue.sql.gz into a local PostgreSQL, so the app runs with real
# catalogue data and no MongoDB. Needs PostgreSQL 17 with the pgvector extension.
#
#   deploy/scripts/load_local_seed.sh            # creates propcluev1 on localhost:5433
#   deploy/scripts/load_local_seed.sh --replace  # drops and reloads it
#
# Override with PGHOST, PGPORT, PGUSER and PROPCLUE_DB if your setup differs.
set -euo pipefail

cd "$(dirname "$0")/../.."
SEED="seed/propclue_catalogue.sql.gz"
export PGHOST="${PGHOST:-localhost}" PGPORT="${PGPORT:-5433}" PGUSER="${PGUSER:-postgres}"
DB="${PROPCLUE_DB:-propcluev1}"

[ -f "$SEED" ] || { echo "Seed file not found: $SEED" >&2; exit 1; }
command -v psql >/dev/null || { echo "psql not found. Install PostgreSQL 17 first (see README)." >&2; exit 1; }

if psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'" | grep -q 1; then
  if [ "${1:-}" = "--replace" ]; then
    echo "Dropping existing database $DB"
    dropdb "$DB"
  else
    echo "Database $DB already exists on $PGHOST:$PGPORT. Run again with --replace to reload it." >&2
    exit 1
  fi
fi

createdb "$DB"
gunzip -c "$SEED" | psql -d "$DB" -q -v ON_ERROR_STOP=1 >/dev/null
psql -d "$DB" -Atc "SELECT 'Loaded ' || (SELECT count(*) FROM listings) || ' listings, ' ||
                           (SELECT count(*) FROM localities) || ' areas and ' ||
                           (SELECT count(*) FROM area_dna_documents) || ' area profiles into $DB.'"
