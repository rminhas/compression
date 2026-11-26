# Compression experiments

Approved experiment sequence. Review each experiment before moving to the next. The first deliverable is a lossless text compressor that makes the relationship between prediction and compressed size measurable. [3Blue1Brown lesson](https://www.3blue1brown.com/?lesson=arithmetic-codes)

| Requirement | How we will check it |
|---|---|
| Start with arithmetic coding for text | Encode and decode a short example by hand, then recover the exact UTF-8 bytes of real files, including whitespace and Unicode. |
| Visualize encoding and decoding | Step through a text input and replay its binary payload or decimal fraction. Check that the zoomed bar labels the preceding interval’s absolute endpoints at every step for fixed English and local neural profiles. |
| Learn both Python and Rust | Exercise both APIs and the CLI. Compare the two implementations on identical inputs and predictions. |
| Run locally without internet access | With dependencies and model files staged locally, start fresh processes and encode and decode with networking disabled. Assets can be transferred from another machine. |
| Use a compact open-source predictor | Record license, artifact size, peak memory, speed and compression on the user's Mac before settling on a default. |
| Replace the model through configuration alone | Run the same commands and API calls with two supported local model profiles. Decode each archive with the matching model. |
| Explore prequential coding next | Compare a frozen predictor against one updated from previously decoded data. |
| Explore binary files third | Try byte and image-specific predictors. Verify exact file recovery and measure compressed size. |

The first end-to-end example is the English text `Hello, World!`, exactly 13 UTF-8 bytes with no trailing newline. Use longer English prose to evaluate compression and select the model. The model comparison and experiment results are in TECHNICAL_PLAN.md. Runtime and memory targets remain open for review.

Arithmetic coding is implemented and verified on this Mac. Prequential coding and binary-file experiments await the arithmetic review.
