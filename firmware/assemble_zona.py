"""Release CLI: assemble a program and emit little-endian words to stdout."""
import sys
import argparse

import assembler
import engine_contract


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(
        prog="release",
        description="Assemble UTF-8 source and write words as four little-endian bytes.",
    )
    parser.add_argument("input", help="input path (UTF-8)")
    args = parser.parse_args(argv)

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        sys.stderr.write("error: {}\n".format(exc))
        return 1
    except UnicodeDecodeError as exc:
        sys.stderr.write("error: {}\n".format(exc))
        return 1

    try:
        words = assembler.assemble(
            text, engine_contract.Instruction, engine_contract.validate,
            engine_contract.encode,
        )
    except Exception as exc:
        sys.stderr.write("error: {}\n".format(exc))
        return 1

    try:
        payload = b"".join(w.to_bytes(4, "little") for w in words)
    except Exception as exc:
        sys.stderr.write("error: {}\n".format(exc))
        return 1

    try:
        sys.stdout.buffer.write(payload)
    except OSError as exc:
        sys.stderr.write("error: {}\n".format(exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
