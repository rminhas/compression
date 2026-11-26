"""Compare fresh offline processes on one file and verify both cross-decodes."""
import argparse
import gzip
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time


def worker(action, impl, config, src, dst):
    from neural import transform
    data = Path(src).read_bytes()
    stats = {}
    start = time.perf_counter()
    result = transform(action, data, config, impl, stats)
    elapsed = time.perf_counter() - start
    Path(dst).write_bytes(result)
    raw_size = len(data if action == "encode" else result)
    stats.update(seconds=elapsed, bytes_per_second=raw_size/elapsed,
                 peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20)
    print(json.dumps(stats))


def compare(src, config):
    def run(action, impl, inp, out):
        return json.loads(subprocess.check_output([
            sys.executable, __file__, "--worker", action, impl, config, inp, out]))
    raw = src.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        archives = []
        rows = {}
        for enc, dec in [("python", "rust"), ("rust", "python")]:
            archive, restored = Path(tmp)/enc, Path(tmp)/dec
            encoded = run("encode", enc, src, archive)
            decoded = run("decode", dec, archive, restored)
            assert restored.read_bytes() == raw
            assert encoded["table_sha256"] == decoded["table_sha256"]
            archives.append(archive.read_bytes())
            rows[enc + "_encode"] = encoded
            rows[dec + "_decode"] = decoded
        assert archives[0] == archives[1]
        size = len(archives[0])
        return dict(input_bytes=len(raw), archive_bytes=size,
                    archive_bits_per_byte=size*8/len(raw) if raw else None,
                    gzip_bytes=len(gzip.compress(raw, mtime=0)), runs=rows)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:])
    else:
        parser = argparse.ArgumentParser(
            description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""Each run encodes with Python and decodes with Rust, then reverses the roles.
The JSON report includes archive and gzip sizes, bits per input byte, elapsed
time (including model setup), throughput, inference time and peak memory.
Temporary archives are removed when the comparison finishes.

Example
  .venv/bin/python benchmark.py examples/prose.txt --config profiles/smollm2.toml""")
        parser.add_argument("input", type=Path, help="UTF-8 text file used for all four runs")
        parser.add_argument("--config", type=Path, required=True, metavar="PROFILE",
                            help="local neural TOML profile used by both implementations; requires a Rust release build")
        args = parser.parse_args()
        print(json.dumps(compare(args.input, args.config), indent=2))
