"""Pass integer subintervals to the native Rust arithmetic coder."""
import ctypes as c
from pathlib import Path
from bisect import bisect_right

HANDLE = c.c_void_p
INT = c.c_uint64
OUTPUT = c.CFUNCTYPE(None, HANDLE, c.c_size_t)


def library():
    lib = c.CDLL(str(Path(__file__).parent / "target/release/libarithtext.dylib"))
    for name, result, args in [
        ("ac_encoder", HANDLE, []), ("ac_push", None, [HANDLE, INT, INT, INT]),
        ("ac_finish", None, [HANDLE, OUTPUT]), ("ac_decoder", HANDLE, [c.c_char_p, c.c_size_t]),
        ("ac_slot", INT, [HANDLE, INT]), ("ac_advance", None, [HANDLE, INT, INT, INT]),
        ("ac_close", None, [HANDLE]),
    ]:
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
    return lib


def encode_symbols(steps):
    lib = library()
    encoder = lib.ac_encoder()
    result = []
    try:
        for cdf, i in steps:
            lib.ac_push(encoder, int(cdf[i]), int(cdf[i+1]), int(cdf[-1]))
    finally:
        lib.ac_finish(encoder, OUTPUT(lambda p, n: result.append(c.string_at(p, n))))
    return result[0]


def decode_symbols(payload, tables):
    lib = library()
    decoder = lib.ac_decoder(payload, len(payload))
    try:
        for cdf in tables:
            i = bisect_right(cdf, lib.ac_slot(decoder, int(cdf[-1]))) - 1
            lib.ac_advance(decoder, int(cdf[i]), int(cdf[i+1]), int(cdf[-1]))
            yield i
    finally:
        lib.ac_close(decoder)
