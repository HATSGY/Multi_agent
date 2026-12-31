"""Back up or restore the database.

  python scripts/db.py backup backup.dump
  python scripts/db.py restore backup.dump --yes     (stop api and worker first)

Runs inside the Compose db service; set PG_PREFIX="" to use local PostgreSQL tools."""
import os
import shlex
import subprocess
import sys

PREFIX = shlex.split(os.getenv("PG_PREFIX", "docker compose exec -T db"))
USER, NAME = ["-U", os.getenv("PGUSER", "postgres")], os.getenv("PGDATABASE", "bi")


def run(*command, **streams):
    subprocess.run([*PREFIX, *command], check=True, **streams)


def backup(path):
    with open(path + ".part", "wb") as out:
        run("pg_dump", *USER, "-Fc", NAME, stdout=out)
    os.replace(path + ".part", path)  # a failed dump never replaces a good one


def restore(path):
    with open(path, "rb") as dump:  # prove the file is readable before dropping anything
        run("pg_restore", "--list", stdin=dump, stdout=subprocess.DEVNULL)
    run("dropdb", *USER, "--if-exists", "--force", NAME)
    run("createdb", *USER, NAME)
    with open(path, "rb") as dump:
        run("pg_restore", *USER, "--exit-on-error", "--no-owner", "-d", NAME, stdin=dump)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "backup":
        backup(args[1])
    elif len(args) == 3 and args[0] == "restore" and args[2] == "--yes":
        restore(args[1])
    else:
        sys.exit(__doc__)
