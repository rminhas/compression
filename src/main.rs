use std::{
    env, fs,
    io::{self, Read, Write},
};
const HELP: &str = "Usage: arithtext encode|decode INPUT OUTPUT PROFILE

  encode   Compress INPUT and write a binary archive.
  decode   Recover the original bytes using the matching profile.
  INPUT    Source file for encode, or archive file for decode. Use '-' for stdin.
  OUTPUT   Destination file (overwritten). Use '-' to write to stdout.
  PROFILE  Required. Use english or uniform for fixed byte weights, or a local
           neural profile path such as profiles/smollm2.toml for UTF-8 text.
  -h, --help  Show this help.

Example:
  target/release/arithtext encode examples/hello.txt hello.art english
  target/release/arithtext decode hello.art restored.txt english";

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().collect();
    if args.len() == 2 && matches!(args[1].as_str(), "-h" | "--help") {
        println!("{HELP}");
        return Ok(());
    }
    let [_, action, input, output, config] = &args[..] else {
        return Err("expected ACTION INPUT OUTPUT PROFILE; use --help for examples".into());
    };
    let data = if input == "-" {
        let mut bytes = Vec::new();
        io::stdin().read_to_end(&mut bytes)?;
        bytes
    } else {
        fs::read(input)?
    };
    let result = match action.as_str() {
        "encode" => arithtext::encode(&data, config)?,
        "decode" => arithtext::decode(&data, config)?,
        _ => return Err("unknown action".into()),
    };
    if output == "-" {
        io::stdout().lock().write_all(&result)?;
    } else {
        fs::write(output, result)?;
    }
    Ok(())
}
fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(1);
    }
}
