#!/usr/bin/env python3
"""Maschinen-Warnung bei Session-Start.

Der Befund lebt in hygiene_check.maschine(); hier steht nur, wie er zum
Nutzer kommt. Grund fuer diesen eigenen Hook: der Selbsttest laeuft in
`/morning`, und `/morning` lief in 90 Tagen sechsmal. Am 26.09.2026 ist die
Maschine erstickt, ohne dass irgendetwas es gemeldet hat.

Still, solange nichts anliegt. Nie mehr als drei Zeilen.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

try:
    import hygiene_check as h
    h.befunde.clear()
    h.maschine()
except Exception:
    sys.exit(0)          # ein kaputter Waechter darf keine Session blockieren

if not h.befunde:
    sys.exit(0)

zeilen = []
for titel, details in h.befunde[:3]:
    zeilen.append(f'{titel}: {details[0]}')
text = 'Maschine: ' + ' · '.join(zeilen)

print(json.dumps({
    'systemMessage': text,
    'suppressOutput': True,
    'hookSpecificOutput': {
        'hookEventName': 'SessionStart',
        'additionalContext': (
            text + '\n[Maschinen-Hook] Diese Zeile steht dem Nutzer schon im '
            'Terminal, nicht wiederholen. Sie in einem Halbsatz erwaehnen, wenn '
            'sie zur Aufgabe passt. Swap kommt nur beim Neustart zurueck: einen '
            'Neustart vorschlagen, nie selbst ausloesen. Vergessene Dev-Server '
            'darf ich beenden, Claude-Sessions des Nutzers nie.'
        ),
    },
}, ensure_ascii=False))
