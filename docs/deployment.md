# Deployment

## First install
1. Copy `.env.example` to `.env`; set `JWT_SECRET`, `POSTGRES_PASSWORD` and, optionally,
   `DATA_ENCRYPTION_KEY` (keep a copy of the key away from the backups).
2. Local use: `docker compose up -d --build`, then open http://127.0.0.1:8080.
3. Public server: point a domain at it, open ports 80 and 443, set `SITE_ADDRESS=your.domain`.
   Sign-up is closed in production, so **create your admin account first** with step 2 (over an
   SSH tunnel), then start:
   `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`

## Upgrade
1. `python scripts/db.py backup before-upgrade.dump` and note `git rev-parse HEAD`.
2. `git pull`, then run the same `up -d --build` command. The API applies migrations on start.
3. `python scripts/smoke.py http://127.0.0.1:8080/api/v1` (needs sign-up open; on production,
   sign in and run the sample file instead).

## Roll back
Old code does not understand a newer database, so restore both together. This loses anything
added since the backup.
1. `docker compose stop api worker web`
2. `git checkout <noted commit>`
3. `python scripts/db.py restore before-upgrade.dump --yes`
4. Run the `up -d --build` command again.

## Backups
`python scripts/db.py backup backup.dump`. Store copies off the server, and rehearse a restore.
A dump holds user data; do not commit it.
