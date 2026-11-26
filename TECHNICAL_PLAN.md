# Technical plan

The text walkthrough, Shakespeare length comparison, and arbitrary-byte experiment are complete. Open questions include neural compression on previously unseen prose, acceptable runtime and memory budgets, and the proposed grayscale image experiment in section 3. Offline cross-decoding with networking disabled remains a separate verification step.

## 1. Arithmetic coding for text

1. **Trace one message on paper.** Give A probability 3/4 and B probability 1/4. For AB, the interval goes from [0, 1) to [0, 3/4) to [9/16, 3/4). Knowing the message length, the decoder can recover both symbols from any number in that last interval. Use this as the first shared fixture.
2. **Write a Python reference coder, then a native Rust coder.** Start with a fixed byte-frequency table. Specify integer interval updates, renormalization, bit order, finalization and padding once. Use `Hello, World!` as the first end-to-end fixture. Both APIs and the CLI must recover its exact 13 UTF-8 bytes, including the space, comma and exclamation mark, with no trailing newline. Match golden bytes and decode each other's output. This isolates language differences such as Python's arbitrary-precision integers and Rust's need for explicit intermediate widths.
3. **Introduce the frozen language model.** Tokenize raw UTF-8 with a reversible tokenizer. Verify byte equality before encoding, including literal special-token strings, combining marks and CRLF. At each token, both sides query the same local predictor using only the recovered prefix. Subdivide the interval using the full next-token distribution. Initialize context identically and reset at fixed token counts for long files.
4. **Make probability tables reproducible.** Use one pinned local llama.cpp CPU build with the same inference settings and token-at-a-time evaluation in both languages. A shared adapter converts logits into cumulative integer frequencies. Reserve one count per allowed token, allocate remaining counts proportionally and break remainder ties by token ID. Choose a total above both vocabulary sizes and within the coder's precision. Verify identical table hashes across fresh processes and both callers on this Mac before trusting neural archives. [llama.cpp](https://github.com/ggml-org/llama.cpp)
5. **Expose the experiment.** Offer one CLI with encode, decode, a config path and a Python/Rust implementation selector. Both libraries expose encode(input_bytes, config) and decode(archive_bytes, config). A versioned header records model and tokenizer fingerprints, inference and coding profile, token count, payload length and original byte length and checksum. Reject mismatched profiles, truncation and checksum failures. Keep exact model artifacts locally for future decoding.
6. **Measure the result.** Show the payload and header sizes separately for `Hello, World!`. A short message can grow once framing is included. Use longer local English prose passages to compare predictors, plus empty, repeated and context-boundary cases to check correctness. For each corpus report ideal model cost (sum of negative log-base-two token probabilities), cost after integer rounding, payload bits and whole-archive bits per original byte. Compare against gzip on identical files. Report model disk size separately as a shared decoder dependency. Compare encode/decode throughput and peak memory, timing inference separately so it does not obscure differences between the coders.

### Model choice

