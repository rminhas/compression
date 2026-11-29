# Technical plan

The text compressor, Word document support, and interactive walkthrough are implemented in Python with a browser interface for the walkthrough. The proposed binary-file experiments in sections 2 and 3 are deferred. For the local text models, acceptable runtime and memory budgets remain open. To verify offline operation, stage dependencies and weights, disable networking, and encode and decode in fresh Python processes.

Update this plan in the same change whenever the implementation, supported workflows, experimental results, or project priorities change in a way that affects it.

## 1. Arithmetic coding for text

1. **Trace one message on paper.** Give A probability 3/4 and B probability 1/4. For AB, the interval goes from [0, 1) to [0, 3/4) to [9/16, 3/4). Knowing the message length, the decoder can recover both symbols from any number in that last interval. Use this as the first shared fixture.
2. **Write a Python arithmetic coder.** Start with a fixed byte-frequency table. Specify integer interval updates, renormalization, bit order, finalization and padding once. Use `Hello, World!` as the first end-to-end fixture. The API and the CLI must recover its exact 13 UTF-8 bytes, including the space, comma and exclamation mark, with no trailing newline. Check the archive against the golden bytes.
3. **Introduce the frozen language model.** Tokenize raw UTF-8 with a reversible tokenizer. Verify byte equality before encoding, including literal special-token strings, combining marks and CRLF. At each token, both sides query the same local predictor using only the recovered prefix. Subdivide the interval using the full next-token distribution. Initialize context identically and reset at fixed token counts for long files.
4. **Make probability tables reproducible.** Use one pinned local llama.cpp CPU build with the same inference settings and token-at-a-time evaluation. A shared adapter converts logits into cumulative integer frequencies. Reserve one count per allowed token, allocate remaining counts proportionally and break remainder ties by token ID. Choose a total above both vocabulary sizes and within the coder's precision. Verify identical table hashes across fresh processes on this Mac before trusting neural archives. [llama.cpp](https://github.com/ggml-org/llama.cpp)
5. **Expose the experiment.** Offer one CLI with encode, decode and a config path. The Python library exposes encode(input_bytes, config) and decode(archive_bytes, config). A versioned header records model and tokenizer fingerprints, inference and coding profile, token count, payload length and original byte length and checksum. Reject mismatched profiles, truncation and checksum failures. Keep exact model artifacts locally for future decoding.
6. **Measure the result.** Show the payload and header sizes separately for `Hello, World!`. A short message can grow once framing is included. Use longer local English prose passages to compare predictors, plus empty, repeated and context-boundary cases to check correctness. For each corpus report ideal model cost (sum of negative log-base-two token probabilities), cost after integer rounding, payload bits and whole-archive bits per original byte. Compare against gzip on identical files. Report model disk size separately as a shared decoder dependency. Compare encode/decode throughput and peak memory, timing inference separately to distinguish it from arithmetic coding time.

### Word documents and archive compatibility

The CLI applies `--word` independently on encode and decode. On encode, it extracts UTF-8 body text from a `.docx`, including table-cell paragraphs, tabs and blank paragraphs. On decode, it writes the recovered text into a new Word document with plain paragraphs. The archive stores text only. Formatting, images, headers and footers are omitted.

