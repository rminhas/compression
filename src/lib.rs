//! ART1 static byte arithmetic coder. The inclusive interval occupies 32 bits.
const HALF: u64 = 1 << 31;
const Q: u64 = HALF / 2;

fn table(profile: &str) -> Result<[u64; 257], String> {
    let mut cdf = [1; 257];
    cdf[0] = 0;
    match profile {
        "uniform" => (),
        "english" => {
            for (i, &b) in b" etaoinshrdlucmfwypvbgkjqxz".iter().enumerate() {
                cdf[usize::from(b) + 1] += 27 - i as u64;
            }
        }
        _ => return Err("unknown byte model".into()),
    }
    for i in 1..257 {
        cdf[i] += cdf[i - 1];
    }
    Ok(cdf)
}

fn crc32(data: &[u8]) -> u32 {
    let mut crc = u32::MAX;
    for &byte in data {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1));
        }
    }
    !crc
}

#[derive(Default)]
struct Writer {
    bytes: Vec<u8>,
    bits: usize,
    pending: usize,
}
impl Writer {
    fn put(&mut self, bit: u8) {
        if self.bits % 8 == 0 {
            self.bytes.push(0);
        }
        *self.bytes.last_mut().unwrap() |= bit << (7 - self.bits % 8);
        self.bits += 1;
    }
    fn emit(&mut self, bit: u8) {
        self.put(bit);
        for _ in 0..self.pending {
            self.put(1 - bit);
        }
        self.pending = 0;
    }
}

fn narrow(low: u64, high: u64, start: u64, end: u64, total: u64) -> (u64, u64) {
    let width = high - low + 1;
    (low + width * start / total, low + width * end / total - 1)
}

fn shift_base(low: u64, high: u64) -> Option<u64> {
    if high < HALF {
        Some(0)
    } else if low >= HALF {
        Some(HALF)
    } else if low >= Q && high < 3 * Q {
        Some(Q)
    } else {
        None
    }
}

pub fn encode(data: &[u8], config: &str) -> Result<Vec<u8>, String> {
    if config.ends_with(".toml") {
        return neural("encode", data, config);
    }
    let cdf = table(config)?;
    let mut encoder = Encoder::new();
    for &byte in data {
        encoder.push(cdf[byte as usize], cdf[byte as usize + 1], cdf[256]);
    }
    let payload = encoder.finish();
    let mut out = b"ART1".to_vec();
    out.push(u8::from(config == "english"));
    out.extend((data.len() as u64).to_be_bytes());
    out.extend((payload.len() as u64).to_be_bytes());
    out.extend(crc32(data).to_be_bytes());
    out.extend(payload);
    Ok(out)
}

pub fn decode(archive: &[u8], config: &str) -> Result<Vec<u8>, String> {
    if config.ends_with(".toml") {
        return neural("decode", archive, config);
    }
    let cdf = table(config)?;
    if archive.len() < 25 || &archive[..4] != b"ART1" || archive[4] != u8::from(config == "english")
    {
        return Err("invalid archive or model mismatch".into());
    }
    let size = u64::from_be_bytes(archive[5..13].try_into().unwrap());
    let length = u64::from_be_bytes(archive[13..21].try_into().unwrap());
    let checksum = u32::from_be_bytes(archive[21..25].try_into().unwrap());
    let payload = &archive[25..];
    if length != payload.len() as u64 || length == 0 || size > length.saturating_mul(8) {
        return Err("invalid archive lengths".into());
    }
    let mut decoder = Decoder::new(payload);
    let mut data = Vec::new();
    for _ in 0..size {
        let symbol = cdf.partition_point(|&bound| bound <= decoder.slot(cdf[256])) - 1;
        data.push(symbol as u8);
        decoder.advance(cdf[symbol], cdf[symbol + 1], cdf[256]);
    }
    if crc32(&data) != checksum {
        return Err("checksum mismatch".into());
    }
    Ok(data)
}

