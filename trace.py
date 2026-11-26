"""Show how much each observed token costs under a frozen local predictor."""
import argparse
import math
from pathlib import Path

parser = argparse.ArgumentParser(
    description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    epilog="""Reading the output
  token ID     Vocabulary index of the observed token.
  probability  Fraction of the current interval assigned to that token.
  bits         Coding cost, -log2(probability), before finalization and padding.
  token bytes  The token's bytes, including any leading space.

Example
  .venv/bin/python trace.py examples/hello.txt --config profiles/smollm2.toml""")
parser.add_argument("input", type=Path, help="text file to tokenize and trace in order")
parser.add_argument("--config", type=Path, required=True, metavar="PROFILE",
                    help="local neural model TOML profile, e.g. profiles/smollm2.toml or profiles/qwen.toml")
args = parser.parse_args()

from neural import Predictor, TOTAL

model = Predictor(args.config)
try:
    data = args.input.read_bytes()
    tokens = model.lm.tokenize(data, add_bos=False, special=False)
    if model.lm.detokenize(tokens) != data:
        raise ValueError("tokenizer cannot reproduce the input bytes")
    previous = None
    print("token ID   probability    bits   token bytes")
    for i in tokens:
        cdf = model.table(previous)
        probability = (cdf[i+1] - cdf[i]) / TOTAL
        print(f"{i:8}   {probability:11.6f}  {-math.log2(probability):6.2f}   "
              f"{model.lm.detokenize([i])!r}")
        previous = i
finally:
    model.lm.close()
