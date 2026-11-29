"""Archive or restore the tested 12-bit tiled linear DNG layout."""
import argparse
from io import BytesIO
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import imagecodecs as codecs
import numpy as np
import tifffile


def primary(tif):
    root = tif.pages[0]
    if "DNGVersion" not in root.tags or not root.pages or tif.is_bigtiff:
        raise ValueError("expected classic TIFF DNG with RAW SubIFD")
    matches = [p for p in root.pages if p.photometric == 34892]
    if len(matches) != 1:
        raise ValueError("expected one linear RAW image")
    p = matches[0]
    if not (p.is_tiled and p.bitspersample == 12 and p.samplesperpixel == 3
            and p.planarconfig == 1 and p.compression == 7 and p.predictor == 1
            and p.fillorder == 1 and p.imagewidth % p.tilewidth == 0
            and p.imagelength % p.tilelength == 0 and p.tilewidth % 2 == 0):
        raise ValueError("unsupported primary tile layout")
    for name in ("TileOffsets", "TileByteCounts"):
        tag = p.tags[name]
        if tag.dtype != 4 or tag.count != len(p.dataoffsets) or tag.count < 2:
            raise ValueError("expected out-of-line LONG tile tables")
    if p.tags["Compression"].dtype != 3 or p.tags["Compression"].count != 1:
        raise ValueError("expected SHORT compression tag")
    return p


def archive(source, output):
    with tifffile.TiffFile(source) as tif:
        p = primary(tif)
        end = p.dataoffsets[0]
        for offset, count in zip(p.dataoffsets, p.databytecounts):
            if offset != end:
                raise ValueError("primary tiles must form a contiguous file suffix")
            end += count
        if end != source.stat().st_size:
            raise ValueError("unexpected data after primary tiles")
        with source.open("rb") as f:
            prefix = f.read(p.dataoffsets[0])
        image = p.asarray()
    encoded = codecs.jpegxl_encode(image, lossless=True, effort=5)
    np.testing.assert_array_equal(codecs.jpegxl_decode(encoded), image)
    with ZipFile(output, "w", allowZip64=False) as z:
        z.writestr("original-prefix", prefix)
        z.writestr("linear-raw.jxl", encoded)


def restore(source, output):
    with ZipFile(source) as z:
        prefix = bytearray(z.read("original-prefix"))
        image = codecs.jpegxl_decode(z.read("linear-raw.jxl"))
    with tifffile.TiffFile(BytesIO(prefix)) as tif:
        p = primary(tif)
        if image.shape != p.shape or image.dtype != np.uint16 or image.max() >= 4096:
            raise ValueError("unexpected JPEG XL samples")
        # TIFF packs each 12-bit sample most-significant bit first.
        h, w = p.tilelength, p.tilewidth
        tile_bytes = h * w * 3 * 12 // 8
        count = len(p.dataoffsets)
        if count != image.shape[0] // h * (image.shape[1] // w):
            raise ValueError("inconsistent tile count")
        if len(prefix) + tile_bytes * count >= 2**32:
            raise ValueError("restoration exceeds classic TIFF offset range")
        order = tif.byteorder
        struct.pack_into(order + "H", prefix, p.tags["Compression"].valueoffset, 1)
        for i in range(count):
            struct.pack_into(order + "I", prefix, p.tags["TileOffsets"].valueoffset + 4*i,
                             len(prefix) + tile_bytes*i)
            struct.pack_into(order + "I", prefix, p.tags["TileByteCounts"].valueoffset + 4*i,
                             tile_bytes)
    with output.open("wb") as f:
        f.write(prefix)
        for y in range(0, image.shape[0], h):
            for x in range(0, image.shape[1], w):
                tile = np.ascontiguousarray(image[y:y+h, x:x+w])
                f.write(codecs.packints_encode(tile, 12))
    with tifffile.TiffFile(output) as tif:
        restored = next(p for p in tif.pages[0].pages if p.photometric == 34892)
        np.testing.assert_array_equal(restored.asarray(), image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("archive", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        staged = Path(tmp) / "output"
        if args.action == "archive":
            archive(args.source, staged)
        else:
            restore(args.source, staged)
        # Publish the completed file without overwriting an existing photo.
        os.link(staged, args.output)