pub struct Encoder {
    low: u64,
    high: u64,
    writer: Writer,
}
impl Encoder {
    pub fn new() -> Self {
        Self {
            low: 0,
            high: 2 * HALF - 1,
            writer: Writer::default(),
        }
    }
    pub fn push(&mut self, start: u64, end: u64, total: u64) {
        (self.low, self.high) = narrow(self.low, self.high, start, end, total);
        while let Some(base) = shift_base(self.low, self.high) {
            if base == Q {
                self.writer.pending += 1;
            } else {
                self.writer.emit(u8::from(base == HALF));
            }
            self.low = 2 * (self.low - base);
            self.high = 2 * (self.high - base) + 1;
        }
    }
    pub fn finish(mut self) -> Vec<u8> {
        self.writer.pending += 1;
        self.writer.emit(u8::from(self.low >= Q));
        self.writer.bytes
    }
}

pub struct Decoder<'a> {
    low: u64,
    high: u64,
    value: u64,
    pos: usize,
    payload: &'a [u8],
}
impl<'a> Decoder<'a> {
    pub fn new(payload: &'a [u8]) -> Self {
        let mut decoder = Self {
            low: 0,
            high: 2 * HALF - 1,
            value: 0,
            pos: 0,
            payload,
        };
        for _ in 0..32 {
            decoder.value = decoder.value * 2 + decoder.bit();
        }
        decoder
    }
    fn bit(&mut self) -> u64 {
        let byte = self.payload.get(self.pos / 8).copied().unwrap_or(0);
        let bit = (byte >> (7 - self.pos % 8)) & 1;
        self.pos += 1;
        u64::from(bit)
    }
    pub fn slot(&self, total: u64) -> u64 {
        ((self.value - self.low + 1) * total - 1) / (self.high - self.low + 1)
    }
    pub fn advance(&mut self, start: u64, end: u64, total: u64) {
        (self.low, self.high) = narrow(self.low, self.high, start, end, total);
        while let Some(base) = shift_base(self.low, self.high) {
            self.low = 2 * (self.low - base);
            self.high = 2 * (self.high - base) + 1;
            self.value = 2 * (self.value - base) + self.bit();
        }
    }
}

// The local Python adapter owns each opaque handle and the decoder's input buffer.
mod ffi {
    use super::{Decoder, Encoder};
    #[no_mangle]
    pub extern "C" fn ac_encoder() -> *mut Encoder {
        Box::into_raw(Box::new(Encoder::new()))
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_push(p: *mut Encoder, start: u64, end: u64, total: u64) {
        (*p).push(start, end, total);
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_finish(p: *mut Encoder, output: extern "C" fn(*const u8, usize)) {
        let bytes = Box::from_raw(p).finish();
        output(bytes.as_ptr(), bytes.len());
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_decoder(data: *const u8, size: usize) -> *mut Decoder<'static> {
        Box::into_raw(Box::new(Decoder::new(std::slice::from_raw_parts(
            data, size,
        ))))
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_slot(p: *mut Decoder, total: u64) -> u64 {
        (*p).slot(total)
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_advance(p: *mut Decoder, start: u64, end: u64, total: u64) {
        (*p).advance(start, end, total);
    }
    #[no_mangle]
    pub unsafe extern "C" fn ac_close(p: *mut Decoder) {
        drop(Box::from_raw(p));
    }
}

fn neural(action: &str, data: &[u8], config: &str) -> Result<Vec<u8>, String> {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
    let mut child = Command::new(root.join(".venv/bin/python"))
        .arg(root.join("arithtext.py"))
        .args([action, "-", "-", "--impl", "rust", "--config", config])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|e| e.to_string())?;
    child
        .stdin
        .take()
        .unwrap()
        .write_all(data)
        .map_err(|e| e.to_string())?;
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    if output.status.success() {
        Ok(output.stdout)
    } else {
        Err("local predictor failed".into())
    }
}
