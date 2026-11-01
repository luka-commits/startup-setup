#!/usr/bin/env python3
"""Exportiert ein Supabase-Projekt als JSON je Tabelle, über die Management-API.

    python3 reference/scripts/supabase_export.py <ref> <zielordner>

Braucht SUPABASE_ACCESS_TOKEN in der Umgebung (steht in ~/.config/credentials.env).
Gedacht als Sicherung vor dem Löschen oder vor dem Umzug in eine kostenlose Org,
wo es keine automatischen Backups gibt. Schreibt zusätzlich `_schema_spalten.json`
mit dem Spaltenaufbau, damit die Tabellen nachgebaut werden können.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.supabase.com/v1/projects/{ref}/database/query"


def frage(ref: str, token: str, sql: str):
    req = urllib.request.Request(
        API.format(ref=ref),
        data=json.dumps({"query": sql}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            # ohne eigenen User-Agent antwortet Cloudflare mit "error code: 1010"
            "User-Agent": "curl/8.7.1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Abbruch bei {ref}: {e.read().decode()[:300]}")


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    ref, ziel = sys.argv[1], sys.argv[2]
    token = os.environ.get("SUPABASE_ACCESS_TOKEN")
    if not token:
        sys.exit("SUPABASE_ACCESS_TOKEN fehlt — erst `source ~/.config/credentials.env`")

    os.makedirs(ziel, exist_ok=True)
    tabellen = [
        z["tablename"]
        for z in frage(ref, token, "select tablename from pg_tables where schemaname='public' order by 1")
    ]
    if not tabellen:
        sys.exit(f"{ref}: keine Tabellen in public gefunden — nichts exportiert")

    gesamt = 0
    for t in tabellen:
        zeilen = frage(ref, token, f"select coalesce(json_agg(t),'[]'::json) from public.{t} t")[0]["coalesce"]
        with open(os.path.join(ziel, f"{t}.json"), "w") as f:
            json.dump(zeilen, f, ensure_ascii=False, indent=1, default=str)
        gesamt += len(zeilen)
        print(f"  {t}: {len(zeilen)}")

    schema = frage(
        ref,
        token,
        "select table_name, ordinal_position, column_name, data_type, is_nullable, column_default "
        "from information_schema.columns where table_schema = 'public' "
        "order by table_name, ordinal_position",
    )
    with open(os.path.join(ziel, "_schema_spalten.json"), "w") as f:
        json.dump(schema, f, ensure_ascii=False, indent=1, default=str)

    print(f"{ref}: {len(tabellen)} Tabellen, {gesamt} Zeilen, {len(schema)} Spalten -> {ziel}")


if __name__ == "__main__":
    main()
