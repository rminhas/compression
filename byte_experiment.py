"""Run the binary comparison. Pass --plot FILE to draw cumulative model costs."""
import argparse
import gzip
import math
import random

from arithtext import gzip_size
from byte_codec import HEADER, MODELS, decode, encode


def fixtures():
    rng = random.Random(17)
    yield "alternating", bytes.fromhex("a7 02") * 8192
    yield "regime change", bytes(rng.randrange(4) + offset
                                 for offset in (0, 252) for _ in range(8192))
    source = bytes(rng.randrange(32) for _ in range(24576))
    yield "gzip", gzip.compress(source, compresslevel=9, mtime=0)


def compare(data, model):
    positions, costs = [0], [0]
    total = 0.0
    position = 0

    def observe(table, symbol):
        nonlocal total, position
        total += math.log2(table[-1] / (table[symbol + 1] - table[symbol]))
        position += 1
        if position % 128 == 0 or position == len(data):
            positions.append(position)
            costs.append(total)

    archive = encode(data, model, observe)
    if decode(archive) != data:
        raise RuntimeError("round trip failed")
    return len(archive), positions, costs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot")
    parser.add_argument("--compare-gzip", action="store_true",
                        help="include complete gzip sizes and signed archive-size differences")
    args = parser.parse_args()
    if args.plot:
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(3, 2, figsize=(10, 8), constrained_layout=True)
    header = "fixture,sequence,input_bytes,model,payload_bits_per_byte,archive_bits_per_byte"
    if args.compare_gzip:
        header += ",archive_bytes,gzip_bytes,archive_minus_gzip_bytes"
    print(header)
    for row, (name, original) in enumerate(fixtures()):
        shuffled = bytearray(original)
        random.Random(2026).shuffle(shuffled)
        for col, (sequence, data) in enumerate((("original", original), ("shuffled", shuffled))):
            if args.compare_gzip:
                baseline = gzip_size(data)
            for model in MODELS:
                size, positions, costs = compare(data, model)
                result = (f"{name},{sequence},{len(data)},{model},"
                      f"{8*(size-HEADER.size)/len(data):.4f},{8*size/len(data):.4f}")
                if args.compare_gzip:
                    result += f",{size},{baseline},{size - baseline}"
                print(result)
                if args.plot:
                    ax = axes[row, col]
                    ax.plot(positions, costs, label=model)
                    ax.set_title(f"{name} · {sequence}")
                    ax.set(xlabel="Input bytes", ylabel="Cumulative ideal bits")
    if args.plot:
        axes[0, 0].legend()
        fig.savefig(args.plot)


if __name__ == "__main__":
    main()
