"""Lossless integer arithmetic coding with a static English byte model."""
import argparse
import gzip
import math
from collections import Counter
from bisect import bisect_right
from itertools import accumulate
from pathlib import Path
import struct
import subprocess
import sys
import zlib

HEADER = struct.Struct(">4sBQQI")
HALF = 1 << 31
QUARTER = HALF // 2
MASK = 2 * HALF - 1


def table(profile):
    counts = [1] * 256
    if profile == "english":
        for i, symbol in enumerate(b" etaoinshrdlucmfwypvbgkjqxz"):
            counts[symbol] += 27 - i
    elif profile != "uniform":
        raise ValueError("unknown byte model")
    return [0, *accumulate(counts)]


def encode(data, config="english"):
    if str(config).endswith(".toml"):
        from neural import transform
        return transform("encode", data, config, "python")
    cdf = table(config)
    payload = encode_symbols((cdf, symbol) for symbol in data)
    return HEADER.pack(b"ART1", int(config == "english"), len(data),
                       len(payload), zlib.crc32(data)) + payload


def encode_symbols(steps, observe=None):
    payload = bytearray()
    bits = pending = low = 0
    high = MASK

    def put(bit):
        nonlocal bits
        if bits % 8 == 0:
            payload.append(0)
        payload[-1] |= bit << (7 - bits % 8)
        bits += 1

    def emit(bit):
        nonlocal pending
        put(bit)
        for _ in range(pending):
            put(1 - bit)
        pending = 0

    for cdf, symbol in steps:
        width = high - low + 1
        parent_low = low
        high = low + width * cdf[symbol + 1] // cdf[-1] - 1
        low += width * cdf[symbol] // cdf[-1]
        if observe is not None:
            observe(symbol, parent_low, width, low, high + 1)
        while True:
            if high < HALF:
                emit(0)
            elif low >= HALF:
                emit(1)
                low -= HALF
                high -= HALF
            elif low >= QUARTER and high < 3 * QUARTER:
                pending += 1
                low -= QUARTER
                high -= QUARTER
            else:
                break
            low *= 2
            high = high * 2 + 1
    pending += 1
    emit(int(low >= QUARTER))
    return bytes(payload)


def decode(archive, config="english"):
    if str(config).endswith(".toml"):
        from neural import transform
        return transform("decode", archive, config, "python")
    cdf = table(config)
    if len(archive) < HEADER.size:
        raise ValueError("truncated header")
    magic, model, size, length, checksum = HEADER.unpack_from(archive)
    payload = archive[HEADER.size:]
    if (magic != b"ART1" or model != int(config == "english") or
            length != len(payload) or not length or size > length * 8):
        raise ValueError("invalid archive or model mismatch")
    data = bytes(decode_symbols(payload, (cdf for _ in range(size))))
    if zlib.crc32(data) != checksum:
        raise ValueError("checksum mismatch")
    return data


def decode_symbols(payload, tables, observe=None):
    length = len(payload)
    position = 0

    def bit():
        nonlocal position
        offset, shift = divmod(position, 8)
        position += 1
        return (payload[offset] >> (7 - shift)) & 1 if offset < length else 0

    low, high, value = 0, MASK, 0
    for _ in range(32):
        value = 2 * value + bit()
    for cdf in tables:
        width = high - low + 1
        parent_low = low
        slot = ((value - low + 1) * cdf[-1] - 1) // width
        symbol = bisect_right(cdf, slot) - 1
        yield symbol
        high = low + width * cdf[symbol + 1] // cdf[-1] - 1
        low += width * cdf[symbol] // cdf[-1]
        if observe is not None:
            observe(symbol, parent_low, width, low, high + 1)
        while True:
            if high < HALF:
                base = 0
            elif low >= HALF:
                base = HALF
            elif low >= QUARTER and high < 3 * QUARTER:
                base = QUARTER
            else:
                break
            low = 2 * (low - base)
            high = 2 * (high - base) + 1
            value = 2 * (value - base) + bit()


def decimal_payload(payload, fraction=False):
    """Display MSB-first payload bytes as an unsigned integer or binary fraction."""
    from decimal import Decimal
    value = int.from_bytes(payload, "big")
    if not fraction or value == 0:
        return str(Decimal(value))
    # Remove common powers of two, then express value / 2**places in base ten.
    trailing = (value & -value).bit_length() - 1
    places = 8 * len(payload) - trailing
    digits = str(Decimal((value >> trailing) * 5**places))
    return "0." + digits.zfill(places)


# Approximate literary English rate from Shannon (1951), introduction.
ENGLISH_REFERENCE_BPC = 1.0


