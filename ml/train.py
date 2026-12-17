import hashlib
import json
from itertools import combinations
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import GroupShuffleSplit

from collect import SOURCES

LANG = list(SOURCES)


def split(y, repos):
    # Files in a repo often share imports and boilerplate. Keeping each repo
    # on one side tests how well the model generalizes to unseen projects.
    groups = GroupShuffleSplit(n_splits=128, test_size=.2, random_state=42)
    totals = np.bincount(y)

    # Holding out 20% of repos doesn't guarantee 20% of each language's snippets.
    # Of 128 splits, pick the one whose worst language is closest to that target.
    # Choosing by test accuracy instead would bias our evaluation.
    def imbalance(indices):
        fraction = np.bincount(y[indices[1]], minlength=len(LANG)) / totals
        return np.max(abs(fraction - .2))

    train, test = min(groups.split(y, groups=repos), key=imbalance)
    assert set(repos[train]).isdisjoint(repos[test])
    assert len(set(y[train])) == len(set(y[test])) == len(LANG)
    return train, test


def prefix(text, limit):
    n = 0
    lines = []
    for line in text.split("\n"):
        lines.append(line)
        n += bool(line)
        if n == limit:
            break
    return "\n".join(lines)


def main():
    data = Path("data/snippets.jsonl").read_bytes()
    labels, repos, texts = zip(*map(json.loads, data.splitlines()))
    assert len(set(texts)) == len(texts)

    # y holds the correct language for each snippet. Its integer IDs also
    # determine the order of the rows and columns in the confusion matrix.
    y = np.array([LANG.index(label) for label in labels])
    repos = np.array(repos)
    train, test = split(y, repos)
    truth = y[test]

    result = {"languages": LANG, "sha256": hashlib.sha256(data).hexdigest()}
    for key, ix in (("train", train), ("test", test)):
        result[key] = np.bincount(y[ix]).tolist()
        result[key + "_repositories"] = len(set(repos[ix]))

    # A character n-gram is a run of n characters. For example, "let" gives
    # us "le", "et" and "let". This also picks up punctuation like "=>" and "::".
    # Ignore grams found in fewer than 5 snippets and keep at most 50,000.
    vectorizer = TfidfVectorizer(
        analyzer="char", ngram_range=(2, 5), lowercase=False,
        min_df=5, max_features=50000, sublinear_tf=True,
    )
    # Each row of x is a snippet and each column is an n-gram. TF uses
    # 1 + log(count) for present grams so repetition has diminishing returns.
    # IDF downweights grams common across snippets. Fit both the vocabulary
    # and IDF on training data only so the test set can't influence them.
    x = vectorizer.fit_transform(texts[i] for i in train)

    # Logistic regression learns a weight for each (language, n-gram) pair.
    # It adds up the weighted features plus a bias for each language. The
    # highest score wins. A smaller C penalizes large weights more strongly.
    # Balancing gives rare languages like MATLAB more weight per example.
    model = LogisticRegression(C=4, class_weight="balanced", max_iter=400, tol=1e-5)
    model.fit(x, y[train])
    result["iterations"] = model.n_iter_.tolist()

    # Reuse the same model and test snippets to see how much the first few
    # lines give away. transform() uses the vocabulary and IDF learned above.
    # export.py combines the error counts from all three views for the game.
    for limit in (1, 3, 10):
        pred = model.predict(vectorizer.transform(prefix(texts[i], limit) for i in test))
        if limit < 10:
            result[f"counts_{limit}"] = confusion_matrix(truth, pred).tolist()
        result[f"accuracy_{limit}"] = accuracy_score(truth, pred)

    # After the loop, pred holds the guesses for up to 10 non-empty lines.
    # F1 is the harmonic mean of precision and recall. Macro F1 gives each
    # language an equal vote, even when their test sets differ in size.
    result["f1"] = f1_score(truth, pred, average=None).tolist()
    result["macro_f1"] = f1_score(truth, pred, average="macro")
    counts = confusion_matrix(truth, pred)
    # Rows are actual languages and columns are guesses. Dividing each row
    # by its total gives P(guess | actual). The diagonal is per-language recall.
    matrix = counts / counts.sum(axis=1, keepdims=True)
    result["counts"] = counts.tolist()
    result["confusion"] = matrix.tolist()

    # For the leaderboard, average JS → TS and TS → JS so each direction
    # counts equally. The game keeps them separate since it knows the answer.
    means = (matrix + matrix.T) / 2
    pairs = sorted(combinations(range(len(LANG)), 2), key=means.__getitem__, reverse=True)
    result["pairs"] = [
        dict(a=LANG[a], b=LANG[b], mean=means[a, b],
             a_to_b=int(counts[a, b]), b_to_a=int(counts[b, a]))
        for a, b in pairs[:15]
    ]

    Path("metrics.json").write_text(json.dumps(result, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
