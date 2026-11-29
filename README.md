# Arithmetic coding for English text

This project explores how a predictor’s probabilities become a lossless compressed file. Independent Python and Rust arithmetic coders can read each other’s archives. Start with fixed byte probabilities, then use a local language model to predict each token from the decoded prefix. The project was inspired by [3Blue1Brown’s lesson on arithmetic coding](https://www.3blue1brown.com/?lesson=arithmetic-codes).

Arithmetic coding for text is implemented. The [technical plan](TECHNICAL_PLAN.md) records measurements and the planned prequential and binary-file experiments. The [requirements](BRD.md) describe the learning goals.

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

The sample greeting opens at step zero. Choose **Binary payload bits** or **Decimal fraction** for the encoded value. To trace your own text, edit the greeting and choose **Start encoding walkthrough**. Use **Next**, **Previous**, or **Play**. The upper bar places each selected interval on the original [0, 1) scale. The lower bar zooms into the **preceding interval**. Its endpoint labels give the preceding interval’s bounds on the original scale. For example, after encoding `H`, the next step zooms from about **0.156151 to 0.157729** to show where `e` fits. Hover over an abbreviated endpoint to see the full displayed value.

To start directly with decoding, paste the binary payload (including leading zeros) or decimal fraction into **Encoded value**, select its format and matching model, enter the original UTF-8 byte count or neural token count, and choose **Decode value**. The final encoding step fills the same editable box in the selected format and sets the count automatically. The result shows the compressed payload size in bytes and its average bits per Unicode code point, including byte padding and excluding the archive header. The marker shows where the encoded value falls in each zoomed interval.

Each trace supports up to 256 symbols. The model menu reads local TOML profiles from `profiles/`. To try SmolLM2 or Qwen, first install the corresponding weights using the [model setup instructions](#model-setup-on-macos).

## CLI options

| Argument | Meaning |
|---|---|
| `encode\|decode INPUT [OUTPUT]` | Write an archive or restore a file. Use `-` as the output for stdout. |
| `--config PROFILE` | Select fixed English (default), fixed uniform, or a local neural TOML profile. Use the same profile to decode. |
| `--impl python\|rust` | Choose the arithmetic coder. Python is the default. |
| `--decimal` or `--decimal-fraction` | Display the payload as an integer or an exact fraction. |
| `--word` | Read Word body text on encode or write a new Word document on decode (.docx). |
| `--shannon` | Compare payload bits per character with the printed-English reference. |
| `-h`, `--help` | Show full usage and examples for the selected CLI. |

## Word documents

From the repository root, encode the included Declaration of Independence and decode it into a new Word file. The example includes all 56 signers. [National Archives transcript](https://www.archives.gov/founding-docs/declaration-transcript)

```sh
python3 arithtext.py encode examples/declaration-of-independence.docx /tmp/declaration.art --word
python3 arithtext.py decode /tmp/declaration.art /tmp/declaration-restored.docx --word
```

To use SmolLM2, run both commands with `.venv/bin/python` and append `--config profiles/smollm2.toml` to each.

Choose `--word` independently at either end. A Word input produces an ordinary text archive, and an existing UTF-8 text archive can be decoded into Word. Use the matching model profile as usual. Paragraphs (including those in table cells) and manual line breaks become newlines. Tabs and blank paragraphs are preserved. Word output uses plain paragraphs and normalizes line endings. Formatting, images, table layout, headers, and footers are omitted. For legacy `.doc` files, save a `.docx` copy first.

### Declaration of Independence compression results

The example Word file is 40,932 bytes. Each compressor received the same extracted body text, including the signers (9,300 UTF-8 bytes, 9,257 Unicode code points). Size reductions are relative to those 9,300 bytes. Archive sizes include all headers and trailers.

| Method | Archive bytes | Payload bits per character | Archive bits per character | Size reduction |
|---|---:|---:|---:|---:|
| Fixed English (default) | 6,115 | 5.26 | 5.28 | 34.2% |
| gzip (`-9 -n`, Apple gzip 479) | 4,112 | 3.54 | 3.55 | 55.8% |
| SmolLM2 (`profiles/smollm2.toml`) | 586 | 0.45 | 0.51 | 93.7% |

On this document, gzip saved 2,003 bytes over fixed English. SmolLM2 saved another 3,526 bytes over gzip (85.7% smaller). The SmolLM2 archive assumes the decoder already has the matching model weights.

To reproduce the comparison, add `--shannon` to either encoding command for payload and archive bits per character. After running the fixed English example above, decode its archive to stdout to feed the identical text to gzip:

```sh
python3 arithtext.py decode /tmp/declaration.art - | gzip -9 -n -c | wc -c
```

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
