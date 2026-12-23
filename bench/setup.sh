#!/usr/bin/env bash
# Build the fixture for one bench task in ./work. Self-contained: no repo state.
#   bench/setup.sh literal|review
set -euo pipefail
task="$1"
rm -rf work
mkdir work
cd work
git init -q -b base
git config user.email bench@example.invalid
git config user.name bench

if [ "$task" = literal ]; then
  cat > app.py <<'EOF'
def greet(name: str) -> str:
    return "Hello, " + name


TIMEOUT = 30
RETRIES = 3
EOF
  git add app.py
  git commit -qm fixture
elif [ "$task" = review ]; then
  cat > README.md <<'EOF'
# orders service
EOF
  git add README.md
  git commit -qm base
  git checkout -qb head
  mkdir -p app
  cat > app/orders.py <<'EOF'
import sqlite3

from flask import Flask, request

app = Flask(__name__)


def db() -> sqlite3.Connection:
    return sqlite3.connect("orders.db")


@app.route("/orders")
def orders() -> list[tuple]:
    customer = request.args.get("customer", "")
    query = f"SELECT * FROM orders WHERE customer = '{customer}'"
    return db().execute(query).fetchall()


@app.route("/order/<int:order_id>")
def order(order_id: int) -> list[tuple]:
    return db().execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchall()
EOF
  git add app
  git commit -qm "add order lookup"
else
  echo "unknown task: $task" >&2
  exit 2
fi
