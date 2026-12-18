import json

import pytest

from crawlme.seeds.sources import make_candidates, read_seeds


def test_manual_seeds():
    seeds, domains = read_seeds(" https://a.com, , https://b.com ")
    assert seeds == ["https://a.com", "https://b.com"]
    assert domains is None


def test_candidates():
    urls = ["https://a.com/a,b", "https://b.com"]
    candidates = make_candidates(["", *urls, "  "])
    assert [item.url.raw for item in candidates] == urls
    for item in candidates:
        assert item.url.canonical == item.url.url_key == item.url.raw
        assert item.depth == 0
        assert item.discovered_at.tzinfo is not None


@pytest.mark.parametrize("value", [None, "", "  "])
def test_empty_seeds(value):
    assert read_seeds(value) == ([], None)


def test_file_list(tmp_path):
    path = tmp_path / "seeds.json"
    urls = ["https://a.com", "https://b.com"]
    path.write_text(json.dumps(urls))
    assert read_seeds(str(path)) == (urls, None)


def test_file_scope(tmp_path):
    path = tmp_path / "seeds.json"
    urls = ["https://a.com/a,b", "https://a.com/"]
    domains = ["a.com", "b.com"]
    path.write_text(json.dumps({"seeds": [None, " ", *urls], "allowed_domains": domains}))
    assert read_seeds(str(path)) == (urls, domains)


def test_file_error(tmp_path):
    path = tmp_path / "seeds.json"
    path.write_text("not json")
    with pytest.raises(ValueError, match="Cannot read seed file"):
        read_seeds(str(path))


def test_file_empty_dict(tmp_path):
    path = tmp_path / "seeds.json"
    path.write_text("{}")
    assert read_seeds(str(path)) == ([], None)
