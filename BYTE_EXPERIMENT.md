# Prequential coding for arbitrary bytes

Run `python3 byte_experiment.py` for the measured payload and whole-archive rates. Add `--plot byte_cost.png` with Matplotlib installed for cumulative ideal costs. Only plotting requires an external package. See [measured results](byte_results.csv).

To compress your own file, run `python3 byte_codec.py encode INPUT ARCHIVE --model order1`, followed by `python3 byte_codec.py decode ARCHIVE OUTPUT`. Use `cmp INPUT OUTPUT` to verify. This experimental Python format uses the existing interval coder and a separate AP01 magic with the same 25-byte header layout. Predictor IDs 0, 1 and 2 mean uniform, order zero and order one. Each file starts with unit pseudocounts. The first order-one byte uses uniform probabilities. Update the selected row after each observation. When its total reaches 32768, halve all counts in that row, rounding up.

On 16384 alternating bytes, the complete order-one archive took 0.214 bits per input byte. Shuffling raised this to 1.213. The order-zero archive took 1.128 in both cases. Shuffling keeps the histogram while removing the deterministic successor. Maintaining a separate row for each predecessor adds learning cost.

The regime-change fixture switches between two disjoint four-byte alphabets halfway through. On the original, the previous byte identifies the active alphabet except at the switch. The order-one rate rose from 2.566 to 3.555 after shuffling, while order zero stayed at 3.125. All models expanded the gzip control. Exact gzip bytes can vary with the Python and zlib versions. All 18 archives recovered the input exactly. The plotted model cost excludes arithmetic finalization, padding and the header.
