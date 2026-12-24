#!/usr/bin/env python3
"""OCR a scanned PDF into books/<id>/src/NNNN.txt with the Mistral OCR batch API.

    uv run scripts/import_pdf.py book.pdf --id my-book --lang bn --scanned --init-only
    uv run scripts/ocr_mistral.py book.pdf --id my-book

The key comes from MISTRAL_API_KEY or ~/.config/mistral/key. The raw response is kept in
books/<id>/scans/ocr.json (gitignored). Existing src/ pages are never overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "mistral-ocr-4-1"


def api(path: str, body: dict | bytes | None = None, content_type: str = "application/json") -> bytes:
    key = os.environ.get("MISTRAL_API_KEY") or (Path.home() / ".config/mistral/key").read_text().strip()
    request = urllib.request.Request(
        "https://api.mistral.ai/v1/" + path,
        data=json.dumps(body).encode() if isinstance(body, dict) else body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": content_type},
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        return response.read()


def upload(pdf: Path) -> str:
    """Upload the PDF and return a signed URL. Big files do not fit inline in a request."""
    edge = "pathagar-ocr-upload"
    data = (
        f'--{edge}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nocr\r\n'
        f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="book.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + pdf.read_bytes() + f"\r\n--{edge}--\r\n".encode()
    file_id = json.loads(api("files", data, f"multipart/form-data; boundary={edge}"))["id"]
    return json.loads(api(f"files/{file_id}/url?expiry=24"))["url"]


def ocr(pdf: Path, job_file: Path) -> dict:
    """OCR through the batch API (half price). job_file lets a rerun resume a paid job."""
    if job_file.exists():
        job_id = job_file.read_text().strip()
    else:
        body = {
            "document": {"type": "document_url", "document_url": upload(pdf)},
            "extract_header": True,
            "extract_footer": True,
        }
        job = {"model": MODEL, "endpoint": "/v1/ocr", "requests": [{"custom_id": "book", "body": body}]}
        job_id = json.loads(api("batch/jobs", job))["id"]
        job_file.write_text(job_id)
    while True:
        job = json.loads(api(f"batch/jobs/{job_id}?inline=true"))
        if job["status"] not in ("QUEUED", "RUNNING"):
            break
        print(f"Batch job {job_id}: {job['status']}", flush=True)
        time.sleep(30)
    lines = job.get("outputs")
    if not lines and job.get("output_file"):
        lines = [json.loads(line) for line in api(f"files/{job['output_file']}/content").splitlines()]
    result = lines[0].get("response") if lines else None
    if job["status"] != "SUCCESS" or not result or result["status_code"] != 200:
        job_file.unlink()
        sys.exit(f"Error: batch job {job_id} {job['status']}: {job.get('errors') or lines}")
    return result["body"]


def page_text(markdown: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
    text = re.sub(r"^#{1,6} ", "## ", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return (text or "[খালি পৃষ্ঠা]") + "\n"


def write_pages(response: dict, src: Path, start: int = 1) -> int:
    """Write src/NNNN.txt, where src page 1 is PDF page `start`."""
    pages = {p["index"] + 2 - start: p["markdown"] for p in response["pages"]}
    pages = {n: md for n, md in pages.items() if n >= 1}
    existing = [n for n in pages if (src / f"{n:04d}.txt").exists()]
    if existing:
        sys.exit(f"Error: {len(existing)} pages already exist in {src}; remove them to OCR again")
    src.mkdir(parents=True, exist_ok=True)
    for n, markdown in pages.items():
        (src / f"{n:04d}.txt").write_text(page_text(markdown), encoding="utf-8")
    return len(pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--id", dest="book_id", required=True)
    args = parser.parse_args()

    book = ROOT / "books" / args.book_id
    meta = json.loads((book / "meta.json").read_text(encoding="utf-8"))
    raw = book / "scans" / "ocr.json"
    if raw.exists():  # reuse the paid response
        response = json.loads(raw.read_text(encoding="utf-8"))
    else:
        raw.parent.mkdir(parents=True, exist_ok=True)
        response = ocr(args.pdf, raw.with_name("ocr_job.txt"))
        raw.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
    count = write_pages(response, book / "src", meta.get("pdf_start_page", 1))
    print(f"Wrote {count} pages -> {book / 'src'}")


if __name__ == "__main__":
    main()
