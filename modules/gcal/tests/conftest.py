"""Point every test at a throwaway copy of tests/fixtures/home.

The scripts read $AGT_GCAL_HOME when `_gcal` is first imported, so the variable
is set here, before any test module imports it. Tests never see the real home
folder, the real config.toml, a real token cache or a real calendar.
"""
import atexit
import os
import pathlib
import shutil
import sys
import tempfile

TESTS = pathlib.Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

FIXTURE_HOME = TESTS / "fixtures" / "home"
_tmp = tempfile.mkdtemp(prefix="gcal-home-")
atexit.register(shutil.rmtree, _tmp, ignore_errors=True)
HOME = pathlib.Path(_tmp) / "home"
shutil.copytree(FIXTURE_HOME, HOME)
os.environ["AGT_GCAL_HOME"] = str(HOME)