The same fixed (ART1) and neural (AN01) archives support both text and Word output. The CLI processes the full input in memory. For long inputs the SmolLM2 profile resets its prediction context every 512 tokens and continues. A 605-token Word round trip verified exact recovery of the extracted text across that boundary. [CLI examples](README.md#word-documents)

### Model choice

Start with the Apache-2.0 **SmolLM2-360M base** checkpoint. A base next-token predictor fits the experiment directly. Assuming “NanoGPT” means a GPT-2-small-scale run, 360M parameters is a moderate step up. At two bytes per parameter the weights alone are roughly 720 MB. Start with a local 16-bit GGUF and a 512-token context on Apple Silicon. Actual peak memory, speed and compression need measurement. [SmolLM2 model card](https://huggingface.co/HuggingFaceTB/SmolLM2-360M)

Use the Apache-2.0 **Qwen2.5-0.5B base** as the first config-only swap on the same English passages. Compare bits per input byte because the two tokenizers split the same text differently. A TOML profile selects local GGUF path, artifact digest, starting context and context length. Both models must pass tokenizer round-trip and probability-table checks through the same adapter. [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-0.5B)

**Review point.** Inspect a trace, round-trip archives offline, and compare size and runtime on a representative file before advancing.

### Interactive interval trace

The loopback server in `walkthrough.py` serves the page and computes traces using the same Python coder and predictor tables as the CLI. An optional observer records each integer interval update before renormalization. The server maps that update back to the original unit interval using exact rational arithmetic and formats the parent endpoints with increasing decimal precision. The browser animates the selected range and uses the recorded parent bounds as the zoomed axis labels in both directions.

The demo accepts a pasted binary payload or exact decimal fraction with the matching model and original symbol count. Each walkthrough supports up to 256 UTF-8 bytes for fixed English or 256 tokens for a neural model. On the final encoding step, it fills the same editable box and displays compressed payload bytes and average payload bits per Unicode code point. The calculation includes byte padding and excludes the archive header. The CLI’s `--shannon` report also gives the whole-archive rate.

For a round-trip check, encode the greeting, decode its binary payload and decimal fraction with the same symbol count, and compare the text and parent bounds at every step. [Walkthrough instructions](README.md#interactive-interval-walkthrough)

### First experiment results

Encoding and decoding produced matching per-token table hashes in fresh processes for both checkpoints and recovered the input exactly. Additional SmolLM2 checks covered empty text, CRLF, combining characters, literal special-token text and context resets.

| Input | Original bytes | Fixed English archive | SmolLM2 archive | Qwen archive | gzip |
|---|---:|---:|---:|---:|---:|
| Greeting | 13 | 36 | 68 | 67 | 33 |
| English paragraph | 304 | 220 | 98 | 97 | 207 |

The Declaration of Independence example provides a longer Word input. Its body text occupies 9,300 UTF-8 bytes (9,257 Unicode code points). Fixed English produced a 6,115-byte archive, gzip at level 9 produced 4,112 bytes, and SmolLM2 produced 586 bytes. Those sizes include framing. SmolLM2’s 0.51 archive bits per character assumes the matching weights are already available to the decoder. [Measurements and reproduction commands](README.md#declaration-of-independence-compression-results)

The neural header occupies 64 bytes. On the paragraph, SmolLM2 saved 206 bytes including framing and used about 768 MiB peak process memory. Qwen saved one additional byte and used about 1,057 MiB. The F16 GGUF artifacts occupy about 692 MiB and 948 MiB respectively. Keep SmolLM2 as the starting model for these experiments.

| Paragraph run | Encode seconds | Decode seconds | Ideal bits | Integer-table bits | Payload bits | Archive bits/input byte |
|---|---:|---:|---:|---:|---:|---:|
| smollm2 / python | 1.46 | 1.46 | 264.12 | 264.42 | 272 | 2.58 |
| qwen / python | 3.16 | 2.56 | 258.51 | 259.38 | 264 | 2.55 |

Timings are single fresh-process measurements on the local Mac and include checking the model hash and loading it. See README.md to reproduce the benchmark and inspect the token trace. Review the arithmetic results before starting the next experiment.

## 2. Prequential coding for arbitrary files

**Question for the next iteration:** How much does a general-purpose compressor gain from learning which bytes occur, and how much more can it gain from learning their order? The existing arithmetic coder already accepts all 256 byte values. Keep it fixed and vary only the predictor. A frozen language model can condition on the decoded prefix. A prequential model also learns from each byte as it arrives.

| Predictor | Information available before the next byte |
|---|---|
| Fixed uniform | Every byte has probability 1/256, an ideal cost of eight bits per byte. |
| Adaptive byte frequencies (order zero) | One count table learns the distribution of bytes across the file. |
| Adaptive transitions (order one) | The previous decoded byte selects a count table for its 256 possible successors. |

Start every count at one and reset at the start of each file. Predict using the current counts, encode or decode the byte, **then** increment its count on both sides. With shared initialization and update rules, the decoder reconstructs the tables directly. Define the first-byte distribution and a deterministic rule for rescaling large counts before implementing the comparison.

For a worked example, use the alternating hexadecimal bytes `A7 02 A7 02 …`. If all *n* previous observations after `A7` were `02`, the order-one model predicts `02` with probability *(n + 1)/(n + 256)*. Its ideal cost falls from 8 bits on the first observation to roughly 1 bit after 255 matching observations. Order zero learns the two frequent values. Order one can additionally learn which one comes next. Rare contexts have few observations and can cost more bits than a simpler predictor.

**Proposed comparison.** Run all three predictors on each original file and on the same reproducibly shuffled copy. Shuffling preserves byte counts while disrupting transitions. Compare order zero against uniform to measure gains from frequency, then compare order one against order zero before and after shuffling to investigate gains from order. Include repeated data, a file whose distribution changes halfway through, and an already-compressed file. Plot cumulative bits against position to expose startup cost and adaptation. Report payload and complete archive bits per original byte, and verify exact file recovery for every run. Keep blockwise neural adaptation as a later question.

## 3. Format-specific follow-up

After the deferred byte-prediction experiments, an image experiment could predict a grayscale pixel from its left neighbor and encode the difference modulo 256. Compare a smooth gradient with a shuffled copy containing the same pixels. Their pixel histograms match, while the distributions of neighboring differences can vary substantially. Preserve the header and other original bytes for a file-exact PGM round trip. Reconstructing pixels from a PNG is a different success criterion from reproducing its original compressed byte stream and metadata.
