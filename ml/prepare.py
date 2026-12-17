import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
from pathlib import Path

from pygments.lexers import get_lexer_by_name
from pygments.token import Comment, String

from collect import SOURCES


def comment_lines(lexer, lang, lines):
    # Lex the entire snippet so block comments can span lines.
    commented = False

    for kind, value in lexer.get_tokens("\n".join(lines) + "\n"):
        comment = kind in Comment and kind not in Comment.Preproc and kind not in Comment.PreprocFile
        if lang == "Rust" and kind in String.Doc:
            comment = True

        for i, part in enumerate(value.split("\n")):
            if i:
                yield commented
                commented = False

            if part and comment:
                commented = True


def snippet(code, lexer, lang, width=100):
    lines = []
    for line in code.splitlines(keepends=True):
        if not line.strip():
            lines.append("")
        elif len(line) + 9 > width:
            lines.append(line[:width - 12] + "...")
        else:
            lines.append(line.rstrip("\r\n"))

    prefixes = {
        "Assembly": (";", "//", "# ", "/*"), "R": ("#",), "SQL": ("--", "# ", "/*"),
        "MATLAB": ("%",), "PowerShell": ("#", "<#"), "Dockerfile": ("#",),
        "Shell": ("#",), "PHP": ("//", "# ", "/*", "<!--"), "Lua": ("--",),
        "HTML": ("<!--",), "CSS": ("/*",), "Ruby": ("#",), "Python": ("#",)
    }.get(lang, ("//", "/*"))

    result = []
    count = 0

    for line, commented in zip(lines, comment_lines(lexer, lang, lines)):
        if commented or line.lstrip("\ufeff \t").startswith(prefixes):
            continue

        if line:
            result.append(line)
            count += 1
            if count == 10:
                break
        elif result and result[-1]:
            result.append("")

    return "\n".join(result).strip("\n")


def clean(lang):
    lexer = get_lexer_by_name("nasm" if lang == "Assembly" else lang.lower(), stripnl=False)
    rows = []

    with Path("data", lang + ".jsonl").open() as file:
        for raw in file:
            repo, _, code = json.loads(raw)
            text = snippet(code, lexer, lang)
            if text:
                rows.append((lang, repo, text))

    return rows


def unique(groups):
    labels = defaultdict(set)
    for lang, _, text in chain.from_iterable(groups):
        labels[text].add(lang)

    counts = Counter()
    for lang, repo, text in chain.from_iterable(groups):
        if len(labels.pop(text, ())) == 1 and counts[lang] < 2000:
            counts[lang] += 1
            yield lang, repo, text


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as pool:
        groups = list(pool.map(clean, SOURCES))

    with open("data/snippets.jsonl", "w") as out:
        for row in unique(groups):
            print(json.dumps(row), file=out)
