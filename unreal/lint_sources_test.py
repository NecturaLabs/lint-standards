"""Changed-source selection for tools/lint.sh: python3 tools/lint_sources_test.py."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

# The placeholder sits on this one line, so a long project name cannot change how the rest formats.
SCRATCH_VARIABLE = "{{ENV_PREFIX}}_SCRATCH"
SCRIPT = Path(__file__).with_name("lint_sources.py")


class LintSources(unittest.TestCase):
    @staticmethod
    def make_database(directory: str) -> tuple[Path, dict[str, str]]:
        root = Path(directory)
        compiler = root / "fake-compiler.py"
        compiler.write_text("""#!/usr/bin/env python3
import json,os,sys
if sys.argv[-2:] != ['-MF','-']:
    sys.exit(0)  # A nested response file's -MF wins when stdout is not explicitly selected.
source=next(a for a in sys.argv if a.endswith('.cpp'))
if os.environ.get('FAKE_CALLS'):
    with open(os.environ['FAKE_CALLS'], 'a') as calls:
        calls.write(os.path.basename(source) + '\\n')
deps=json.loads(os.environ['FAKE_DEPS'])[os.path.basename(source)]
print('object.o: ' + ' '.join(deps))
""")
        compiler.chmod(0o755)
        entries: list[dict[str, str]] = []
        for name in ("A", "B", "C"):
            source = root / "Source/Game" / f"{name}.cpp"
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("// source\n")
            entries.append(
                {
                    "file": str(source),
                    "directory": str(root),
                    "command": f"{compiler} -MD -MF old.d -c {source} -o {name}.o",
                }
            )
        database = root / "scratch/lint/db/compile_commands.json"
        database.parent.mkdir(parents=True)
        database.write_text(json.dumps(entries))
        deps = {
            "A.cpp": [str(root / "Source/Game/A.cpp"), str(root / "Source/Game/A.h")],
            "B.cpp": [
                str(root / "Source/Game/B.cpp"),
                str(root / "Source/Game/B.h"),
                str(root / "Source/Game/A.h"),
            ],
            "C.cpp": [str(root / "Source/Game/C.cpp"), str(root / "Source/Game/C.h")],
        }
        return database, dict(os.environ, FAKE_DEPS=json.dumps(deps))

    def test_build_records_repo_relative_dependencies(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            result = subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            dependencies = json.loads((database.parent / "dependencies.json").read_text())
            self.assertEqual(
                dependencies["Source/Game/B.cpp"], ["Source/Game/A.h", "Source/Game/B.h"]
            )

    def test_cpp_edit_makes_the_graph_outdated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                check=True,
                capture_output=True,
                timeout=10,
            )
            graph = database.parent / "dependencies.json"
            graph_time = graph.stat().st_mtime
            source = database.parents[3] / "Source/Game/A.cpp"
            os.utime(database, (graph_time - 2, graph_time - 2))
            os.utime(source, (graph_time - 2, graph_time - 2))
            current = subprocess.run(
                ["python3", str(SCRIPT), "outdated", str(database)], timeout=10, check=False
            )
            self.assertEqual(current.returncode, 1)
            os.utime(source, (graph_time + 1, graph_time + 1))
            stale = subprocess.run(
                ["python3", str(SCRIPT), "outdated", str(database)], timeout=10, check=False
            )
            self.assertEqual(stale.returncode, 0)

    def test_malformed_graph_fails_the_real_lint_script(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            # A minimal project around this folder's own lint.sh: the script runs the real selection
            # on a database with a fresh but unreadable graph, with no engine and no clang-tidy.
            project = Path(tmp) / "project"
            tools = project / "tools"
            tools.mkdir(parents=True)
            for name in ("lint.sh", "lint_sources.py", "lint_job.sh"):
                shutil.copy(SCRIPT.with_name(name), tools / name)
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            (project / "Demo.uproject").write_text("{}\n")
            source = project / "Source/Game/A.cpp"
            source.parent.mkdir(parents=True)
            source.write_text("// source\n")
            (project / "Source/DemoEditor.Target.cs").write_text("// target\n")
            scratch = Path(tmp) / "scratch"
            database = scratch / "lint/db/compile_commands.json"
            database.parent.mkdir(parents=True)
            database.write_text(
                json.dumps([{"file": str(source), "directory": str(project), "command": ""}])
            )
            graph = database.parent / "dependencies.json"
            graph.write_text("{not json")
            future = database.stat().st_mtime + 10
            os.utime(graph, (future, future))
            # Both checks share the selection, so both must fail rather than silently check nothing.
            for check in ("tidy", "analyze"):
                with self.subTest(check=check):
                    result = subprocess.run(
                        ["bash", str(tools / "lint.sh"), "--changed", check],
                        env={
                            **os.environ,
                            SCRATCH_VARIABLE: str(scratch),
                            "LINT_JOBS": "1",
                            "XDG_RUNTIME_DIR": tmp,
                        },
                        capture_output=True,
                        text=True,
                        timeout=30,
                        cwd=project,
                        check=False,
                    )
                    self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn(f"lint: {check} FAILED", result.stderr)

    def test_select_keeps_direct_sources_and_header_dependents(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                check=True,
                capture_output=True,
                timeout=10,
            )
            root = database.parents[3]
            selected = subprocess.run(
                [
                    "python3",
                    str(SCRIPT),
                    "select",
                    str(database),
                    str(root),
                    "Source/Game/A.h",
                    "Source/Game/C.cpp",
                    "docs/note.md",
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertEqual(
                selected.stdout.splitlines(),
                ["Source/Game/A.cpp", "Source/Game/B.cpp", "Source/Game/C.cpp"],
            )
            unrelated = subprocess.run(
                ["python3", str(SCRIPT), "select", str(database), str(root), "Source/Game/C.h"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertEqual(unrelated.stdout.splitlines(), ["Source/Game/C.cpp"])

    def test_rebuild_recomputes_only_changed_sources_and_their_dependents(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            for name in ("A", "B", "C"):
                (database.parents[3] / "Source/Game" / f"{name}.h").write_text("// header\n")
            subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                check=True,
                capture_output=True,
                timeout=10,
            )
            graph = database.parent / "dependencies.json"
            past = graph.stat().st_mtime - 10
            root = database.parents[3]
            for path in [database, *root.glob("Source/Game/*")]:
                os.utime(path, (past, past))
            header = root / "Source/Game/A.h"
            header.write_text("// header\n")
            future = graph.stat().st_mtime + 10
            os.utime(header, (future, future))
            calls = Path(tmp) / "calls.txt"
            env["FAKE_CALLS"] = str(calls)
            result = subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sorted(calls.read_text().split()), ["A.cpp", "B.cpp"])
            self.assertIn("rebuilt 2 of 3", result.stdout)
            self.assertEqual(
                json.loads(graph.read_text())["Source/Game/C.cpp"], ["Source/Game/C.h"]
            )

    def test_a_rebuilt_database_rescans_only_sources_whose_command_changed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            root = database.parents[3]
            for name in ("A", "B", "C"):
                (root / "Source/Game" / f"{name}.h").write_text("// header\n")
            subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                check=True,
                capture_output=True,
                timeout=10,
            )
            graph = database.parent / "dependencies.json"
            past = graph.stat().st_mtime - 10
            for path in root.glob("Source/Game/*"):
                os.utime(path, (past, past))
            # The database is written again, newer than the graph: same commands but C's.
            entries = json.loads(database.read_text())
            entries[2]["command"] += " -DNEW=1"
            database.write_text(json.dumps(entries))
            future = graph.stat().st_mtime + 10
            os.utime(database, (future, future))
            calls = Path(tmp) / "calls.txt"
            env["FAKE_CALLS"] = str(calls)
            result = subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(calls.read_text().split(), ["C.cpp"])
            self.assertIn("rebuilt 1 of 3", result.stdout)

    def test_keys_change_with_the_source_its_headers_its_response_files_and_the_shared_files(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="lint-sources-") as tmp:
            database, env = self.make_database(tmp)
            root = database.parents[3]
            for name in ("A", "B", "C"):
                (root / "Source/Game" / f"{name}.h").write_text("// header\n")
            response = root / "flags.rsp"
            response.write_text("-DONE=1\n")
            entries = json.loads(database.read_text())
            entries[2]["command"] += f' @"{response}"'
            database.write_text(json.dumps(entries))
            subprocess.run(
                ["python3", str(SCRIPT), "build", str(database), "2"],
                env=env,
                check=True,
                capture_output=True,
                timeout=10,
            )
            shared = root / "config.txt"
            shared.write_text("config\n")

            def keys() -> dict[str, str]:
                result = subprocess.run(
                    [
                        "python3",
                        str(SCRIPT),
                        "keys",
                        str(database),
                        str(database.parent / "dependencies.json"),
                        str(root),
                        str(shared),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=10,
                )
                return {
                    source: key
                    for key, source in (line.split() for line in result.stdout.splitlines())
                }

            first = keys()
            self.assertEqual(
                sorted(first), ["Source/Game/A.cpp", "Source/Game/B.cpp", "Source/Game/C.cpp"]
            )
            self.assertEqual(keys(), first)
            (root / "Source/Game/A.h").write_text("// header, edited\n")
            header = keys()
            self.assertEqual(
                [source for source in first if header[source] != first[source]],
                ["Source/Game/A.cpp", "Source/Game/B.cpp"],
            )
            response.write_text("-DONE=2\n")
            flags = keys()
            self.assertEqual(
                [source for source in header if flags[source] != header[source]],
                ["Source/Game/C.cpp"],
            )
            (root / "Source/Game/C.cpp").write_text("// source, edited\n")
            self.assertNotEqual(keys()["Source/Game/C.cpp"], flags["Source/Game/C.cpp"])
            shared.write_text("config, edited\n")
            final = keys()
            self.assertTrue(all(final[source] != value for source, value in flags.items()))


if __name__ == "__main__":
    unittest.main()
