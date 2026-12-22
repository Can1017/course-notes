"""Run with python tests/test_skill_path.py, without any installed skill."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_site import resolve_skill_dir

with tempfile.TemporaryDirectory() as td:
    home = Path(td).resolve()
    skill = home / "typeset-skills/skills/doc-typeset"
    (skill / "scripts").mkdir(parents=True)
    (skill / "scripts/build_doc.py").touch()
    assert resolve_skill_dir(str(skill)) == skill
    assert resolve_skill_dir(str(home / "typeset-skills")) == skill
    installed = home / ".codex/skills/doc-typeset"
    installed.parent.mkdir(parents=True)
    installed.symlink_to(skill)
    with patch.object(Path, "home", return_value=home):
        assert resolve_skill_dir() == skill
        assert resolve_skill_dir(str(home / "missing")) == home / "missing"
print("PASS doc-typeset path discovery")
