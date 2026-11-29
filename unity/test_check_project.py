"""Tests for check_project.py: each rule fails a bad fixture and passes a good one."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from functools import cached_property
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_project

# The placeholder sits on this one line, so a long project name cannot change how the rest formats.
SCRATCH_VARIABLE = "{{ENV_PREFIX}}_SCRATCH"
NS = check_project.NS
SCRATCH = Path(
    os.environ.get(SCRATCH_VARIABLE, Path(__file__).resolve().parent.parent / ".scratch")
)

GOOD_ASMDEF = {"name": f"{NS}.Client", "references": [f"{NS}.Core"], "autoReferenced": False}
GOOD_SOURCE = (
    "// Owns a thing.\nnamespace A\n{\n    public const int Size = 42;\n    int x = 0 + 1;\n}\n"
)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class CheckProjectTests(unittest.TestCase):
    @cached_property
    def root(self) -> Path:
        """A fresh good project, made on first use (`setUp` would need `typing.override`, 3.12)."""
        SCRATCH.mkdir(parents=True, exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        write(root, ".gitignore", "# Tool: why\n/Library/\n")
        write(root, f"Assets/Scripts/Client/{NS}.Client.asmdef", json.dumps(GOOD_ASMDEF))
        write(root, "Assets/Scripts/Client/csc.rsp", "-warnaserror+\n-nullable:enable\n")
        write(root, "Assets/Scripts/Client/Good.cs", GOOD_SOURCE)
        (root / "docs").mkdir()
        return root

    def write(self, rel: str, text: str) -> None:
        write(self.root, rel, text)

    def errors(self) -> list[str]:
        return check_project.run(self.root)[0]

    def test_good_fixture_passes(self) -> None:
        self.assertEqual(self.errors(), [])

    def test_missing_header(self) -> None:
        self.write("Assets/Tests/X/Bad.cs", "namespace A {}\n")
        self.assertIn("missing header", "".join(self.errors()))

    def test_magic_number_outside_const(self) -> None:
        self.write("Assets/Scripts/Client/Bad.cs", "// Owns.\nclass B { int Speed() => 35; }\n")
        self.assertIn("magic number 35", "".join(self.errors()))

    def test_numbers_in_comments_strings_and_enums_are_allowed(self) -> None:
        self.write(
            "Assets/Scripts/Client/Ok.cs",
            '// Owns 12.\nenum E\n{\n    A = 7,\n}\nclass C { string s = "99"; /* 5 */ }\n',
        )
        self.assertEqual(self.errors(), [])

    def test_client_may_not_reference_server(self) -> None:
        bad = dict(GOOD_ASMDEF, references=[f"{NS}.Server"])
        self.write(f"Assets/Scripts/Client/{NS}.Client.asmdef", json.dumps(bad))
        self.assertIn(f"may not reference {NS}.Server", "".join(self.errors()))

    def test_session_may_not_reference_server_or_engine(self) -> None:
        bad = {"name": f"{NS}.Session", "references": [f"{NS}.Server"], "autoReferenced": False}
        self.write(f"Assets/Scripts/Session/{NS}.Session.asmdef", json.dumps(bad))
        self.write("Assets/Scripts/Session/csc.rsp", "-warnaserror+ -nullable:enable")
        joined = "".join(self.errors())
        self.assertIn(f"may not reference {NS}.Server", joined)
        self.assertIn("noEngineReferences", joined)

    def test_ui_may_not_reference_server_or_client_internals_but_may_read_settings(self) -> None:
        references = [f"{NS}.Core", f"{NS}.Settings", "Unity.InputSystem", "UnityEngine.UI"]
        ui = {"name": f"{NS}.UI", "references": references, "autoReferenced": False}
        self.write(f"Assets/Scripts/UI/{NS}.UI.asmdef", json.dumps(ui))
        self.write("Assets/Scripts/UI/csc.rsp", "-warnaserror+ -nullable:enable")
        self.assertEqual(self.errors(), [])
        bad = dict(ui, references=[*references, f"{NS}.Server"])
        self.write(f"Assets/Scripts/UI/{NS}.UI.asmdef", json.dumps(bad))
        self.assertIn(f"{NS}.UI may not reference {NS}.Server", "".join(self.errors()))

    def test_settings_is_engine_free_and_sees_only_core(self) -> None:
        bad = {
            "name": f"{NS}.Settings",
            "references": [f"{NS}.Protocol"],
            "autoReferenced": False,
        }
        self.write(f"Assets/Scripts/Settings/{NS}.Settings.asmdef", json.dumps(bad))
        self.write("Assets/Scripts/Settings/csc.rsp", "-warnaserror+ -nullable:enable")
        joined = "".join(self.errors())
        self.assertIn(f"may not reference {NS}.Protocol", joined)
        self.assertIn("noEngineReferences", joined)

    def test_engine_free_assembly_needs_no_engine_references(self) -> None:
        self.write(
            f"Assets/Scripts/Core/{NS}.Core.asmdef",
            json.dumps({"name": f"{NS}.Core", "autoReferenced": False}),
        )
        self.write("Assets/Scripts/Core/csc.rsp", "-warnaserror+ -nullable:enable")
        self.assertIn("noEngineReferences", "".join(self.errors()))

    def test_auto_referenced_and_missing_rsp(self) -> None:
        self.write(f"Assets/Scripts/App/{NS}.App.asmdef", json.dumps({"name": f"{NS}.App"}))
        joined = "".join(self.errors())
        self.assertIn("autoReferenced must be false", joined)
        self.assertIn("lacks -warnaserror+", joined)

    def test_uncommented_ignore_rule(self) -> None:
        self.write(".gitignore", "# Tool: why\n/Library/\n\n/Temp/\n")
        self.assertIn("'/Temp/' has no comment", "".join(self.errors()))

    def test_binary_outside_lfs(self) -> None:
        (self.root / "image.png").write_bytes(b"\x89PNG\x00\x01\x02")
        subprocess.run(["git", "-C", str(self.root), "add", "image.png"], check=True)
        self.assertIn("outside Git LFS", "".join(self.errors()))

    def test_long_file_warns(self) -> None:
        self.write(
            "Assets/Scripts/Client/Long.cs", "// Owns.\n" + "\n" * check_project.MAX_FILE_LINES
        )
        self.assertIn("Long.cs", "".join(check_project.run(self.root)[1]))


if __name__ == "__main__":
    unittest.main()
