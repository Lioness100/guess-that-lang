"""Stream licensed candidates. Never execute downloaded code."""
import gzip
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

SOURCES = json.loads(Path("sources.json").read_text())
ALLOW = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "zlib", "unlicense", "0bsd", "bsl-1.0"}


def collect(lang):
    source = SOURCES[lang]
    target = Path("data", lang + ".jsonl")
    if target.exists():
        return

    counts = Counter()
    accepted = seen = 0
    swift = lang == "Swift"
    partial = target.with_suffix(".part")

    with urlopen(source["url"], timeout=90) as response, partial.open("w") as out:
        if response.status != 200 or int(response.headers.get("Content-Length", 0)) > source["bytes"]:
            raise ValueError((lang, response.status))

        stream = gzip.GzipFile(fileobj=response) if swift else response
        for line in stream:
            row = json.loads(line)
            seen += 1
            repo = row["repo_name" if swift else "max_stars_repo_name"].casefold()
            licenses = [row["license"]] if swift else row["max_stars_repo_licenses"]

            if not repo or counts[repo] >= 30:
                continue
            if not licenses or not {s.lower() for s in licenses} <= ALLOW:
                continue

            counts[repo] += 1
            print(json.dumps([repo, licenses, row["content"][:32768]]), file=out)
            accepted += 1
            if accepted == 3200:
                break

    partial.rename(target)
    print(lang, seen, accepted, len(counts), flush=True)


if __name__ == "__main__":
    Path("data").mkdir(exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(collect, SOURCES))
