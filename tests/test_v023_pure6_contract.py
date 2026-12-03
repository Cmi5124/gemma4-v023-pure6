import ast
import hashlib
import io
from pathlib import Path
import re
import stat
import tempfile
import tokenize
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SUBMISSION = ROOT / "submission"
EXPECTED_MEMBERS = {
    "agent.yaml": (259, "AA09284A154F2E471C3885F537A98ABA186FAF0EA9B4D43841245448D72219EE"),
    "configs/sampling.yaml": (121, "BCB06B0CDDFC915DDB91F2CF65868D608493ACDCBF96D653D3BFC4707EC0A0B2"),
    "eval_config.yaml": (96, "1B0CD90C2A5DFD32F4B9FA75F9C301B6FEF7434F1BC82B4F7D2A0E800566006D"),
    "prompts/system.md": (10089, "E21CE60DEABBE1593D742DE08E72EB54FDD6AE620B4317E0D0313C22D64E7C0F"),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest().upper()


def inspect_directory(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Invalid root directory")
    members = {}
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            raise ValueError("Symlink member rejected")
        if p.is_file():
            members[p.relative_to(folder).as_posix()] = p.read_bytes()
    if set(members) != set(EXPECTED_MEMBERS):
        raise ValueError("Unexpected or missing submission member")
    for name, (expected_bytes, expected_sha) in EXPECTED_MEMBERS.items():
        raw = members[name]
        if len(raw) != expected_bytes or sha(raw) != expected_sha:
            raise ValueError(f"Hash or byte mismatch on {name}")
    return members


def build_zip(members):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(members):
            raw = members[name]
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def inspect_zip(raw, expected):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        items = z.infolist()
        if [i.filename for i in items] != sorted(EXPECTED_MEMBERS):
            raise ValueError("Unexpected ZIP member list or order")
        for item in items:
            if item.is_dir() or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("Nonregular ZIP entry")
            if (item.external_attr >> 16) != (stat.S_IFREG | 0o644):
                raise ValueError("Unexpected ZIP file mode")
            if z.read(item.filename) != expected[item.filename]:
                raise ValueError("ZIP member payload mismatch")
        if z.testzip() is not None:
            raise ValueError("ZIP CRC failure")


def find_unguarded_adk_state_vars(text):
    bad = []
    for match in re.finditer(r"\{+([^{}]*)\}+", text):
        token = match.group(1).strip()
        if token.endswith("?"):
            continue
        if token.isidentifier():
            bad.append(match.group(0))
    return bad


class V023Pure6ContractTests(unittest.TestCase):
    def test_normal_members_and_hashes(self):
        members = inspect_directory(SUBMISSION)
        self.assertEqual(len(members), 4)

    def test_normal_pure6_architecture_and_budget(self):
        agent_text = (SUBMISSION / "agent.yaml").read_text(encoding="utf-8")
        cfg_text = (SUBMISSION / "configs/sampling.yaml").read_text(encoding="utf-8")
        eval_text = (SUBMISSION / "eval_config.yaml").read_text(encoding="utf-8")
        self.assertIn("name: gemma4_v023_pure6_agent", agent_text)
        self.assertIn("model: gemma-4-31b-it-qat-w4a16-ct", agent_text)
        for forbidden in ("search_similar_code", "get_code_neighbors", "get_code_subgraph", "agent_tool"):
            self.assertNotIn(forbidden, agent_text)
        self.assertIn("temperature: 0.15", cfg_text)
        self.assertIn("thinking_budget: 4096", cfg_text)
        self.assertIn("include_thoughts: true", cfg_text)
        self.assertIn("max_tool_calls: 30", eval_text)
        self.assertIn("max_time_minutes: 15", eval_text)
        self.assertIn("max_turns: 100", eval_text)

    def test_normal_deterministic_archive_integrity(self):
        members = inspect_directory(SUBMISSION)
        a = build_zip(members)
        b = build_zip(members)
        self.assertEqual(a, b)
        inspect_zip(a, members)

    def test_boundary_lf_no_adk_template_leak_and_witnesses(self):
        for name in EXPECTED_MEMBERS:
            raw = (SUBMISSION / name).read_bytes()
            self.assertNotIn(b"\r\n", raw, msg=f"CRLF found in {name}")
            self.assertTrue(raw.endswith(b"\n"), msg=f"Missing trailing LF in {name}")
        sys_text = (SUBMISSION / "prompts/system.md").read_text(encoding="utf-8")
        self.assertEqual(find_unguarded_adk_state_vars(sys_text), [])
        for required in (
            "## Workspace Layout",
            "prunes `tests/`, `docs_src/`, `docs/`, `examples/`",
            "PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1 python3 -s -m pytest",
            "-p no:anyio -q",
            "python3 -B -c",
            "ast.parse",
            "INLINE_VERIFY_OK",
            "Brief Patch Completeness Check",
            "Early Working-Tree Patch",
            "Fast `FileEditError` Recovery",
            "30 counted tool calls",
            "15 minutes",
            "submit_patch",
            "/workspace/pytest.ini",
            "/workspace/conftest.py",
        ):
            self.assertIn(required, sys_text)

    def test_invalid_tampered_member_and_template_guard(self):
        self.assertEqual(find_unguarded_adk_state_vars("Use {bad_var} here"), ["{bad_var}"])
        self.assertEqual(find_unguarded_adk_state_vars("Use {optional_var?} here"), [])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in EXPECTED_MEMBERS:
                p = folder / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes((SUBMISSION / name).read_bytes())
            (folder / "configs/sampling.yaml").write_bytes(b"temperature: 0.9\n")
            with self.assertRaises(ValueError):
                inspect_directory(folder)

    def test_environment_missing_or_io_failure(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            inspect_directory(Path(tmp))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                inspect_directory(SUBMISSION)

    def test_security_traversal_and_symlink_rejected(self):
        members = inspect_directory(SUBMISSION)
        for bad in ("../escape.yaml", "/abs.yaml", "adapters/bad.bin"):
            mutated = dict(members, **{bad: b"x"})
            with self.assertRaises(ValueError):
                inspect_zip(build_zip(mutated), mutated)
        raw = build_zip(members)
        stream = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as orig, zipfile.ZipFile(stream, "w") as z:
            for item in orig.infolist():
                if item.filename == "agent.yaml":
                    item.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(item, orig.read(item.filename))
        with self.assertRaises(ValueError):
            inspect_zip(stream.getvalue(), members)

    def test_security_no_comments_and_stdlib_only(self):
        raw = Path(__file__).read_bytes()
        tree = ast.parse(raw)
        imports = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        imports.update(
            alias.name.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        )
        self.assertLessEqual(
            imports,
            {"ast", "hashlib", "io", "pathlib", "re", "stat", "tempfile", "tokenize", "unittest", "zipfile"},
        )
        self.assertEqual([t for t in tokenize.tokenize(io.BytesIO(raw).readline) if t.type == tokenize.COMMENT], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
