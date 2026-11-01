#!/usr/bin/env python3
"""Haelt ~/.claude/skills als echten Ordner mit einem Symlink je Skill.

Die Dateien liegen in `reference/skills/`, damit sie in git und damit gesichert
sind. Der globale Ordner zeigt nur darauf.

Warum nicht ein einziger Symlink auf das ganze Verzeichnis: genau das lief am
26.09.2026 eine Stunde lang und wurde um 21:58 still zerstoert -- ein Werkzeug
legte einen Skill in `~/.claude/skills` ab, ersetzte dabei den Ordner-Symlink
durch ein echtes Verzeichnis, und Claude sah von da an einen Skill statt 34.
Ein echter Ordner mit Eintraegen darin ueberlebt solche Schreibzugriffe: was
fremd hineinkommt, bleibt liegen und wird hier gemeldet.

    python3 reference/scripts/skill_links.py          # bauen und reparieren
    python3 reference/scripts/skill_links.py --check   # nur pruefen, Exit 1 bei Abweichung
"""
import os
import sys
from pathlib import Path

W = Path(__file__).resolve().parents[2]
QUELLE = W / 'reference' / 'skills'
ZIEL = Path.home() / '.claude' / 'skills'


def soll():
    return {d.name: d.resolve() for d in sorted(QUELLE.iterdir())
            if d.is_dir() and not d.name.startswith('.')}


def pruefe():
    """(fehlend, falsch, fremd) -- fremd ist alles, was nicht aus der Quelle kommt."""
    erwartet = soll()
    fehlend, falsch, fremd = [], [], []
    if ZIEL.is_symlink() or not ZIEL.is_dir():
        return list(erwartet), [], []
    vorhanden = {p.name: p for p in ZIEL.iterdir() if not p.name.startswith('.')}
    for name, pfad in erwartet.items():
        p = vorhanden.get(name)
        if p is None:
            fehlend.append(name)
        elif not p.is_symlink() or Path(os.readlink(p)).resolve() != pfad:
            falsch.append(name)
    fremd = [n for n in vorhanden if n not in erwartet]
    return fehlend, falsch, fremd


def bauen():
    erwartet = soll()
    if ZIEL.is_symlink():
        ZIEL.unlink()
    ZIEL.mkdir(parents=True, exist_ok=True)
    gebaut = 0
    for name, pfad in erwartet.items():
        link = ZIEL / name
        if link.is_symlink() or link.exists():
            if link.is_symlink() and Path(os.readlink(link)).resolve() == pfad:
                continue
            if link.is_symlink():
                link.unlink()
            else:
                print(f'Hinweis: {name} liegt dort als echter Ordner, nicht angefasst')
                continue
        link.symlink_to(pfad)
        gebaut += 1
    return gebaut, erwartet


if __name__ == '__main__':
    if '--check' in sys.argv:
        fehlend, falsch, fremd = pruefe()
        for n in fehlend:
            print(f'fehlt:  {n}')
        for n in falsch:
            print(f'falsch: {n} zeigt woanders hin')
        for n in fremd:
            print(f'fremd:  {n} kommt nicht aus reference/skills')
        if fehlend or falsch:
            print(f'{len(fehlend) + len(falsch)} Abweichung(en). Reparieren: '
                  'python3 reference/scripts/skill_links.py')
            sys.exit(1)
        print(f'{len(soll())} Skills verlinkt, alles am Platz.')
        sys.exit(0)
    n, erwartet = bauen()
    print(f'{len(erwartet)} Skills verlinkt ({n} neu oder repariert)')