Start with the Apache-2.0 **SmolLM2-360M base** checkpoint. A base next-token predictor fits the experiment directly. Assuming “NanoGPT” means a GPT-2-small-scale run, 360M parameters is a moderate step up. At two bytes per parameter the weights alone are roughly 720 MB. Start with a local 16-bit GGUF and a 512-token context on Apple Silicon. Actual peak memory, speed and compression need measurement. [SmolLM2 model card](https://huggingface.co/HuggingFaceTB/SmolLM2-360M)

Use the Apache-2.0 **Qwen2.5-0.5B base** as the first config-only swap on the same English passages. Compare bits per input byte because the two tokenizers split the same text differently. A TOML profile selects local GGUF path, artifact digest, starting context and context length. Both models must pass tokenizer round-trip and probability-table checks through the same adapter. [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-0.5B)

**Review point.** Inspect a trace, cross-decode archives in both directions offline, and compare size and runtime on a representative file before advancing.

### Interactive interval trace

The loopback server in `walkthrough.py` serves the page and computes traces using the same Python coder and predictor tables as the CLI. An optional observer records each integer interval update before renormalization. The server maps that update back to the original unit interval using exact rational arithmetic and formats the parent endpoints with increasing decimal precision. The browser animates the selected range and uses the recorded parent bounds as the zoomed axis labels in both directions.

For a round-trip check, encode the greeting, decode its binary payload and decimal fraction with the same symbol count, and compare the text and parent bounds at every step. [Walkthrough instructions](README.md#interactive-interval-walkthrough)

### First experiment results

Both language implementations produced identical archives and matching per-token table hashes in fresh processes for both checkpoints. Cross-decoding recovered the input exactly. Additional SmolLM2 checks covered empty text, CRLF, combining characters, literal special-token text and context resets.

| Input | Original bytes | Fixed English archive | SmolLM2 archive | Qwen archive | gzip |
|---|---:|---:|---:|---:|---:|
| Greeting | 13 | 36 | 68 | 67 | 33 |
| English paragraph | 304 | 220 | 98 | 97 | 207 |

The neural header occupies 64 bytes. On the paragraph, SmolLM2 saved 206 bytes including framing and used about 768 MiB peak process memory. Qwen saved one additional byte and used about 1,057 MiB. The F16 GGUF artifacts occupy about 692 MiB and 948 MiB respectively. Keep SmolLM2 as the starting model for these experiments.

| Paragraph run | Encode seconds | Decode seconds | Ideal bits | Integer-table bits | Payload bits | Archive bits/input byte |
|---|---:|---:|---:|---:|---:|---:|
| smollm2 / python | 1.46 | 1.46 | 264.12 | 264.42 | 272 | 2.58 |
| smollm2 / rust | 1.46 | 1.46 | 264.12 | 264.42 | 272 | 2.58 |
| qwen / python | 3.16 | 2.56 | 258.51 | 259.38 | 264 | 2.55 |
| qwen / rust | 3.08 | 3.16 | 258.51 | 259.38 | 264 | 2.55 |

Timings are single fresh-process measurements on the local Mac and include checking the model hash and loading it. See README.md to reproduce the benchmark and inspect the token trace. Review the arithmetic results before starting the next experiment.

### Text length and gzip

Three prefixes of the same Shakespeare scene were encoded independently. SmolLM2 beat gzip level 9 by 42.4%, 62.9%, and 60.5% on inputs of 304, 4,506, and 12,853 bytes. Qwen also beat gzip at all three lengths. Longer inputs spread the 64-byte neural header over more text, but gzip also benefits from repetition. This experiment does not isolate prior exposure to Shakespeare. All 12 archives across fixed English, gzip, SmolLM2, and Qwen recovered the original bytes. The size comparison assumes both endpoints already have the model weights. [Measurements and reproduction commands](README.md#shakespeare-length-comparison)

## 2. Prequential coding for arbitrary files

**Experiment question.** How much does a general-purpose compressor gain from learning which bytes occur, and how much more can it gain from learning their order? The existing arithmetic coder already accepts all 256 byte values. Keep it fixed and vary only the predictor. A frozen language model can condition on the decoded prefix. A prequential model also learns from each byte as it arrives.

| Predictor | Information available before the next byte |
|---|---|
| Fixed uniform | Every byte has probability 1/256, an ideal cost of eight bits per byte. |
| Adaptive byte frequencies (order zero) | One count table learns the distribution of bytes across the file. |
| Adaptive transitions (order one) | The previous decoded byte selects a count table for its 256 possible successors. |

Start every count at one and reset at the start of each file. Predict using the current counts, encode or decode the byte, **then** increment its count on both sides. With shared initialization and update rules, the decoder reconstructs the tables directly. All models start with a uniform first-byte distribution. When an adaptive row reaches a total of 32,768, both sides halve its counts, rounding each up.

For a worked example, use the alternating hexadecimal bytes `A7 02 A7 02 …`. If all *n* previous observations after `A7` were `02`, the order-one model predicts `02` with probability *(n + 1)/(n + 256)*. Its ideal cost falls from 8 bits on the first observation to roughly 1 bit after 255 matching observations. Order zero learns the two frequent values. Order one can additionally learn which one comes next. Rare contexts have few observations and can cost more bits than a simpler predictor.

**Completed comparison.** All 18 Python archives recovered the original bytes across three fixtures, two orderings, and three predictors. On alternating bytes, order one improved on order zero (438 versus 2,310 archive bytes), while gzip compressed the same input to 54 bytes. After shuffling, both adaptive models beat gzip. The regime-switch fixture also benefited from context before shuffling. All three predictors expanded the already-compressed gzip fixture. The benchmark records payload and whole-archive rates and can plot cumulative ideal bits. [Results](byte_results.csv) · [Method and commands](BYTE_EXPERIMENT.md)

## 3. Format-specific follow-up

A proposed follow-up would predict a grayscale pixel from its left neighbor and encode the difference modulo 256. Compare a smooth gradient with a shuffled copy containing the same pixels. Their pixel histograms match, while the distributions of neighboring differences can vary substantially. Preserve the header and other original bytes for a file-exact PGM round trip. Reconstructing pixels from a PNG is a different success criterion from reproducing its original compressed byte stream and metadata.
