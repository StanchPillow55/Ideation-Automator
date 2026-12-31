"""Read the text layer of a PDF page by page, and say in plain words what was not read.

pypdf can need minutes or gigabytes for a small file made to do so, so it runs in a
process of its own, which can be stopped without losing the worker or the pages already read.
"""
import json
import logging
import re
import subprocess
import sys
from collections import Counter
from typing import List, Tuple

from pypdf import PdfReader
from pypdf.errors import DependencyError

MAX_PAGES = 500
MAX_CHARS = 1_000_000
MAX_SECONDS = 120
MAX_MEMORY = 1024 ** 3  # bytes; only enforced where Python has the `resource` module (not on Windows)
PAGE_BREAK = "\n\f"
FEW_CHARS = 200  # a page with a picture and less text than this may be a scan with a stamp or page number
EDGE_LINES = 3  # how many lines at the top and at the bottom of a page can be a running head or foot
PAGE_NUMBER = re.compile(
    r"[-–—|(\[\s]*(page|p\.?)?\s*\d{1,4}(\s*(of|/)\s*\d{1,4})?(\s*\|\s*p ?a ?g ?e)?[-–—|)\]\s]*", re.I
)

REFUSED = {
    "damaged": "The file is damaged or is not a PDF.",
    "missing": "The file could not be opened.",
    "password": "It is protected with a password. Upload a copy without one.",
    "aes": "It is encrypted with AES, which this application cannot open even if no password is asked for. "
           "Upload a copy that is not encrypted.",
    "no pages": "It has no pages.",
}
STOPPED = {
    "pages": "the limit is {pages} pages",
    "chars": "the limit is {chars:,} characters",
    "time": "reading was stopped after {seconds} seconds",
    "memory": "reading needed too much memory",
    "crash": "the PDF reader stopped unexpectedly",
}


def read_pdf(path: str) -> Tuple[str, str]:
    """Return the text, with PAGE_BREAK between pages, and a note on what is missing ("" if nothing is)."""
    command = [sys.executable, __file__, path, str(MAX_PAGES), str(MAX_CHARS), str(MAX_MEMORY)]
    try:
        run = subprocess.run(command, capture_output=True, timeout=MAX_SECONDS)
        output, stop = run.stdout, "crash" if run.returncode else None
    except subprocess.TimeoutExpired as exc:
        output, stop = exc.stdout or b"", "time"
    facts = [json.loads(line) for line in output.splitlines(keepends=True) if line.endswith(b"\n")]
    pages = [f for f in facts if "kind" in f]
    total = next((f["total"] for f in facts if "total" in f), 0)
    stop = next((f["stop"] for f in facts if "stop" in f), stop)
    note = _note(pages, total, stop)
    if not any(p["text"] for p in pages):
        return "", f"No text was read from this PDF, so it gives no claims. {note}"
    return PAGE_BREAK.join(_join_pages([p["text"] for p in pages])), note


def _numbers(numbers: List[int]) -> str:
    """[1, 3, 4, 5] becomes "1, 3-5"."""
    runs = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _note(pages, total, stop) -> str:
    if stop in REFUSED:
        return REFUSED[stop]
    limits = {"pages": MAX_PAGES, "chars": MAX_CHARS, "seconds": MAX_SECONDS}
    reason = STOPPED[stop].format(**limits) if stop else ""
    if not total:
        return f"{reason[0].upper()}{reason[1:]}."
    kinds = {
        "picture": "without text, only pictures (usually a scan). Text recognition (OCR) is not built in, "
                   "so read this part by hand.",
        "few words": "only a few words and a picture, as in a scan with a stamp. Text inside the picture was not read, "
                     "because text recognition (OCR) is not built in, so check this part by hand.",
        "no words": "read, but there are almost no spaces between the letters, so the text is probably unusable. "
                    "Check this part by hand.",
        "empty": "without text.",
        "partly": "read, but some text may be missing, because that part of the file is damaged.",
        "damaged": "not read, because that part of the file is damaged or too large.",
        "unread": f"not read: {reason}.",
    }
    found = {k: [n for n, p in enumerate(pages, 1) if p["kind"] == k] for k in kinds}
    found["unread"] = list(range(len(pages) + 1, total + 1))
    return " ".join(
        f"Page{'s' if len(n) > 1 else ''} {_numbers(n)} of {total}: {kinds[k]}" for k, n in found.items() if n
    )


