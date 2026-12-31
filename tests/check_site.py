"""Verify the generated files, including answer structure, before publication."""
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_site import _question_parts


class Article(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.ids = []
        self.images = []
        self.cards = 0
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "img":
            self.images.append(attrs["src"])
        if tag == "details" and "exam-q-answer" in attrs.get("class", "").split():
            assert "open" not in attrs
            self.cards += 1


def test_split():
    group = '<ol>\n<li>One<ul><li>nested</li></ul></li>\n<li>Two</li>\n</ol>'
    parts = _question_parts(group, 2)
    assert "nested" in parts[0][1] and "Two" not in parts[0][1]
    assert parts[1][1].startswith('<ol start="2"><li>Two')
    try:
        _question_parts(group, 3)
    except ValueError:
        pass
    else:
        raise AssertionError("Answer count mismatch was ignored")


def check(root):
    data = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    articles = {}
    for course in data["courses"]:
        all_ids = set()
        for doc in course["docs"]:
            pdf = root / doc["pdfUrl"]
            assert doc["pdfSha256"] == sha256(pdf.read_bytes()).hexdigest()[:12], pdf
            assert doc["pages"] > 0 and pdf.stat().st_size == doc["sizeBytes"], pdf
            if not doc.get("htmlUrl"):
                continue
            article = Article((root / doc["htmlUrl"]).read_text(encoding="utf-8"))
            ids = set(article.ids)
            assert len(ids) == len(article.ids), doc["id"]
            assert all(t["id"] in ids for t in doc["toc"]), doc["id"]
            articles[course["id"], doc["id"]] = ids
            all_ids.update(ids)
            for image in article.images:
                if not image.startswith(("https:", "http:", "data:")):
                    assert (root / unquote(image)).is_file(), image
            if doc["id"] in ("algo-full-handbook", "algo-mock-exam"):
                assert article.cards == 8, doc["id"]
            if doc["id"] in ("crypto-full-handbook", "crypto-mock-exam"):
                assert article.cards == 19 and "s-1a7db1a8" in ids, doc["id"]
        assert set(course.get("sectionAliases", {}).values()) <= all_ids, course["id"]
    items = json.loads((root / "search_index.json").read_text(encoding="utf-8"))
    for item in items:
        if item["sectionId"]:
            assert item["sectionId"] in articles[item["courseId"], item["docId"]]
    print(f"PASS {len(articles)} articles and {len(items)} search references")


if __name__ == "__main__":
    test_split()
    check(Path(sys.argv[1]))
