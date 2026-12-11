"""Demo catalog: build the files, then load them through the admin API.

    python build.py prepare OUT   PDFs, plus a list of videos for FFmpeg to render
    python build.py load OUT      create, upload and publish; delete the old sample entries

Standard library only, so that it runs in any Python 3.12 container.
"""

import hashlib
import json
import os
import sys
import textwrap
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text(encoding="utf-8"))
LABEL = "Demo content generated for this project."
SAMPLE_PREFIX = "Sample entry for development:"  # from the seed command of FEAT-008
LANGUAGES = {"en": "English", "fr": "Français"}


def slug(item: dict[str, Any]) -> str:
    return hashlib.sha256(item["title"].encode()).hexdigest()[:10]


# PDF: one font, text pages, written by hand. WinAnsi covers French accents.


def _pdf_text(value: str) -> bytes:
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make_pdf(title: str, pages: list[str]) -> bytes:
    streams = []
    for number, text in enumerate(pages, start=1):
        lines = [(18, title)] if number == 1 else []
        lines += [(11, line) for line in textwrap.wrap(text, 82)]
        ops = [b"BT", b"/F1 11 Tf", b"60 770 Td"]
        for size, line in lines:
            ops += [b"/F1 %d Tf" % size, b"(" + _pdf_text(line) + b") Tj", b"0 -%d Td" % (size + 8)]
        footer = f"{LABEL} Page {number} of {len(pages)}."
        ops += [b"ET", b"BT /F1 9 Tf 60 40 Td (" + _pdf_text(footer) + b") Tj ET"]
        streams.append(b"\n".join(ops))

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # pages, filled below
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Title (" + _pdf_text(title) + b") /Producer (Learning platform demo) >>",
    ]
    kids = []
    for stream in streams:
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % len(objects)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count %d >>" % len(kids)

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def prepare(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    videos = []
    for index, item in enumerate(CATALOG):
        name = slug(item)
        if item["type"] == "pdf":
            (out / f"{name}.pdf").write_bytes(make_pdf(item["title"], item["pages"]))
            continue
        # Text in files, not on the command line: no escaping problems with quotes or colons.
        (out / f"{name}.title.txt").write_text(item["title"], encoding="utf-8")
        level = item["level"].capitalize()
        (out / f"{name}.sub.txt").write_text(
            f"{level} · {LANGUAGES[item['language']]} · Demo content", encoding="utf-8"
        )
        hue = (index * 47) % 360
        # Bold DejaVu is about 0.62 em per character: the title fits in 580 of the 640 pixels.
        size = min(30, int(580 / (0.62 * len(item["title"]))))
        videos.append(f"{name}\t{item['duration']}\t{hue}\t{220 + index * 20}\t{size}")
    # Elapsed time, drawn by FFmpeg on every frame.
    (out / "clock.txt").write_text("%{eif:t/60:d}:%{eif:mod(t,60):d:2}", encoding="utf-8")
    (out / "videos.tsv").write_text("\n".join(videos) + "\n", encoding="utf-8")
    print(f"{len(CATALOG) - len(videos)} PDFs written, {len(videos)} videos to render")


# Loading through the API, as an admin would.


class Api:
    def __init__(self, base: str) -> None:
        if not base.startswith(("http://", "https://")):
            sys.exit("API_URL must start with http:// or https://")
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def call(
        self, method: str, path: str, body: object = None, raw: bytes | None = None
    ) -> dict[str, Any]:
        headers = {"X-CSRF-Token": self.csrf, "Cookie": self.cookie}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            headers["Content-Type"] = "application/octet-stream"
        url = self.base + path  # scheme checked in __init__
        request = urllib.request.Request(url, data, headers, method=method)  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 (checked)
                cookie = response.headers.get("set-cookie")
                if cookie:
                    self.cookie = cookie.split(";", 1)[0]
                text = response.read()
        except urllib.error.HTTPError as error:
            sys.exit(f"{method} {path}: {error.code} {error.read().decode()[:300]}")
        return json.loads(text) if text else {}

    def log_in(self, email: str, password: str) -> None:
        account = self.call("POST", "/auth/login", {"email": email, "password": password})
        self.csrf = account["csrf_token"]
        if account["role"] != "admin":
            sys.exit("This account is not an admin")

    def all_contents(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            body = self.call("GET", f"/admin/contents?page={page}&page_size=50")
            items += body["items"]
            if len(items) >= body["total"] or not body["items"]:
                return items
            page += 1


def load(out: Path) -> None:
    password = os.environ.get("SEED_ADMIN_PASSWORD", "")
    if not password:
        sys.exit("Set SEED_ADMIN_PASSWORD, and run python -m app.seed first")
    api = Api(os.environ.get("API_URL", "http://api:8000") + "/api/v1")
    api.log_in("admin@example.com", password)

    existing = api.all_contents()
    removed = 0
    for content in existing:
        if not content["has_file"] and content["description"].startswith(SAMPLE_PREFIX):
            api.call("DELETE", f"/admin/contents/{content['id']}")
            removed += 1
    by_title = {c["title"]: c for c in existing if c["has_file"] and c["status"] == "published"}

    added = 0
    for item in CATALOG:
        if item["title"] in by_title:
            continue
        name = slug(item)
        extension = "pdf" if item["type"] == "pdf" else "mp4"
        transcript = item.get("transcript") or "\n\n".join(item["pages"])
        content = api.call(
            "POST",
            "/admin/contents",
            {
                "type": item["type"],
                "title": item["title"],
                "description": f"{transcript.split('. ')[0].rstrip('.')}. {LABEL}",
                "transcript": transcript,
                "level": item["level"],
                "language": item["language"],
                "category_id": item["category"],
                "tag_ids": item["tags"],
                "duration_s": item.get("duration"),
            },
        )
        path = f"/admin/contents/{content['id']}"
        api.call("PUT", f"{path}/file", raw=(out / f"{name}.{extension}").read_bytes())
        api.call("POST", f"{path}/publish")
        added += 1
    print(f"{added} demo items added, {len(CATALOG) - added} already present")
    print(f"{removed} sample entries without files removed")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("prepare", "load"):
        sys.exit(__doc__)
    {"prepare": prepare, "load": load}[sys.argv[1]](Path(sys.argv[2]))
