#!/usr/bin/env python3
"""Fuellt die Kalender-Felder in context/.mail_cache.json, ohne Modell.

Warum es das gibt: bis zum 26.09.2026 kamen Kalender und Mail ausschliesslich
aus `/morning`. Der Skill lief in 90 Tagen einmal, also stand der Cache 40 Tage
auf dem 17.08., und `render_dashboard.py` verwirft jeden Cache, dessen `date`
nicht heute ist. Ergebnis: ein Dashboard, das jede Nacht frisch gerendert wurde
und nie einen Termin zeigte.

Dieses Skript holt nur, was ohne Urteil geht: die Termine von heute und die der
naechsten Arbeitstage. Mail bleibt `/morning` und seiner Triage vorbehalten --
die braucht ein Modell, ein Kalendereintrag nicht.

Aufruf: python3 reference/scripts/kalender_cache.py [--dry-run]
Der Kalender wird ausschliesslich gelesen (CLAUDE.md: nie beschreiben).
"""
import datetime as dt
import html
import json
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

W = Path(__file__).resolve().parents[2]
CACHE = W / 'context' / '.mail_cache.json'
TZ = ZoneInfo('Europe/Berlin')
TODAY = dt.date.today()
WD = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']


def events(t_min: dt.datetime, t_max: dt.datetime, cal='primary', limit=50):
    params = json.dumps({'calendarId': cal, 'timeMin': t_min.isoformat(),
                         'timeMax': t_max.isoformat(), 'singleEvents': True,
                         'orderBy': 'startTime', 'maxResults': limit})
    try:
        r = subprocess.run(['gws', 'calendar', 'events', 'list', '--params', params],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f'Kalender nicht erreichbar: {e}')
        return None
    payload = r.stdout[r.stdout.find('{'):]
    if r.returncode != 0 or not payload:
        print(f'gws meldet Fehler ({r.returncode}): {(r.stderr or r.stdout).strip()[:160]}')
        return None
    try:
        return json.loads(payload).get('items', [])
    except json.JSONDecodeError:
        print('gws-Antwort ist kein JSON')
        return None


def zeit(ev, key):
    """('09:00', date) oder (None, date) bei einem ganztaegigen Termin."""
    slot = ev.get(key, {})
    if 'dateTime' in slot:
        d = dt.datetime.fromisoformat(slot['dateTime']).astimezone(TZ)
        return d.strftime('%H:%M'), d.date()
    if 'date' in slot:
        return None, dt.date.fromisoformat(slot['date'])
    return None, None


def agenda_html(items):
    out = []
    for ev in items:
        start, _ = zeit(ev, 'start')
        end, _ = zeit(ev, 'end')
        titel = html.escape(ev.get('summary') or 'ohne Titel')
        if start:
            out.append(f'<li class="ev" data-time="{start}" data-end="{end or start}">'
                       f'<b>{start}</b> {titel}</li>')
        else:
            out.append(f'<li class="ev" data-time="" data-end=""><b>ganztägig</b> {titel}</li>')
    return '\n'.join(out)


def week_html(items):
    tage = {}
    for ev in items:
        start, tag = zeit(ev, 'start')
        if not tag or tag <= TODAY:
            continue
        titel = html.escape(ev.get('summary') or 'ohne Titel')
        zeile = f'<li><b>{start}</b> {titel}</li>' if start else f'<li><b>ganztägig</b> {titel}</li>'
        tage.setdefault(tag, []).append(zeile)
    out = []
    for tag in sorted(tage):
        kopf = f'{WD[tag.weekday()]} {tag:%d.%m.}'
        out.append(f'<div class="day" data-date="{tag.isoformat()}"><h3>{kopf}</h3>'
                   f'<ul class="day-ev">{"".join(tage[tag])}</ul></div>')
    return '\n'.join(out)


def main():
    start = dt.datetime.combine(TODAY, dt.time.min, TZ)
    heute = events(start, start + dt.timedelta(days=1))
    if heute is None:
        return 1
    woche = events(start + dt.timedelta(days=1), start + dt.timedelta(days=8), limit=100) or []

    alt = {}
    if CACHE.is_file():
        try:
            alt = json.loads(CACHE.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            alt = {}
    mail_heute = alt.get('date') == TODAY.isoformat() and alt.get('mail_checked')

    neu = {
        'date': TODAY.isoformat(),
        'mail_checked': bool(mail_heute),
        'agenda': agenda_html(heute),
        'week_days': week_html(woche),
        'birthdays': alt.get('birthdays', '') if mail_heute else '',
        'inbox_items': alt.get('inbox_items', '') if mail_heute else '',
        'email_status': alt.get('email_status') if mail_heute else 'Postfach heute nicht geprüft',
        'audit_footer': alt.get('audit_footer', '') if mail_heute else
                        'Postfach heute nicht geprüft — sag „Mail-Check", dann hole ich das nach.',
        'counts': alt.get('counts', {}) if mail_heute else {'tickets': 0, 'kenntnis': 0, 'inbox': 0},
    }
    if '--dry-run' in sys.argv:
        print(f'{len(heute)} Termine heute, {len(woche)} in den naechsten Tagen (nichts geschrieben)')
        return 0
    CACHE.write_text(json.dumps(neu, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Kalender im Cache: {len(heute)} heute, {len(woche)} kommend')
    return 0


if __name__ == '__main__':
    sys.exit(main())
