"""Tests for `fabricctl` shell completion generation (bash, zsh, fish, nushell)."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from src.completions import (
    COMMANDS,
    EXPANDABLE_TARGETS,
    MEDIA_ACTIONS,
    MEDIA_SOURCES,
    SUPPORTED_SHELLS,
    VALID_ACTIONS,
    VALID_TARGETS,
    generate_completion,
    write_all_completions,
)
from src.main import EXPANDABLE_TAB_IDS, VALID_TAB_ACTIONS, VALID_TAB_TARGETS, main


class CompletionTests(unittest.TestCase):
    def test_completion_constants_match_cli(self):
        self.assertEqual(VALID_TARGETS, VALID_TAB_TARGETS)
        self.assertEqual(VALID_ACTIONS, VALID_TAB_ACTIONS)
        self.assertEqual(set(EXPANDABLE_TARGETS), {*EXPANDABLE_TAB_IDS, "all"})
        self.assertEqual(SUPPORTED_SHELLS, ("bash", "zsh", "fish", "nushell"))

    def test_generate_completion_all_shells(self):
        for shell in SUPPORTED_SHELLS:
            script = generate_completion(shell)
            self.assertTrue(script.strip(), f"empty script for {shell}")
            for cmd in COMMANDS:
                self.assertIn(cmd, script, f"{cmd} missing in {shell}")
            for tgt in VALID_TARGETS:
                self.assertIn(tgt, script, f"{tgt} missing in {shell}")
            for act in VALID_ACTIONS:
                self.assertIn(act, script, f"{act} missing in {shell}")
            for src in MEDIA_SOURCES:
                self.assertIn(src, script, f"{src} missing in {shell}")
            for mact in MEDIA_ACTIONS:
                self.assertIn(mact, script, f"{mact} missing in {shell}")

        with self.assertRaises(ValueError):
            generate_completion("tcsh")

    def test_cli_completions_subcommand_and_write_all(self):
        for shell in SUPPORTED_SHELLS:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["completions", shell])
            self.assertEqual(rc, 0)
            self.assertEqual(buf.getvalue(), generate_completion(shell))

        with tempfile.TemporaryDirectory() as tmp:
            written = write_all_completions(Path(tmp))
            self.assertEqual(set(written.keys()), set(SUPPORTED_SHELLS))
            self.assertEqual(written["bash"].name, "fabricctl.bash")
            self.assertEqual(written["zsh"].name, "_fabricctl")
            self.assertEqual(written["fish"].name, "fabricctl.fish")
            self.assertEqual(written["nushell"].name, "fabricctl.nu")
            for path in written.values():
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
