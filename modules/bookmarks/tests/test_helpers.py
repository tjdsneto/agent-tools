import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import _bookmarks as b

FIX = pathlib.Path(__file__).parent / "fixtures/Bookmarks"

def test_iter_urls_finds_all():
    data = b.load(FIX)
    urls = list(b.iter_urls(data))
    assert len(urls) == 3
    assert {u["url"] for u in urls} == {
        "https://example.com/",
        "https://this-domain-does-not-exist-zzz.invalid/",
    }

def test_iter_urls_yields_path():
    data = b.load(FIX)
    dead = [u for u in b.iter_urls(data) if u["name"] == "Dead"][0]
    assert dead["_folder"] == "Bookmarks bar/Dev"
