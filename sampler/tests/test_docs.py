"""Documentation tests: docstrings, README coverage and CLI help text."""
import contextlib
import importlib
import io
import os
import pkgutil
import unittest

import sampler
from sampler import cli

README = os.path.join(os.path.dirname(sampler.__file__), "README.md")


def module_names():
    return [name for _, name, ispkg in pkgutil.iter_modules(sampler.__path__)
            if not ispkg and not name.startswith("_")]


class TestModuleDocs(unittest.TestCase):
    def test_package_has_docstring(self):
        self.assertTrue((sampler.__doc__ or "").strip())

    def test_every_module_has_docstring(self):
        for name in module_names():
            module = importlib.import_module(f"sampler.{name}")
            self.assertTrue((module.__doc__ or "").strip(), f"{name}.py has no docstring")

    def test_readme_exists(self):
        self.assertTrue(os.path.isfile(README))

    def test_readme_mentions_every_module(self):
        with open(README, encoding="utf-8") as fh:
            text = fh.read()
        for name in module_names():
            self.assertIn(f"`{name}.py`", text, f"README is missing `{name}.py`")


class TestCliHelp(unittest.TestCase):
    def test_every_option_has_help(self):
        for action in cli.build_parser()._actions:
            if action.dest == "help":
                continue
            self.assertTrue(action.help, f"{action.dest} has no help text")

    def test_help_output_lists_main_flags(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                cli.parse_args(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        text = buf.getvalue()
        for flag in ("--pid", "--freq", "--duration", "--mode", "--async-aware", "--format"):
            self.assertIn(flag, text)
        self.assertIn("examples:", text)

    def test_defaults_come_from_config(self):
        args = cli.parse_args(["--pid", "5"])
        self.assertEqual((args.freq, args.mode, args.format), (1000, "wall", "json"))


if __name__ == "__main__":
    unittest.main()