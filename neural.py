"""Frozen next-token predictor shared by the Rust and Python entropy coders."""
import configparser
import hashlib
import json
import math
import struct
import time
import zlib
from pathlib import Path

import llama_cpp
import numpy as np

TOTAL = 1 << 24
HEADER = struct.Struct(">4s32sQQQI")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class Predictor:
    def __init__(self, profile):
        # Profiles use three scalar TOML fields. JSON strings are valid TOML basic strings.
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string("[model]\n" + profile.read_text())
        fields = parser["model"]
        path = profile.parent / json.loads(fields["model"])
        weights = digest(path)
        if weights != json.loads(fields["sha256"]):
            raise ValueError("model or tokenizer digest mismatch")
        self.context = fields.getint("context")
        if not 2 <= self.context <= 32768:
            raise ValueError("invalid context length")
        libs = Path(llama_cpp.__file__).parent / "lib"
        settings = [weights, self.context, llama_cpp.__version__, np.__version__,
                    [(p.name, digest(p)) for p in sorted(libs.glob("*.dylib"))]]
        self.fingerprint = hashlib.sha256(json.dumps(settings).encode()).digest()
        self.lm = llama_cpp.Llama(model_path=str(path), n_ctx=self.context, n_batch=1,
                                  n_threads=1, n_threads_batch=1, n_gpu_layers=0,
                                  flash_attn=False, verbose=False)
        # A fixed valid vocabulary ID also works on models with no BOS token.
        self.start = max(0, self.lm.token_bos())
        self.inference_seconds = self.ideal_bits = self.rounded_bits = 0.0
        self.trace = hashlib.sha256()

    def table(self, previous):
        before = time.perf_counter()
        if previous is None or self.lm.n_tokens >= self.context:
            self.lm.reset()
            previous = self.start
        self.lm.eval([previous])
        scores = np.ctypeslib.as_array(self.lm._ctx.get_logits(),
                                       shape=(self.lm.n_vocab(),)).astype(np.float64)
        self.inference_seconds += time.perf_counter() - before
        probability = np.exp(scores - scores.max())
        probability /= probability.sum()
        scaled = probability * (TOTAL - len(scores))
        floor = np.floor(scaled).astype(np.int64)
        counts = floor + 1
        leftover = TOTAL - int(counts.sum())
        order = np.argsort(-(scaled - floor), kind="stable")
        counts[order[:leftover]] += 1
        cdf = np.concatenate(([0], np.cumsum(counts)))
        self.trace.update(cdf.astype("<u4").tobytes())
        self.probability = probability
        return cdf.tolist()

    def account(self, table, token):
        self.ideal_bits -= math.log2(self.probability[token])
        self.rounded_bits -= math.log2((table[token+1] - table[token]) / TOTAL)


def transform(action, data, profile, impl, stats=None):
    import arithtext
    import native
    coder = native if impl == "rust" else arithtext
    predictor = Predictor(Path(profile))
    try:
        if action == "encode":
            data.decode("utf-8")
            tokens = predictor.lm.tokenize(data, add_bos=False, special=False)
            if predictor.lm.detokenize(tokens) != data:
                raise ValueError("tokenizer cannot reproduce the input bytes")
            def steps():
                previous = None
                for token in tokens:
                    cdf = predictor.table(previous)
                    predictor.account(cdf, token)
                    yield cdf, token
                    previous = token
            payload = coder.encode_symbols(steps())
            result = HEADER.pack(b"AN01", predictor.fingerprint, len(data), len(tokens),
                                 len(payload), zlib.crc32(data)) + payload
        else:
            if len(data) < HEADER.size:
                raise ValueError("truncated neural archive")
            magic, fingerprint, size, count, length, crc = HEADER.unpack_from(data)
            payload = data[HEADER.size:]
            if (magic != b"AN01" or fingerprint != predictor.fingerprint or
                    len(payload) != length or not length or count > size):
                raise ValueError("invalid archive or predictor mismatch")
            tokens = []
            def tables():
                for _ in range(count):
                    yield predictor.table(tokens[-1] if tokens else None)
            tokens.extend(coder.decode_symbols(payload, tables()))
            result = predictor.lm.detokenize(tokens)
            if len(result) != size or zlib.crc32(result) != crc:
                raise ValueError("decoded size or checksum mismatch")
        if stats is not None:
            stats.update(tokens=len(tokens), table_sha256=predictor.trace.hexdigest(),
                         inference_seconds=predictor.inference_seconds, payload_bytes=len(payload))
            if action == "encode":
                stats.update(ideal_bits=predictor.ideal_bits, rounded_bits=predictor.rounded_bits)
        return result
    finally:
        predictor.lm.close()