def shannon_report(data, ideal, rounded, archive_bytes, header_bytes):
    try:
        characters = len(data.decode("utf-8"))
    except UnicodeDecodeError:
        return "Bits per character unavailable: input is not valid UTF-8."
    if not characters:
        return "Bits per character undefined: input has zero characters."
    payload = 8 * (archive_bytes - header_bytes)
    return "\n".join([
        f"Bits per character ({characters} Unicode code points)",
        f"  Encoded payload:             {payload / characters:.4f}",
        f"  Printed English reference:   ~{ENGLISH_REFERENCE_BPC:.1f} (Shannon, 1951; letters and space)",
        f"  Payload minus reference:     {payload / characters - ENGLISH_REFERENCE_BPC:+.4f} (approx.)",
        f"  Model cross-entropy:         {ideal / characters:.4f}",
        f"  Integer-table ideal:         {rounded / characters:.4f}",
        f"  Archive including header:    {8 * archive_bytes / characters:.4f}",
    ])


def gzip_size(data):
    return len(gzip.compress(data, compresslevel=9, mtime=0))


def gzip_report(data, archive_size):
    baseline = gzip_size(data)
    return (f"Input: {len(data)} bytes | Archive: {archive_size} bytes | "
            f"gzip -9: {baseline} bytes | Archive minus gzip: {archive_size - baseline:+d} bytes")


def main():
    parser = argparse.ArgumentParser(
        description="Compress a file with arithmetic coding or recover its original bytes.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples (from the project directory)
  .venv/bin/python arithtext.py encode examples/hello.txt hello.art
  .venv/bin/python arithtext.py decode hello.art restored.txt --impl rust
  .venv/bin/python arithtext.py encode examples/hello.txt --config profiles/smollm2.toml --decimal

Keep the binary archive for decoding. Decimal displays omit the header,
including the model identifier and message length.""")
    parser.add_argument("action", choices=["encode", "decode"],
                        help="encode writes a compressed archive by default; decode restores the original bytes")
    parser.add_argument("input", type=Path,
                        help="source file for encode, or binary archive for decode. With a neural profile, '-' reads stdin")
    parser.add_argument("output", type=Path, nargs="?",
                        help="destination file (overwritten) or '-' for stdout. Optional for decimal or --shannon reports")
    parser.add_argument("--shannon", action="store_true",
                        help="encode only: compare payload bits per character with Shannon's published estimate for printed English on stderr. "
                             "Omit OUTPUT to show the report alone")
    parser.add_argument("--compare-gzip", action="store_true",
                        help="encode only: compare complete archive sizes with gzip level 9 on stderr")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--decimal", action="store_true",
                         help="encode only: print the payload bytes as one unsigned big-endian decimal integer")
    formats.add_argument("--decimal-fraction", action="store_true",
                         help="encode only: print the exact decimal value of the binary fraction 0.payload_bits, including padding")
    parser.add_argument("--config", type=Path, metavar="PROFILE",
                        help="profile file. Default: fixed English byte weights. Use profiles/uniform for equal byte weights "
                             "or profiles/smollm2.toml or profiles/qwen.toml for UTF-8 text with a local model. "
                             "Use the matching profile to decode")
    parser.add_argument("--impl", choices=["python", "rust"], default="python",
                        help="arithmetic coder implementation (default: python). Rust requires a release build. "
                             "Both use the same predictor for neural profiles")
    args = parser.parse_intermixed_args()
    show_decimal = args.decimal or args.decimal_fraction
    if show_decimal and args.action != "encode":
        parser.error("decimal output requires encode")
    if args.shannon and args.action != "encode":
        parser.error("--shannon requires encode")
    if args.compare_gzip and args.action != "encode":
        parser.error("--compare-gzip requires encode")
    report = args.shannon or args.compare_gzip
    stats = {} if args.shannon else None
    if not (show_decimal or report) and args.output is None:
        parser.error("an output path is required for binary output")
    if args.config and args.config.suffix == ".toml":
        from neural import HEADER as archive_header, transform
        data = sys.stdin.buffer.read() if str(args.input) == "-" else args.input.read_bytes()
        result = transform(args.action, data, args.config, args.impl, stats)
    else:
        archive_header = HEADER
        config = args.config.read_text().strip() if args.config else "english"
        data = args.input.read_bytes() if report or args.impl == "python" else None
        if args.shannon:
            cdf = table(config)
            ideal = math.fsum(count * math.log2(cdf[-1] / (cdf[b+1] - cdf[b]))
                              for b, count in Counter(data).items())
            stats.update(ideal_bits=ideal, rounded_bits=ideal)
        if args.impl == "rust":
            exe = Path(__file__).resolve().parent / "target/release/arithtext"
            source = "-" if report else args.input
            result = subprocess.check_output([exe, args.action, source, "-", config], input=data)
        else:
            codec = encode if args.action == "encode" else decode
            result = codec(data, config)
    if args.shannon:
        print(shannon_report(data, stats["ideal_bits"], stats["rounded_bits"],
                             len(result), archive_header.size), file=sys.stderr)
    if args.compare_gzip:
        print(gzip_report(data, len(result)), file=sys.stderr)
    if report and args.output is None and not show_decimal:
        return
    if show_decimal:
        number = decimal_payload(result[archive_header.size:], args.decimal_fraction)
        result = (number + "\n").encode("ascii")
    if args.output is None or str(args.output) == "-":
        sys.stdout.buffer.write(result)
    else:
        args.output.write_bytes(result)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
