# RAW compression experiment

Five local inputs were read without cropping, demosaicing, black subtraction or rendering. The Sony α1 II and Nikon Z8 files contain RGGB mosaics. The iPhone 12 Pro DNG contains a 12-bit linear three-channel primary image, a preview and three auxiliary images.

## Decision · 29 November 2026

Pause RAW compression development across all three formats. For this personal archive, a 5–6% reduction in whole-file size does not justify encoding every photo and restoring it before editing. A future approach is worth revisiting if it offers materially greater savings against files already on disk, preserves recorded samples and metadata, and has a practical restore cost. A shared model is acceptable if its storage cost is counted across the collection.

## Results

Decimal MB. Sensor columns contain actual encoded payload sizes. The zstd column includes the entire original file. Every measured codec was decoded and checked for equality against its input.

| File | Original file | Whole-file zstd | Camera sensor payload | JPEG XL | Four JPEG XL planes | Same-color Rice | Green-assisted Rice |
|---|---:|---:|---:|---:|---:|---:|---:|
| DSC00291.ARW | 23.75 | 23.64 | 21.34 | 23.58 | 20.76 | 24.57 | 25.21 |
| DSC03196.ARW | 56.03 | 55.02 | 50.16 | 51.54 | 41.58 | 52.34 | 53.59 |
| _Z8N1644.NEF | 34.82 | 34.28 | 28.57 | 56.80 | 50.29 | 51.33 | 52.31 |
| _Z8N7706.NEF | 35.46 | 34.66 | 28.57 | 57.37 | 49.20 | 50.97 | 51.84 |
| IMG_6645.DNG | 31.03 | 30.48 | 25.35 | 12.89 | — | — | — |

JPEG XL used lossless mode at effort 7. Four-plane coding writes an independent grayscale stream for each Bayer phase. Rice coding uses left-neighbor differences within each plane and derives the current row's Rice parameter from the preceding decoded row. The cross-color variant first subtracts the mean of the two greens in each Bayer cell from red and blue. Its larger payloads on all four mosaics apply to this predictor and sample set. Compression was measured on complete images. The script also reports in-memory decode seconds, excluding disk I/O and equality checks.

## What the results establish

- **Sony ARW.** Four independent Bayer planes saved 0.58 MB and 8.58 MB against the two camera sensor payloads. An editable, metadata-preserving Sony restore was never demonstrated, so these figures are potential savings.
- **iPhone DNG.** The prototype saved 40.2% on a complete, restorable archive of one linear DNG. Its layout and three-channel image differ from the Sony and Nikon mosaics.
- **Nikon NEF.** Both Z8 files use 28,565,504 bytes for 8,280 × 5,520 decoded samples, about 5 bits per sample. A predictor working on the decoded mosaics would have to improve on the best measured lossless payloads by 42–43% to break even with the camera.

A separate in-memory Nikon trial transcoded the two embedded JPEG previews reversibly with JPEG XL, compressed the camera sensor stream and intervening file regions separately with zstd level 12, and framed each chunk with a one-byte codec ID and a four-byte little-endian length. Decoding and concatenating the chunks recovered every original file byte.

| Z8 file | Original bytes | Framed archive (MB) | Whole-file saving |
|---|---:|---:|---:|
| _Z8N1644.NEF | 34,822,144 | 32.89 | 5.56% |
| _Z8N7706.NEF | 35,459,584 | 33.32 | 6.03% |

Two research ideas remain open. A frozen RAW-specific predictor could be evaluated against the camera payload, counting shared weights and restore time. RAWIC reports a 7.7% average bitrate reduction over JPEG XL on its benchmarks. The model was never run on these files. A different approach could recode Nikon’s existing compressed coefficients, retaining information about how the camera represented the image. The observed results apply to these five files and their recording modes. [RAWIC paper](https://arxiv.org/abs/2603.28105)

## Reproduce

Use Python 3.12 and an isolated environment. The tested wheels were numpy 2.5.5, tifffile 2026.11.26 and imagecodecs 2026.11.11. For mosaics the benchmark calls LibRaw's unprocessed_raw without autoscaling. The tested [LibRaw revision](https://github.com/LibRaw/LibRaw/tree/4ebe3c74767b979d35736d8de029a9ccf594acd3) built on macOS with the following command from the LibRaw source directory.

```sh
make -j6 -f Makefile.dist bin/unprocessed_raw
```

Supply your own compatible sample photos in the examples directory. The original test photos were local fixtures. With the Python dependencies installed, run the following commands from this repository.

```sh
python raw_benchmark.py --unpacker /path/to/LibRaw/bin/unprocessed_raw examples/*.ARW examples/*.NEF examples/*.DNG
python raw_dng.py archive examples/IMG_6645.DNG photo.raw.zip
python raw_dng.py restore photo.raw.zip restored.dng
```

The prototype DNG archive stores the source prefix verbatim plus a lossless JPEG XL stream in a ZIP container. It supports the tested layout with a contiguous suffix of full-size primary tiles. Restoration writes an uncompressed 12-bit tiled primary image. Only the compression tag, tile offsets and tile byte counts are updated in the prefix. Output paths must be new.

For IMG_6645.DNG the archive occupied 18,570,049 bytes and the restored DNG occupied 60,551,120 bytes. All 36,578,304 primary sample values were compared with tifffile. The restored prefix matched the source byte for byte outside the three storage fields. The preview and auxiliary payloads were within that prefix and kept their offsets and lengths. A second read with rawpy 0.28.0 also produced equal RAW arrays. Editor interoperability and other DNG layouts have not been tested.
