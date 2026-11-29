"""Measure compression and verify recovery in fresh offline processes."""
import argparse
import gzip
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time


def worker(action, config, src, dst):
    from neural import transform
    data = Path(src).read_bytes()
    stats = {}
    start = time.perf_counter()
    result = transform(action, data, config, stats)
    elapsed = time.perf_counter() - start
    Path(dst).write_bytes(result)
    raw_size = len(data if action == "encode" else result)
    stats.update(seconds=elapsed, bytes_per_second=raw_size/elapsed,
                 peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20)
    print(json.dumps(stats))


def compare(src, config):
    def run(action, inp, out):
        return json.loads(subprocess.check_output([
            sys.executable, __file__, "--worker", action, config, inp, out]))
    raw = src.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        archive, restored = Path(tmp)/"archive", Path(tmp)/"restored"
        encoded = run("encode", src, archive)
        decoded = run("decode", archive, restored)
        assert restored.read_bytes() == raw
        assert encoded["table_sha256"] == decoded["table_sha256"]
        rows = {"python_encode": encoded, "python_decode": decoded}
        size = archive.stat().st_size
        return dict(input_bytes=len(raw), archive_bytes=size,
                    archive_bits_per_byte=size*8/len(raw) if raw else None,
                    gzip_bytes=len(gzip.compress(raw, mtime=0)), runs=rows)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:])
    else:
        parser = argparse.ArgumentParser(
            description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""Encoding and decoding run in separate Python processes.
The JSON report includes archive and gzip sizes, bits per input byte, elapsed
time (including model setup), throughput, inference time and peak memory.
Temporary archives are removed when the comparison finishes.

Example
  .venv/bin/python benchmark.py examples/prose.txt --config profiles/smollm2.toml""")
        parser.add_argument("input", type=Path, help="UTF-8 text file to compress")
        parser.add_argument("--config", type=Path, required=True, metavar="PROFILE",
                            help="local neural TOML profile")
        args = parser.parse_args()
        print(json.dumps(compare(args.input, args.config), indent=2))
