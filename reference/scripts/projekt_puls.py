#!/usr/bin/env python3
"""Misst je Projekt, was die Maschine wissen kann, und schreibt es nach PROJECTS.md.

Warum: `PROJECTS.md` war bis zum 26.09.2026 reine Handprosa. Niemand merkte,
wenn ein Projekt vier Wochen still lag, und handgepflegte Zahlen darin (etwa
"17 Aufgaben im Roll-up") wurden falsch, sobald sich die Quelle bewegte -- ohne
dass ein Pruefer das sah.

Was hier steht, ist gemessen: letzter Commit, letzte Aenderung am Material,
offene Tasks, ungepushte Arbeit. Was das bedeutet, bleibt Lukas Prosa darueber.

    python3 reference/scripts/projekt_puls.py [--check]
"""
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

W = Path(__file__).resolve().parents[2]
ZIEL = W / 'context' / 'PROJECTS.md'
OPEN = '<!-- PULS:projekte -->'
CLOSE = '<!-- /PULS:projekte -->'
TODAY = dt.date.today()
IGNORIEREN = {'_archive', '_external', '_template', 'startup-setup'}


def git(args, cwd):
    try:
        r = subprocess.run(['git'] + args, cwd=cwd, capture_output=True,
                           text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def letzter_commit(p: Path):
    """Datum des letzten Commits, der dieses Projekt beruehrt -- egal ob es ein
    eigenes Repo ist oder im dev-Repo liegt."""
    if (p / '.git').exists():
        raw = git(['log', '-1', '--format=%at'], p)
    else:
        raw = git(['log', '-1', '--format=%at', '--', str(p.relative_to(W))], W)
    if not raw.isdigit():
        return None
    return dt.date.fromtimestamp(int(raw))


def letzte_datei(p: Path):
    """Juengste Aenderung am Material, flach gemessen.

    Ein `rglob` ueber alle Projekte brauchte 35 Sekunden (die Ordner tragen
    zusammen ueber 50 GB Renders und Build-Klone) und war trotzdem unscharf:
    ein Cache-Schreibvorgang zaehlte wie echte Arbeit. Zwei Ebenen reichen --
    tiefer liegt Material, das ohnehin ueber einen Ordner oben mitwandert."""
    neueste = None
    for f in list(p.glob('*')) + list(p.glob('*/*')):
        if f.name.startswith('.') or f.name in ('node_modules', 'venv', 'tmp'):
            continue
        try:
            d = dt.date.fromtimestamp(f.stat().st_mtime)
        except OSError:
            continue
        if neueste is None or d > neueste:
            neueste = d
    return neueste


def offene_tasks(name: str, status_text: str):
    """Tasks unter der Gruppe, die so heisst wie das Projekt. Der Rollup-Block
    zaehlt nicht mit, der hat seine eigene Zeile."""
    ohne_rollup = re.sub(r'<!-- ROLLUP:.*?<!-- /ROLLUP:[^>]*-->', '', status_text, flags=re.S)
    treffer, aktiv = 0, False
    for ln in ohne_rollup.split('\n'):
        if ln.startswith('### '):
            aktiv = ln[4:].strip().lower().startswith(name.lower())
        elif aktiv and ln.lstrip().startswith('- [ ]'):
            treffer += 1
    return treffer


def ungepusht(p: Path):
    if not (p / '.git').exists():
        return 0
    raw = git(['rev-list', '--count', '@{upstream}..HEAD'], p)
    return int(raw) if raw.isdigit() else 0


EIGEN = 'luka-commits/LifeOS'   # das Repo dieses Workspace, kein Projekt-Remote


def remotes(p: Path):
    """Alle eigenen GitHub-Repos unter diesem Projekt, nicht nur das oberste.

    Die zwei schaerfsten Befunde vom 26.09.2026 lagen verschachtelt: das
    oeffentliche Repo in einem `code/`-Unterordner, der seit vier Wochen rote
    Job in einem Kundenordner zwei Ebenen tiefer. Wer nur
    den Projektordner fragt, sieht beide nie."""
    gefunden, gesehen = [], set()
    kandidaten = [p] + [d.parent for d in p.glob('*/.git')] \
                     + [d.parent for d in p.glob('*/*/*/*/.git')]
    for k in kandidaten:
        if '_archive' in k.parts:
            continue
        url = git(['remote', 'get-url', 'origin'], k)
        if not url:
            continue
        slug = re.sub(r'\.git$', '', re.sub(r'.*github\.com[:/]', '', url))
        if slug == EIGEN or slug in gesehen:
            continue
        gesehen.add(slug)
        gefunden.append(slug)
        if len(gefunden) == 3:
            break
    return gefunden


def gh(args, cache={}):
    key = tuple(args)
    if key in cache:
        return cache[key]
    try:
        r = subprocess.run(['gh'] + list(args), capture_output=True, text=True, timeout=25)
        cache[key] = r.stdout.strip() if r.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        cache[key] = ''
    return cache[key]


def aussenstand(slug: str):
    """Was GitHub ueber dieses Repo sagt. Genau die Sorte Fakt, die am
    26.09.2026 in fuenf Statuszeilen falsch stand: ein PR, den niemand
    geoeffnet hatte, ein Repo, das oeffentlich war, waehrend die Zeile
    "nothing is pushed" behauptete, und ein Job, der seit vier Wochen rot lief,
    ohne dass es jemandem auffiel."""
    befunde = []
    sicht = gh(['repo', 'view', slug, '--json', 'visibility', '-q', '.visibility'])
    if sicht == 'PUBLIC':
        befunde.append('**oeffentlich**')
    prs = gh(['pr', 'list', '--repo', slug, '--state', 'open', '--json', 'number', '-q', 'length'])
    if prs.isdigit() and int(prs):
        befunde.append(f'{prs} offene PR')
    rot = gh(['run', 'list', '--repo', slug, '--status', 'failure', '--limit', '1',
              '--json', 'workflowName,createdAt', '-q', '.[0].workflowName'])
    if rot:
        befunde.append(f'**{rot} rot**')
    return befunde


def zeilen(mit_aussen=False):
    status_text = (W / 'context' / 'STATUS.md').read_text(encoding='utf-8')
    out = []
    for p in sorted((W / 'projects').iterdir()):
        if not p.is_dir() or p.name in IGNORIEREN or p.name.startswith('.'):
            continue
        commit = letzter_commit(p)
        datei = letzte_datei(p)
        juengste = max([d for d in (commit, datei) if d], default=None)
        still = (TODAY - juengste).days if juengste else None
        teile = [f'- **{p.name}**']
        if still is None:
            teile.append('keine messbare Aktivitaet')
        elif still == 0:
            teile.append('heute angefasst')
        else:
            teile.append(f'still seit {still} Tag{"en" if still != 1 else ""}')
        if commit:
            teile.append(f'letzter Commit {commit:%d.%m.}')
        n = offene_tasks(p.name, status_text)
        teile.append(f'{n} offene Task{"s" if n != 1 else ""} zentral')
        u = ungepusht(p)
        if u:
            teile.append(f'**{u} ungepusht**')
        if mit_aussen:
            for slug in remotes(p):
                befunde = aussenstand(slug)
                if befunde:
                    teile.append(f'{slug.split("/")[-1]}: ' + ', '.join(befunde))
        out.append(' · '.join(teile))
    return out


def block(mit_aussen=False):
    woher = 'Platte und GitHub' if mit_aussen else 'Platte'
    kopf = [OPEN, '',
            '## Puls', '',
            f'_Gemessen am {TODAY:%d.%m.%Y} von `reference/scripts/projekt_puls.py` ({woher}). '
            'Nicht von Hand pflegen: was hier steht, ist abgelesen, nicht beurteilt._', '']
    return '\n'.join(kopf + zeilen(mit_aussen) + ['', CLOSE])


def main():
    # --aussen fragt GitHub und braucht Netz; der Waechter laeuft ohne, /morning
    # und der woechentliche Durchgang mit.
    mit_aussen = '--aussen' in sys.argv
    text = ZIEL.read_text(encoding='utf-8')
    neu = block(mit_aussen)
    if OPEN in text and CLOSE in text:
        ersetzt = re.sub(re.escape(OPEN) + r'.*?' + re.escape(CLOSE), lambda _: neu,
                         text, flags=re.S)
    else:
        ersetzt = text.rstrip() + '\n\n---\n\n' + neu + '\n'
    if "--check" in sys.argv:
        print('Puls aktuell.' if ersetzt == text else 'Puls veraltet, Lauf noetig.')
        return 0 if ersetzt == text else 1
    if ersetzt != text:
        ZIEL.write_text(ersetzt, encoding='utf-8')
    print(f'Puls fuer {len(zeilen())} Projekte geschrieben')
    return 0


if __name__ == '__main__':
    sys.exit(main())
