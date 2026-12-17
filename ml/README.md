# Guess That Lang!

How do we decide which languages to show you? We trained a model to guess the
language of a code block and looked at which ones it mixed up!

The model got **95.89%** of 9,560 guesses right on repos it hadn't seen before
(macro F1 of 0.9541). It mixed up JavaScript and TypeScript the most.
We got 2,000 snippets per language except for MATLAB, which had 132.
[Confusion matrix](confusion.csv) · [Full results](metrics.json)

The game uses the model's mistakes after 1, 3 and 10 lines, counting the
3-line guesses twice. We add half a count to each wrong answer so you can
still get any language. At 500 points, each choice has a 50% chance of using
these weights. At 1,000 points, all three do.

## Training

Code comes from [The Stack Smol XL](https://huggingface.co/datasets/bigcode/the-stack-smol-xl)
and [IVA Swift CodeInt](https://huggingface.co/datasets/mvasiliniuc/iva-swift-codeint).
The original licenses apply.

Run these from `ml/` with Python 3.12. You can skip straight to `python export.py`
to regenerate the weights from the saved results.

```sh
python -m pip install -r requirements.txt
python collect.py # Downloads up to 2.72 GB
python prepare.py
python train.py
python export.py
```
