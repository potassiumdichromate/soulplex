#!/usr/bin/env bash
# Backup restore drill: back up a PostgreSQL database, delete an account, restore the older backup into a new
# database, and check the deleted account is deleted again. Uses a scratch server only, never a live one.
#
#   PGBIN=/usr/lib/postgresql/17/bin PGURL=postgresql://user@localhost:5432 PYTHON=python bash scripts/backup_drill.sh
#
# PGURL is the server without a database name; the drill makes and drops drill_live and drill_restored on it.
set -euo pipefail
: "${PGURL:?set PGURL, e.g. postgresql://soulplex@localhost:5432}"
PGBIN="${PGBIN:-}"; PYTHON="${PYTHON:-python}"
bin() { if [ -n "$PGBIN" ]; then echo "$PGBIN/$1"; else echo "$1"; fi; }
cd "$(dirname "$0")/../backend"
work=$(mktemp -d)
live="${PGURL}/drill_live"; restored="${PGURL}/drill_restored"
app() { DATABASE_URL="postgresql+psycopg://${1#postgresql://}" "$PYTHON" "${@:2}"; }
count() { "$(bin psql)" -tA "$1" -c "$2"; }
step() { echo; echo "== $(date -u +%H:%M:%S) $*"; }

for db in drill_live drill_restored; do "$(bin psql)" -q "${PGURL}/postgres" -c "DROP DATABASE IF EXISTS $db" -c "CREATE DATABASE $db"; done
"$(bin psql)" -tA "${PGURL}/postgres" -c "select version()"

step "1. A live database with members"
app "$live" -c "from app.db import init_db; init_db(); from app.seed import seed; seed()"
member=$(count "$live" "select id from users where email='maya@demo.soulplex.local'")
echo "users=$(count "$live" "select count(*) from users") memories=$(count "$live" "select count(*) from memories") member=${member:0:8}..."

step "2. Backup (pg_dump, custom format)"
"$(bin pg_dump)" -Fc -f "$work/backup.dump" "$live"
ls -l "$work/backup.dump" | awk '{print $5" bytes"}'

step "3. The member deletes their account after the backup (the same erasure the API runs)"
app "$live" -c "
from sqlalchemy import select
from app.db import SessionLocal, User
from app import erasure
with SessionLocal() as db:
    u = db.scalar(select(User).where(User.email == 'maya@demo.soulplex.local'))
    erasure.erase(db, u); db.commit()"
echo "live: member rows=$(count "$live" "select count(*) from users where id='$member'") memories=$(count "$live" "select count(*) from memories where user_id='$member'")"

step "4. Before restoring: save the deletion list from the live database"
app "$live" -m app.cli deletions-export > "$work/deletions.txt"
echo "fingerprints=$(wc -l < "$work/deletions.txt") (hashes only: $(head -c 16 "$work/deletions.txt")...)"

step "5. Restore the older backup into a new database (pg_restore)"
"$(bin pg_restore)" --no-owner -d "$restored" "$work/backup.dump"
echo "restored: member rows=$(count "$restored" "select count(*) from users where id='$member'") memories=$(count "$restored" "select count(*) from memories where user_id='$member'")  <- came back with the backup"

step "6. Delete the deleted accounts again on the restored database"
app "$restored" -m app.cli deletions-apply "$work/deletions.txt"

step "7. Check"
r_user=$(count "$restored" "select count(*) from users where id='$member'")
r_mem=$(count "$restored" "select count(*) from memories where user_id='$member'")
r_scenes=$(count "$restored" "select count(*) from scenes where a='$member' or b='$member'")
echo "restored: member rows=$r_user memories=$r_mem dates=$r_scenes"
echo "users live=$(count "$live" "select count(*) from users") restored=$(count "$restored" "select count(*) from users")"
echo "memories live=$(count "$live" "select count(*) from memories") restored=$(count "$restored" "select count(*) from memories")"
echo "fingerprint carried: $(count "$restored" "select count(*) from settings where key like 'deleted_account:%'")"
for db in drill_live drill_restored; do "$(bin psql)" -q "${PGURL}/postgres" -c "DROP DATABASE $db"; done
rm -rf "$work"
if [ "$r_user$r_mem$r_scenes" = "000" ]; then echo; echo "DRILL PASSED"; else echo; echo "DRILL FAILED"; exit 1; fi
