"""Experimental prequential archive codec for arbitrary file bytes."""
import argparse
from itertools import accumulate
from pathlib import Path
import sys
import zlib

from arithtext import HEADER, decode_symbols, encode_symbols, gzip_report

MODELS = ("uniform", "order0", "order1")
UNIFORM = tuple(range(257))
LIMIT = 32768


class Predictor:
    def __init__(self, model):
        if model not in MODELS:
            raise ValueError("unknown predictor")
        self.model = model
        self.previous = None
        self.rows = {}

    def context(self):
        return self.previous if self.model == "order1" else 0

    def table(self):
        row = self.rows.get(self.context())
        return (0, *accumulate(row[0])) if row else UNIFORM

    def update(self, symbol):
        key = self.context()
        if self.model != "uniform" and key is not None:
            if key not in self.rows:
                self.rows[key] = [[1] * 256, 256]
            row = self.rows[key]
            row[0][symbol] += 1
            row[1] += 1
            if row[1] >= LIMIT:
                row[0] = [(count + 1) // 2 for count in row[0]]
                row[1] = sum(row[0])
        self.previous = symbol


def encode(data, model, observe=None):
    predictor = Predictor(model)

    def steps():
        for symbol in data:
            table = predictor.table()
            yield table, symbol
            if observe:
                observe(table, symbol)
            predictor.update(symbol)

    payload = encode_symbols(steps())
    return HEADER.pack(b"AP01", MODELS.index(model), len(data), len(payload),
                       zlib.crc32(data)) + payload


def decode(archive):
    if len(archive) < HEADER.size:
        raise ValueError("truncated header")
    magic, model, size, length, checksum = HEADER.unpack_from(archive)
    payload = archive[HEADER.size:]
    if magic != b"AP01" or model >= len(MODELS) or not length or length != len(payload):
        raise ValueError("invalid archive header")
    predictor = Predictor(MODELS[model])
    tables = (predictor.table() for _ in range(size))
    data = bytearray()
    for symbol in decode_symbols(payload, tables):
        data.append(symbol)
        predictor.update(symbol)
    if zlib.crc32(data) != checksum:
        raise ValueError("checksum mismatch")
    return bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("encode", "decode"):
        sub = commands.add_parser(command)
        sub.add_argument("input", type=Path)
        sub.add_argument("output", type=Path, nargs="?" if command == "encode" else None)
        if command == "encode":
            sub.add_argument("--compare-gzip", action="store_true",
                             help="compare complete archive sizes with gzip level 9 on stderr")
            sub.add_argument("--model", choices=MODELS, default="order1")
    args = parser.parse_args()
    if args.output is None and not args.compare_gzip:
        parser.error("supply an output path or --compare-gzip")
    source = args.input.read_bytes()
    result = encode(source, args.model) if args.command == "encode" else decode(source)
    if args.command == "encode" and args.compare_gzip:
        print(gzip_report(source, len(result)), file=sys.stderr)
    if args.output is not None:
        args.output.write_bytes(result)
