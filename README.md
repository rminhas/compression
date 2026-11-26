# Lossless arithmetic coding for text and binary files

This project explores how a predictor’s probabilities become a lossless compressed file. Independent Python and Rust arithmetic coders can read each other’s archives. Start with fixed byte probabilities, then use a local language model to predict each token from the decoded prefix. The project was inspired by [3Blue1Brown’s lesson on arithmetic coding](https://www.3blue1brown.com/?lesson=arithmetic-codes).

The text compressor supports fixed byte probabilities and frozen language models. The experimental Python binary codec learns byte frequencies or transitions as it reads each file. Both encoders support `--compare-gzip`. See the [binary experiment](BYTE_EXPERIMENT.md), [technical plan and results](TECHNICAL_PLAN.md), and [project requirements](BRD.md).

## Try it from a fresh clone

The fixed Python model runs with Python 3.9 and its standard library. From the repository root:

```sh
python3 arithtext.py encode examples/hello.txt /tmp/hello.art
python3 arithtext.py decode /tmp/hello.art /tmp/hello.txt
cmp examples/hello.txt /tmp/hello.txt
python3 arithtext.py encode examples/hello.txt --shannon
```

Build the Rust CLI and library with `cargo build --release --offline`. Neural examples below use the project virtual environment and local GGUF weights. See [model setup](#model-setup-on-macos).

## Interactive interval walkthrough

From the repository root, run `python3 walkthrough.py` for fixed English or `.venv/bin/python walkthrough.py` to also use installed neural models. Open [the local walkthrough](http://127.0.0.1:8765/). The server runs on your machine. To choose another port, pass `--port 8766` and open the URL printed at startup.

Start with **Hello, World!** and **Fixed English**. Use **Next**, **Previous**, or **Play**. The upper bar places each selected interval on the original [0, 1) scale. The lower bar zooms into the **preceding interval**. Its endpoint labels give the preceding interval’s bounds on the original scale. For example, after encoding `H`, the next step zooms from about **0.156151 to 0.157729** to show where `e` fits. Hover over an abbreviated endpoint to see the full displayed value.

Choose **Decode this payload** at the last step to replay the same intervals from the decoder’s perspective. To start from your own value, choose **Decode a value**, select the same model, and paste the binary payload (preserving leading zeros) or the decimal fraction from `--decimal-fraction`. Supply the UTF-8 byte count for fixed English or the token count for a neural model. The marker shows where the encoded value falls in each zoomed interval.

Each trace supports up to 256 symbols. The model menu reads local TOML profiles from `profiles/`. To try SmolLM2 or Qwen, first install the corresponding weights using the [model setup instructions](#model-setup-on-macos).

## CLI options

| Argument | Meaning |
|---|---|
| `encode\|decode INPUT [OUTPUT]` | Write an archive or restore a file. Use `-` as the output for stdout. |
| `--config PROFILE` | Select fixed English (default), fixed uniform, or a local neural TOML profile. Use the same profile to decode. |
| `--impl python\|rust` | Choose the arithmetic coder. Python is the default. |
| `--decimal` or `--decimal-fraction` | Display the payload as an integer or an exact fraction. |
| `--shannon` | Compare payload bits per character with the printed-English reference. |
| `-h`, `--help` | Show full usage and examples for the selected CLI. |

### Compare with gzip

Run `python3 arithtext.py encode examples/prose.txt --compare-gzip` for a size report.
The same flag works with `--config`, `--impl rust`, and the experimental
`python3 byte_codec.py encode INPUT --model order1 --compare-gzip`.
Both commands accept an output path to save the archive alongside the stderr report.
Each comparison compresses the original bytes with gzip level 9 and counts the
complete archives. A negative archive-minus-gzip value means the selected model
saved bytes over gzip. Run `python3 byte_experiment.py --compare-gzip` to see
the comparison for each original and shuffled fixture.

On the 16,384-byte alternating binary fixture, gzip used 54 bytes and the previous-byte model used 438. After shuffling those same bytes, the frequency model used 2,310 bytes, the previous-byte model used 2,484, and gzip used 2,751. [Complete binary results](byte_results.csv)

### Shakespeare length comparison

[The opening dialogue of *Coriolanus*](examples/coriolanus.txt) gives a 12,853-byte public-domain Shakespeare fixture. It is the first 474 lines of the [Tiny Shakespeare transcription at a fixed revision](https://github.com/karpathy/char-rnn/blob/6f9487a6fe5b420b7ca9afb0d7c078e37c1d1b4e/data/tinyshakespeare/input.txt), from the First Citizen's opening speech through Brutus's "Lets along." It contains speaker labels and dialogue. SHA-256: `55059cecf4250f774128408d063c4e74359dea7691254bece78957857ff2d367`.

Each row compresses a prefix of this same file from a fresh start. Archive sizes include headers. Model weights are shared by encoder and decoder and excluded from the archive sizes. The neural profiles reset context every 512 tokens. The gzip comparison uses level 9 and mtime 0.

| Original bytes | Fixed English | gzip -9 | SmolLM2 | Qwen |
|---:|---:|---:|---:|---:|
| 304 | 247 | 198 | 114 | 116 |
| 4,506 | 3,103 | 2,183 | 810 | 870 |
| 12,853 | 8,995 | 5,793 | 2,288 | 2,469 |

SmolLM2 and Qwen produced full-scene archives 60.5% and 57.4% smaller than gzip, respectively. Both had their largest percentage advantage on the 4,506-byte prefix.

All nine arithmetic archives decoded byte for byte on Linux with the Python coder, llama-cpp-python 0.3.16 and NumPy 2.0.2. Shakespeare is widely published, so these results alone cannot establish performance on unseen prose.

To reproduce the full-scene comparison with the project environment and model weights installed:

```sh
src=examples/coriolanus.txt
python3 arithtext.py encode "$src" --compare-gzip
for model in smollm2 qwen; do
    profile="profiles/$model.toml"
    .venv/bin/python arithtext.py encode "$src" "/tmp/$model.art" --config "$profile" --compare-gzip
    .venv/bin/python arithtext.py decode "/tmp/$model.art" "/tmp/$model.restored" --config "$profile"
    cmp "$src" "/tmp/$model.restored"
done
```

For a shorter row, first run `head -c 304 examples/coriolanus.txt > /tmp/coriolanus-prefix.txt` (or use 4506), then repeat with `src=/tmp/coriolanus-prefix.txt`.

## Neural example

Start in the repository root. The 13-byte greeting in `examples/hello.txt` has no trailing newline. These commands use the local SmolLM2 model, encode with Python, then decode with Rust.

```sh
.venv/bin/python trace.py examples/hello.txt --config profiles/smollm2.toml
.venv/bin/python arithtext.py encode examples/hello.txt /tmp/hello.art --config profiles/smollm2.toml
.venv/bin/python arithtext.py decode /tmp/hello.art /tmp/hello.txt --impl rust --config profiles/smollm2.toml
cmp examples/hello.txt /tmp/hello.txt
```

Use `profiles/qwen.toml` on both commands for the second model. To explore the coder before introducing a neural predictor, omit the config for a fixed English byte distribution, or pass `--config profiles/uniform` for equal byte frequencies. Each model gives every possible symbol a positive frequency.

To print only the payload as an unsigned base-ten integer, omit the output path:

```sh
.venv/bin/python arithtext.py encode examples/hello.txt --config profiles/smollm2.toml --decimal
```

Use `--decimal-fraction` to read the same bits after a binary point and print the exact decimal fraction. Both displays include the final byte’s padding and omit the archive header. Use the binary archive for decoding.

### Compare bits per character

```sh
.venv/bin/python arithtext.py encode examples/hello.txt --config profiles/smollm2.toml --shannon
```

The primary reference is approximately **1 bit per character**. Shannon estimated this rate for ordinary literary English using human next-letter predictions with up to 100 letters of context, on an alphabet of 26 letters and a space. The report subtracts this fixed reference from the stored payload bits per original Unicode code point. Case, punctuation and other Unicode characters are preserved, so the comparison is approximate. A short or highly repetitive message can fall below a long-run average. [Shannon, *Prediction and Entropy of Printed English* (1951)](https://languagelog.ldc.upenn.edu/myl/Shannon1950.pdf)

The separate model cross-entropy sums −log₂ of the model probabilities of the observed symbols and divides by the original character count. The integer-table ideal uses the probabilities actually passed to the coder. Payload size includes finalization and byte padding. Whole-archive size adds the header. The report goes to stderr and works alongside file output or a decimal display.

## Library APIs

Python takes bytes and returns bytes. Run the neural example in the project virtual environment.

```python
from arithtext import encode, decode

config = "profiles/smollm2.toml"
archive = encode(b"Hello, World!", config)
assert decode(archive, config) == b"Hello, World!"
```

Rust accepts byte slices and returns a result containing a byte vector. The fixed profiles run entirely in Rust. With a TOML profile, the Rust API starts the project-local Python predictor and uses the native Rust library for interval coding.

```rust
let config = "profiles/smollm2.toml";
let archive = arithtext::encode(b"Hello, World!", config)?;
let recovered = arithtext::decode(&archive, config)?;
assert_eq!(recovered, b"Hello, World!");
```

## Reproduce the experiment

```sh
.venv/bin/python -m unittest -q
.venv/bin/python benchmark.py examples/prose.txt --config profiles/smollm2.toml
.venv/bin/python benchmark.py examples/prose.txt --config profiles/qwen.toml
```

The benchmark encodes and decodes in four fresh processes, compares the archives byte for byte, compares hashes of all cumulative frequency tables, and checks both recovered files. It reports gzip size, model prediction cost, integer-table cost, framing overhead (archive minus payload), throughput, timed inference and peak process memory on macOS. Total time includes model verification, loading and teardown. The 304-byte prose fixture is a short original passage for a repeatable comparison. Model files are shared between archives and required for decoding.

## Model setup on macOS

For a fresh clone on Apple Silicon, create a Python 3.9 virtual environment with `python3.9 -m venv .venv` and install the pinned dependencies with `.venv/bin/pip install -r requirements.txt`. Create a `models` directory. Download the GGUF at the URL in the first line of the desired [SmolLM2](profiles/smollm2.toml) or [Qwen](profiles/qwen.toml) profile and save it at the path specified there, relative to the profile directory. Each run verifies its SHA-256 digest. Build Rust before using the Rust backend or benchmark. After setup, encoding and decoding run offline.

### Existing offline workspace

The prepared workspace contains the built Rust executable and shared library under `target/release`, local GGUF files under `models`, and the Python runtime dependencies under `.venv`. The TOML profiles give immutable source URLs and SHA-256 digests for the GGUF files, including their embedded tokenizers. The checkpoint and runtime fingerprint in each neural archive must match the local decoder.

To recreate the virtual environment on this Mac using the staged Python 3.9 wheels, use the same system Python and ABI. To rebuild Rust from source, use Cargo with an installed Rust toolchain. The Rust crate has no third-party dependencies.

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/pip install --no-index --find-links=.wheels -r requirements.txt
cargo build --release --offline
```

## Archive format

Both coders use an inclusive 32-bit interval, big-endian headers and most-significant-bit-first payloads. Each update partitions the current width in proportion to the cumulative integer counts. Common leading bits are emitted immediately. When only the middle half is occupied, the coder defers the next bit and counts pending complements. Finalization emits a distinguishing bit and pending complements, then zero-pads to a whole byte. Decoding reads implicit zero bits past the final byte and stops at the recorded symbol count.

The 25-byte ART1 header contains a four-byte magic, one-byte fixed profile ID, unsigned 64-bit byte and payload lengths, and a CRC-32 of the original. The 64-byte AN01 header contains a magic, 32-byte profile fingerprint, unsigned 64-bit byte, token and payload lengths, and a CRC-32. The profile binds the GGUF digest, inference library build, numerical library version and context length. AN01 fixes the integer total at 2²⁴, with largest-remainder allocation and token-ID tie breaking. Each block starts from the model's BOS token (ID zero if absent). At the context limit, both sides discard the previous context and predict from this seed again. Files are processed in memory.
