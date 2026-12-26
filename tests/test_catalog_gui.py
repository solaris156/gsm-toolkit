from pathlib import Path

from gsm_toolkit.actions import SECTIONS, SKIPPED_ITEMS, all_actions, catalog_section_name

ROOT = Path(__file__).resolve().parent.parent


def parse_catalog():
    names = {s[2] for s in SECTIONS}
    cat, cur = {}, None
    for line in (ROOT / "docs" / "katalog_funkcji.txt").read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s in names:
            cur = s
            cat[cur] = []
        elif s.startswith("* ") and cur:
            cat[cur].append(s[2:].strip())
    return cat


def test_every_catalog_item_covered():
    cat = parse_catalog()
    assert len(cat) == 13
    cov, ids = {}, set()
    for a in all_actions():
        assert a.id not in ids
        ids.add(a.id)
        for c in a.covers:
            cov.setdefault((catalog_section_name(a.section), c), []).append(a.id)
    missing = [(k, i) for k, v in cat.items() for i in v if (k, i) not in cov and (k, i) not in SKIPPED_ITEMS]
    extra = [k for k in cov if k[1] not in cat.get(k[0], [])]
    assert missing == [] and extra == []


def test_full_action_runs_synthetic(tmp_path, op):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import FULL, RunCtx
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    md5 = [a for a in all_actions() if a.status == FULL and "MD5" in a.title][0]
    pname = next(p.name for p in md5.params if p.kind in ("file", "files"))
    res = md5.func(RunCtx(op, {pname: str(f)}, {}))
    assert "900150983cd24fb0d6963f7d28e17f72" in str(res)
    assert get(md5.id) is md5


def test_gui_smoke():
    from gsm_toolkit.gui.app import main
    assert main(["--smoke"]) == 0


def test_gui_worker_pipeline(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from gsm_toolkit.gui.worker import ActionWorker
    from gsm_toolkit.actions.base import Action, FULL
    act = Action("t.x", "admin", "T", lambda c: {"ok": c.p("v")}, status=FULL)
    w = ActionWorker(act, {"v": 5}, {}, True, False, True)
    got = []
    w.done.connect(lambda r, op: got.append(r))
    w.start()
    w.wait(5000)
    app.processEvents()
    assert got == [{"ok": 5}]
