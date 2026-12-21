"""Point every test at a throwaway copy of tests/fixtures/home.

The scripts read $AGT_GMAIL_HOME when `_gmail` is first imported, so the
variable is set here, before any test module imports it. Tests never see the
real home folder, the real config.toml or a real mailbox.
"""
import atexit
import os
import pathlib
import shutil
import sys
import tempfile

TESTS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "scripts"))

FIXTURE_HOME = TESTS / "fixtures" / "home"
_tmp = tempfile.mkdtemp(prefix="gmail-home-")
atexit.register(shutil.rmtree, _tmp, ignore_errors=True)
HOME = pathlib.Path(_tmp) / "home"
shutil.copytree(FIXTURE_HOME, HOME)
os.environ["AGT_GMAIL_HOME"] = str(HOME)