def _clean(text: str) -> str:
    """Drop characters that a database or a reader cannot use. Line ends stay."""
    lines = [re.sub(r"[\x00-\x08\x0e-\x1f\x7f\ufffe\uffff]", "", line).strip() for line in text.splitlines()]
    return "\n".join(lines).strip().encode("utf-8", "replace").decode()


def _is_page_number(line: str) -> bool:
    return len(line) <= 30 and bool(PAGE_NUMBER.fullmatch(line))


def _join_pages(pages: List[str]) -> List[str]:
    """Join the wrapped lines of each page, but never join a running head or foot to the text next to it.

    A head or foot is a page number, or a line that another page has in the same place.
    """
    def key(line):
        return re.sub(r"^\d+\b|\b\d+$", "", line).strip()

    split = [page.split("\n") for page in pages]
    tops = Counter(k for lines in split for k in {key(line) for line in lines[:EDGE_LINES]})
    ends = Counter(k for lines in split for k in {key(line) for line in lines[-EDGE_LINES:]})

    def edge(lines, seen):
        count = 0
        for line in lines[:EDGE_LINES]:
            if line and not _is_page_number(line) and seen[key(line)] < 2:
                break
            count += 1
        return count

    out = []
    for lines in split:
        top = edge(lines, tops)
        end = len(lines) - edge(lines[top:][::-1], ends)
        parts = [_join_lines(part) for part in (lines[:top], lines[top:end], lines[end:])]
        out.append("\n".join(part for part in parts if part))
    return out


def _join_lines(lines: List[str]) -> str:
    """Undo line wrapping, so that a sentence stays in one piece. Only spaces and line ends change.

    A line is taken as wrapped if it is not much shorter than the longest line around it.
    """
    wrapped = 0.6 * max(map(len, lines), default=0)
    out, previous = [], ""
    for line in lines:
        alone = re.match(r"[•▪◦*-]\s", line) or _is_page_number(line)
        if previous and line and len(previous) >= wrapped and not alone:
            hyphen = re.search(r"\w-$", previous) and line[0].islower()
            out[-1] += line if hyphen else f" {line}"
        elif line:
            out.append(line)
        previous = line
    return "\n".join(out)


def _has_picture(page) -> bool:
    try:
        return len(page.images) > 0
    except MemoryError:
        raise
    except Exception:
        return False


def _no_words(text: str) -> bool:
    """A font without a letter table gives long runs of wrong letters. Scripts written without spaces are fine."""
    words = re.findall(r"[^\s._-]+", text)
    letters = sum(map(len, words))
    return letters >= 100 and letters > 25 * len(words) and sum(c < "\u0250" for c in text) * 2 > len(text)


class _Losses(logging.Handler):
    """pypdf only logs a warning when it skips unreadable page data; these two loggers do that."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.found = False

    def emit(self, record):
        self.found = self.found or record.name in ("pypdf.filters", "pypdf._page")


def _page(reader, index: int, losses: _Losses) -> dict:
    losses.found = False
    try:
        page = reader.pages[index]
        text = _clean(page.extract_text())
        if text and losses.found:
            kind = "partly"
        elif _no_words(text):
            kind = "no words"
        elif text:
            kind = "few words" if len(text) < FEW_CHARS and _has_picture(page) else "text"
        elif len(page.images):
            kind = "picture"
        else:
            kind = "damaged" if losses.found else "empty"
        return {"kind": kind, "text": text}
    except MemoryError:
        raise
    except Exception as exc:
        if reader.is_encrypted and isinstance(exc, DependencyError):
            raise
        return {"kind": "damaged", "text": ""}


def _facts(path: str, max_pages: int, max_chars: int):
    losses = _Losses()
    logging.getLogger("pypdf").addHandler(losses)
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            yield {"stop": "password"}
            return
        total, chars = len(reader.pages), 0
        yield {"total": total} if total else {"stop": "no pages"}
        for i in range(total):
            if i == max_pages:
                yield {"stop": "pages"}
                return
            page = _page(reader, i, losses)
            chars += len(page["text"])
            if chars > max_chars:
                yield {"stop": "chars"}
                return
            yield page
        return
    except MemoryError:
        stop = "memory"
    except OSError:
        stop = "missing"
    except DependencyError:
        stop = "aes"
    except Exception:
        stop = "damaged"
    yield {"stop": stop}  # out here, because the error above holds on to the memory that was used up


if __name__ == "__main__":
    memory = int(sys.argv[4])
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    except (ImportError, OSError, ValueError):
        pass
    for fact in _facts(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])):
        print(json.dumps(fact), flush=True)
