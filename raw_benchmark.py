"""Read-only RAW compression experiment. See RAW_EXPERIMENT.md for usage."""
import argparse
import io
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

import imagecodecs as codecs
import numpy as np
import tifffile


def pages(tree):
    for page in tree:
        yield page
        if page.pages:
            yield from pages(page.pages)


def mosaic(path, unpacker):
    # LibRaw writes beside its input. Isolate that output from the originals.
    with TemporaryDirectory() as tmp:
        link = Path(tmp) / path.name
        link.symlink_to(path.resolve())
        subprocess.run([unpacker, "-q", "-T", str(link)], check=True)
        return tifffile.imread(str(link) + ".tiff")


def next_k(folded):
    # Previous row's mean unsigned error sets the next row's Rice parameter.
    return min(16, max(0, int(folded.sum() // folded.size).bit_length() - 1))


def rice_encode(plane):
    stream = io.BytesIO()
    k = 8
    for row in plane:
        delta = np.diff(row, prepend=np.int32(0))
        folded = ((delta << 1) ^ (delta >> 31)).astype(np.uint32)
        ends = np.cumsum((folded >> k) + 1, dtype=np.int64) - 1
        unary = np.zeros(ends[-1] + 1, dtype=np.uint8)
        unary[ends] = 1
        packed = np.packbits(unary)
        stream.write(struct.pack("<I", packed.nbytes))
        stream.write(packed)
        if k:
            dtype = np.uint8 if k <= 8 else np.uint16
            remainder = (folded & ((1 << k) - 1)).astype(dtype)
            stream.write(codecs.packints_encode(remainder, k))
        k = next_k(folded)
    return stream.getvalue()


def rice_decode(data, shape):
    stream = io.BytesIO(data)
    height, width = shape
    result = np.empty(shape, dtype=np.int32)
    k = 8
    for y in range(height):
        size, = struct.unpack("<I", stream.read(4))
        unary = np.frombuffer(stream.read(size), dtype=np.uint8)
        ends = np.flatnonzero(np.unpackbits(unary))
        if ends.size != width:
            raise ValueError("invalid Rice row")
        folded = ((np.diff(ends, prepend=-1) - 1) << k).astype(np.int32)
        if k:
            packed = stream.read((width * k + 7) // 8)
            dtype = np.uint8 if k <= 8 else np.uint16
            folded |= codecs.packints_decode(packed, dtype, k)[:width]
        result[y] = np.cumsum((folded >> 1) ^ -(folded & 1))
        k = next_k(folded)
    if stream.read(1):
        raise ValueError("trailing Rice data")
    return result


# RGGB cell order: both green measurements precede red and blue.
PHASES = ((0, 1), (1, 0), (0, 0), (1, 1))


def rice_trial(image, cross):
    encoded = []
    green = None
    if cross:
        green = (image[0::2, 1::2].astype(np.int32) + image[1::2, 0::2]) // 2
    for y, x in PHASES:
        plane = image[y::2, x::2].astype(np.int32)
        if cross and y == x:
            plane -= green
        encoded.append(rice_encode(plane))

    start = perf_counter()
    recovered = np.empty_like(image)
    for (y, x), blob in zip(PHASES, encoded):
        plane = rice_decode(blob, image[y::2, x::2].shape)
        if cross and y == x:
            plane += (recovered[0::2, 1::2].astype(np.int32) + recovered[1::2, 0::2]) // 2
        if plane.min() < 0 or plane.max() > 65535:
            raise ValueError("decoded sample outside uint16 range")
        recovered[y::2, x::2] = plane
    seconds = perf_counter() - start
    np.testing.assert_array_equal(recovered, image)
    return sum(map(len, encoded)), round(seconds, 3)


def jxl_trial(planes):
    size = seconds = 0
    for plane in planes:
        blob = codecs.jpegxl_encode(np.ascontiguousarray(plane), lossless=True,
                                    effort=5, numthreads=4)
        size += len(blob)
        start = perf_counter()
        recovered = codecs.jpegxl_decode(blob, numthreads=4)
        seconds += perf_counter() - start
        np.testing.assert_array_equal(recovered, plane)
    return size, round(seconds, 3)


def benchmark(path, unpacker):
    original = path.read_bytes()
    baseline = codecs.zstd_encode(original, level=9)
    start = perf_counter()
    restored = codecs.zstd_decode(baseline)
    seconds = perf_counter() - start
    if restored != original:
        raise ValueError("whole-file zstd mismatch")
    result = dict(file=path.name, original=len(original), zstd=len(baseline),
                  zstd_decode_seconds=round(seconds, 3))
    del original, restored, baseline
    with tifffile.TiffFile(path) as tif:
        candidates = [p for p in pages(tif.pages) if p.photometric in (32803, 34892)]
        if len(candidates) != 1:
            raise ValueError("expected exactly one primary RAW image")
        page = candidates[0]
        result["sensor_payload"] = sum(page.databytecounts)
        bayer = page.photometric == 32803
        if bayer:
            if bytes(page.tags["CFAPattern"].value) != bytes([0, 1, 1, 2]):
                raise ValueError("only RGGB mosaics supported by this experiment")
            image = mosaic(path, unpacker)
        else:
            image = page.asarray()
        if image.shape != page.shape or image.dtype != np.uint16:
            raise ValueError("unexpected decoded image layout")
    result["shape"] = image.shape
    result["jxl"] = jxl_trial([image])
    if bayer:
        if any(n % 2 for n in image.shape):
            raise ValueError("expected complete Bayer cells")
        result["jxl_planes"] = jxl_trial(image[y::2, x::2] for y, x in PHASES)
        result["rice_same"] = rice_trial(image, False)
        result["rice_cross"] = rice_trial(image, True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unpacker", default="unprocessed_raw")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.files:
        print(json.dumps(benchmark(path, args.unpacker)), flush=True)
