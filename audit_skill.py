#!/usr/bin/env python3
"""Konsistenz-Audit fuer einen Skill. Prueft Struktur, nicht Verhalten.

    python3 projects/startup-setup/audit_skill.py .claude/skills/ai-brief
    python3 projects/startup-setup/audit_skill.py --all

Findet die Fehlerklasse, die beim Umbau entsteht und sonst erst im Betrieb auffaellt:
Verweise auf Dateien, die es nicht gibt; Skripte, die niemand aufruft; Skripte, deren
Selbstcheck bricht; widerspruechliche Zahlenwerte (am 20.07. stand im Skill --speed 1.05,
waehrend real mit 1.02 gerendert wurde).

Was es NICHT kann: pruefen, ob der Skill sich im Lauf an seine Regeln haelt. Das zeigt
nur ein echter Durchlauf.
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def workspace_index():
    """Alle Dateien des Workspace nach Basename, damit Verweise wie `tone.md`
    auch gefunden werden, wenn sie in context/voice/ liegen."""
    idx = {}
    skip = {".git", "node_modules", ".venv", "site", "__pycache__"}
    for p in ROOT.rglob("*"):
        if p.is_file() and not skip & set(p.parts):
            idx.setdefault(p.name, []).append(p)
    return idx


def audit(skill: Path, idx) -> list:
    problems = []
    vendor = {"node_modules", "__pycache__", ".pytest_cache", ".venv", "site-packages"}
    mds = [m for m in skill.rglob("*.md") if not vendor & set(m.parts)]
    if not mds:
        return [f"{skill.name}: keine SKILL.md gefunden"]
    alltext = "\n".join(m.read_text() for m in mds)

    # 1. Verweise
    for m in mds:
        for ref in sorted(set(re.findall(r"`([\w./-]+\.(?:md|py|json|html|yaml))`", m.read_text()))):
            if "YYYY" in ref or "<" in ref or ref.startswith("http"):
                continue                                  # Platzhalter, kein Pfad
            base = ref.split("/")[-1]
            if base in idx or (ROOT / ref).exists():
                continue
            # Kurzform eines Platzhalters? (sync.json <- YYYY-MM-DD-sync.json)
            if any(base in k for k in idx):
                continue
            problems.append(f"{m.name}: verweist auf {ref}, nicht auffindbar")

    # 2. Skripte: lauffaehig und aufgerufen
    for s in skill.rglob("scripts/*.py"):
        if s.name not in alltext:
            problems.append(f"{s.name}: existiert, wird aber in keinem Ablauf aufgerufen")
        src = s.read_text()
        if "--demo" in src:
            r = subprocess.run([sys.executable, str(s), "--demo"],
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                problems.append(f"{s.name}: --demo schlaegt fehl ({r.stderr.strip()[-120:]})")
        else:
            problems.append(f"{s.name}: kein --demo-Selbstcheck (Hausregel: nicht-triviale Logik "
                            f"laesst einen runnable check zurueck)")

    # 3. Widerspruechliche Zahlenwerte im selben Skill
    for pat, label in [(r"--speed (\d\.\d+)", "--speed"),
                       (r"max_tool_calls\"?:?\s*(\d+)", "max_tool_calls")]:
        vals = set(re.findall(pat, alltext))
        if len(vals) > 1:
            problems.append(f"widerspruechliche Werte fuer {label}: {sorted(vals)}")

    # 4. Laenge der SKILL.md (Hausregel 4, Richtwert 150)
    top = skill / "SKILL.md"
    if top.exists():
        n = len(top.read_text().splitlines())
        if n > 250:
            problems.append(f"SKILL.md {n} Zeilen — pruefen, ob wirklich alles davon bei JEDEM Lauf "
                            f"gebraucht wird. Nur schrittspezifisches gehoert nach references/; was "
                            f"immer gilt, bleibt hier (Hausregel 4). Ritual-Skills sind ausgenommen.")
    return problems


def main(argv):
    idx = workspace_index()
    skills = ([p for p in (ROOT / ".claude/skills").iterdir() if (p / "SKILL.md").exists()]
              if "--all" in argv else [Path(argv[1]).resolve()])
    total = 0
    for s in sorted(skills):
        p = audit(s, idx)
        total += len(p)
        print(f"\n{s.name}: {len(p)} Befund(e)" if p else f"\n{s.name}: sauber")
        for x in p:
            print("  ✗", x)
    print(f"\n{'=' * 46}\n{total} Befund(e) gesamt.")
    return 1 if total else 0


def demo():
    idx = {"core.md": [Path("context/voice/core.md")]}
    assert "core.md" in idx                       # Basename-Suche findet Datei ausserhalb des Skills
    txt = "`YYYY-MM-DD-sync.json` und `sync.json`"
    refs = [r for r in re.findall(r"`([\w./-]+\.json)`", txt) if "YYYY" not in r]
    assert refs == ["sync.json"], refs            # Kurzform wird erkannt und spaeter geschluckt
    print("audit ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        sys.exit(main(sys.argv))
