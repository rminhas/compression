"""Serve the offline arithmetic coding walkthrough on loopback."""
import argparse
from decimal import Decimal, localcontext
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re

from arithtext import decode_symbols, encode_symbols, table, decimal_payload

ROOT = Path(__file__).resolve().parent
MAX_SYMBOLS = 256


def profiles():
    return {p.stem: p for p in sorted((ROOT / "profiles").glob("*.toml"))}


def input_point(text, representation):
    if representation == "binary":
        digits = "".join(text.split()).removeprefix("0b")
        if not re.fullmatch("[01]{1,8192}", digits):
            raise ValueError("Enter binary digits, optionally separated by spaces.")
        return Fraction(int(digits, 2), 1 << len(digits))
    if representation != "decimal" or not re.fullmatch(r"0(?:\.[0-9]{1,4000})?", text.strip()):
        raise ValueError("Enter a decimal fraction from 0 inclusive to 1 exclusive.")
    return Fraction(text.strip())


def interval_labels(left, width):
    # Resolve both endpoints even after their difference falls below float precision.
    places = max(6, len(str(width.denominator // width.numerator)) + 2)
    with localcontext() as context:
        context.prec = places + 2
        labels = []
        for edge in (left, left + width):
            value = Decimal(edge.numerator) / Decimal(edge.denominator)
            label = format(value, f".{places}f").rstrip("0").rstrip(".")
            labels.append(label)
        return labels


def walkthrough(request):
    action, model = request["action"], request["model"]
    if action not in ("encode", "decode"):
        raise ValueError("Unknown action.")
    profile = profiles().get(model)
    if model != "english" and profile is None:
        raise ValueError("Select an available local profile.")
    text = request["input"]
    if action == "decode":
        count = request["count"]
        if type(count) is not int or not 0 <= count <= MAX_SYMBOLS:
            raise ValueError("Choose a symbol count from 0 to 256.")
        point = input_point(text, request["format"])
    elif len(text.encode()) > MAX_SYMBOLS * 8:
        raise ValueError("Use a shorter message for this walkthrough.")

    predictor = None
    if profile:
        from neural import Predictor
        predictor = Predictor(profile)
    try:
        fixed = table("english")
        symbols = []
        rows = []
        parent_left, parent_width = Fraction(0), Fraction(1)
        def observe(symbol, start, width, low, end):
            nonlocal parent_left, parent_width
            left = Fraction(low - start, width)
            span = Fraction(end - low, width)
            child = parent_left + left * parent_width
            child_width = parent_width * span
            piece = predictor.lm.detokenize([symbol]) if predictor else bytes([symbol])
            rows.append(dict(symbol=symbol, label=repr(piece)[1:], left=float(left),
                             right=float(left + span), probability=probability(symbol),
                             parent_labels=interval_labels(parent_left, parent_width),
                             absolute=[float(child), float(child + child_width)],
                             marker=float((point-parent_left)/parent_width) if action == "decode" else None))
            parent_left, parent_width = child, child_width

        cdf = fixed
        def probability(symbol):
            return (cdf[symbol+1] - cdf[symbol]) / cdf[-1]

        def tables(count):
            nonlocal cdf
            for i in range(count):
                if predictor:
                    cdf = predictor.table(symbols[i-1] if i else None)
                yield cdf

        if action == "encode":
            data = text.encode()
            symbols = predictor.lm.tokenize(data, add_bos=False, special=False) if predictor else list(data)
            if predictor and predictor.lm.detokenize(symbols) != data:
                raise ValueError("This tokenizer cannot reproduce the input exactly.")
            if len(symbols) > MAX_SYMBOLS:
                raise ValueError("Use at most 256 symbols per walkthrough.")
            payload = encode_symbols(zip(tables(len(symbols)), symbols), observe)
            binary = "".join(f"{b:08b}" for b in payload)
            fraction = decimal_payload(payload, True)
        else:
            # The decoder consumes 32 initial bits and at most 32 shifts per symbol.
            size = 4 * (count + 1)
            integer = (point.numerator << (size * 8)) // point.denominator
            symbols.extend(decode_symbols(integer.to_bytes(size, "big"), tables(count), observe))
            data = predictor.lm.detokenize(symbols) if predictor else bytes(symbols)
            binary = fraction = None
        return dict(steps=rows, count=len(symbols), binary=binary, fraction=fraction,
                    text=data.decode("utf-8", errors="backslashreplace"), hex=data.hex(" "))
    finally:
        if predictor:
            predictor.lm.close()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, content, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/":
            self.reply(200, (ROOT / "walkthrough.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/models":
            self.reply(200, json.dumps(list(profiles())).encode())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/trace" or self.headers.get_content_type() != "application/json":
            self.send_error(400)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError("Input is too large.")
            result = walkthrough(json.loads(self.rfile.read(size)))
            self.reply(200, json.dumps(result).encode())
        except (ValueError, KeyError, TypeError, OSError, ImportError, RuntimeError) as error:
            self.reply(400, json.dumps({"error": str(error)}).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local port (default 8765)")
    with HTTPServer(("127.0.0.1", parser.parse_args().port), Handler) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
