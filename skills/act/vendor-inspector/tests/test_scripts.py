"""Tests for vendor-inspector's scripts. Run: python3 skills/act/vendor-inspector/tests/test_scripts.py -v"""
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

PHP = """<?php
namespace Acme;

class Thing extends Base
{
    public function doWork(int $n): string
    {
        return (string) $n;
    }
}
"""

JS = """export function makeWidget(opts) {
  return opts;
}
"""


class ScriptsTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        php = self.root / "vendor" / "acme" / "lib" / "src" / "Thing.php"
        php.parent.mkdir(parents=True)
        php.write_text(PHP)
        js = self.root / "node_modules" / "widget" / "dist" / "index.js"
        js.parent.mkdir(parents=True)
        js.write_text(JS)

    def tearDown(self):
        self.tmpdir.cleanup()

    def run_script(self, name, *args):
        return subprocess.run(["bash", str(SCRIPTS / name), *args],
                              capture_output=True, text=True, cwd=self.root)


class TestFindClass(ScriptsTestCase):
    def test_finds_a_php_class(self):
        result = self.run_script("find_class.sh", "Thing", "php", ".")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "./vendor/acme/lib/src/Thing.php")

    def test_finds_a_js_export(self):
        result = self.run_script("find_class.sh", "makeWidget", "js", ".")
        self.assertEqual(result.stdout.strip(), "./node_modules/widget/dist/index.js")

    def test_reports_a_missing_name(self):
        result = self.run_script("find_class.sh", "Nope", "php", ".")
        self.assertIn("No PHP class/interface/trait named 'Nope'", result.stdout)

    def test_finds_a_class_under_a_path_with_a_space(self):
        spaced = self.root / "vendor" / "sp ace" / "src" / "Other.php"
        spaced.parent.mkdir(parents=True)
        spaced.write_text(PHP.replace("class Thing", "class Spacey"))
        result = self.run_script("find_class.sh", "Spacey", "php", ".")
        self.assertEqual(result.stdout.strip(), "./vendor/sp ace/src/Other.php")

    def test_rejects_an_unknown_language(self):
        result = self.run_script("find_class.sh", "Thing", "rb", ".")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Unsupported language", result.stdout)


class TestShowMethod(ScriptsTestCase):
    def test_shows_a_php_method_with_context(self):
        result = self.run_script("show_method.sh", "vendor/acme/lib/src/Thing.php", "doWork")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("public function doWork(int $n): string", result.stdout)
        self.assertIn("class Thing extends Base", result.stdout)  # the 3 lines before

    def test_shows_a_js_function(self):
        result = self.run_script("show_method.sh", "node_modules/widget/dist/index.js", "makeWidget")
        self.assertIn("export function makeWidget(opts)", result.stdout)

    def test_reports_a_missing_method(self):
        result = self.run_script("show_method.sh", "vendor/acme/lib/src/Thing.php", "nope")
        self.assertIn("Method 'nope' not found", result.stdout)

    def test_missing_file_exits_1(self):
        result = self.run_script("show_method.sh", "vendor/none.php", "doWork")
        self.assertEqual(result.returncode, 1)
        self.assertIn("File not found", result.stdout)


if __name__ == "__main__":
    unittest.main()
