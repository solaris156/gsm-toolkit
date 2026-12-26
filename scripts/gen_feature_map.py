"""Generuje docs/MAPA_FUNKCJI.md: punkt katalogu -> akcja -> moduł -> status."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gsm_toolkit.actions.base import SKIPPED  # noqa: E402
from gsm_toolkit.actions import SECTIONS, SKIPPED_ITEMS, all_actions, catalog_section_name  # noqa: E402

names = {s[2] for s in SECTIONS}
cat, cur = {}, None
for line in (ROOT / "docs" / "katalog_funkcji.txt").read_text(encoding="utf-8").splitlines():
    s = line.strip()
    if s in names:
        cur = s
        cat[cur] = []
    elif s.startswith("* ") and cur:
        cat[cur].append(s[2:].strip())
cov = {}
for a in all_actions():
    for c in a.covers:
        cov.setdefault((catalog_section_name(a.section), c), []).append(a)
out = ["# Mapa funkcji: katalog → akcja → moduł → status", "",
       "Wygenerowano skryptem `scripts/gen_feature_map.py`. Nic nie było testowane na fizycznym telefonie.", ""]
stats = Counter()
for sec in cat:
    out += [f"## {sec}", "", "| Punkt katalogu | Akcja (GUI) | Moduł | Status |", "|---|---|---|---|"]
    for item in cat[sec]:
        acts = cov.get((sec, item), [])
        if not acts:
            stats[SKIPPED] += 1
            out.append(f"| {item} | — | — | {SKIPPED}: {SKIPPED_ITEMS.get((sec, item), '')} |")
            continue
        a = acts[0]
        stats[a.status] += 1
        out.append(f"| {item} | {'; '.join(x.title for x in acts)} | `{a.module}` | {a.status} |")
    out.append("")
summary = ["## Podsumowanie statusów punktów katalogu", ""] + [f"- **{k}**: {v}" for k, v in stats.most_common()] + [""]
(ROOT / "docs" / "MAPA_FUNKCJI.md").write_text("\n".join(out[:4] + summary + out[4:]), encoding="utf-8")
print("\n".join(summary))
