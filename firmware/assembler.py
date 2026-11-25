"""Original symbolic assembler for a 32-bit pin sequencer.

Line syntax:  [label:] [OPCODE] [field=value ...] [# comment]
Labels are case-sensitive ASCII identifiers ending in ':'.
Field values are unsigned decimal, 0x hex, or 0b binary.
A label is accepted only for the 'target' field.
"""

import re


class AssemblerError(Exception):
    """Raised on a lexer/semantic error with a 1-based line number."""

    def __init__(self, line, message):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


_OPS = {
    "HALT": (),
    "SAMPLE": (),
    "DRIVE": ("mask", "direction", "value"),
    "OD": ("mask", "value"),
    "WAIT": ("count",),
    "WAITMATCH": ("count", "mask", "value"),
    "JMP": ("target",),
    "JMATCH": ("mask", "value", "target"),
    "LDI": ("register", "value"),
    "SHIFT": ("register", "pin", "msb"),
    "DJNZ": ("register", "target"),
    "CAPBIT": ("pin",),
    "CAPBOOL": ("pin",),
    "PUBLISH": (),
}

_ASCII_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _parse_value(text, line):
    """Parse an unsigned decimal / 0x hex / 0b binary literal."""
    try:
        if text.lower().startswith("0x"):
            if len(text) > 2 and re.fullmatch(r"0x[0-9a-fA-F]+", text):
                return int(text, 16)
        elif text.lower().startswith("0b"):
            if len(text) > 2 and re.fullmatch(r"0b[01]+", text):
                return int(text, 2)
        elif re.fullmatch(r"[0-9]+", text):
            return int(text, 10)
    except ValueError:
        pass
    raise AssemblerError(line, f"invalid numeric value {text!r}")


def _strip_comment(text):
    # Preserve '#' only when not nested inside a token value (no token has '#').
    idx = text.find("#")
    if idx == -1:
        return text
    return text[:idx]


def parse_line(line_number, text):
    """Return (label, opcode, operands) for one line, or None if blank.

    Operands is a dict of field-name -> integer value.
    """
    text = _strip_comment(text).strip()
    if not text:
        return None

    tokens = text.split()

    label = None
    if tokens[0].endswith(":"):
        label = tokens[0][:-1]
        tokens = tokens[1:]

    if label is not None:
        if not _ASCII_ID.match(label):
            raise AssemblerError(line_number, f"invalid label {label!r}")
        if not tokens:
            raise AssemblerError(
                line_number, f"label {label!r} must denote an instruction address"
            )

    opcode = tokens[0]
    fields = tokens[1:]

    if not _ASCII_ID.match(opcode):
        raise AssemblerError(line_number, f"invalid opcode {opcode!r}")

    if opcode not in _OPS:
        raise AssemblerError(line_number, f"unknown opcode {opcode!r}")

    expected = _OPS[opcode]
    operands = {}
    for field in fields:
        if "=" not in field:
            raise AssemblerError(
                line_number, f"expected field=value operand, got {field!r}"
            )
        name, value_text = field.split("=", 1)
        if not _ASCII_ID.match(name):
            raise AssemblerError(line_number, f"invalid field name {name!r}")
        if name not in expected:
            raise AssemblerError(
                line_number, f"unexpected field {name!r} for {opcode}"
            )
        if name in operands:
            raise AssemblerError(line_number, f"duplicate field {name!r}")
        if name == "target" and _ASCII_ID.match(value_text):
            operands[name] = value_text  # keep label for later resolution
        else:
            operands[name] = _parse_value(value_text, line_number)

    for name in expected:
        if name not in operands:
            raise AssemblerError(line_number, f"missing field {name!r} for {opcode}")

    return label, opcode, operands


def _collect_lines(text):
    return text.splitlines()


def assemble(text, instruction, validate, encode):
    """Assemble pin-sequencer source into a list of integer words.

    text: raw source. instruction(op, **operands) builds a word description.
    validate: validates the collected program (list of word descriptions).
    encode: turns one word description into its integer word.
    Returns list[int], 1..64 instructions.
    """
    lines = _collect_lines(text)
    label_to_index = {}
    parsed_lines = []  # (line_number, opcode, operands)

    index = 0
    for line_number, line in enumerate(lines, start=1):
        parsed = parse_line(line_number, line)
        if parsed is None:
            continue
        label, opcode, operands = parsed
        if label is not None:
            if label in label_to_index:
                raise AssemblerError(line_number, f"duplicate label {label!r}")
            label_to_index[label] = index
        parsed_lines.append((line_number, opcode, operands))
        index += 1

    if not 1 <= index <= 64:
        raise AssemblerError(
            1, f"program must be 1..64 instructions, got {index}"
        )

    descriptions = []
    for line_number, opcode, operands in parsed_lines:
        resolved = dict(operands)
        for key, val in list(resolved.items()):
            # A target field may carry a numeric literal or a label.
            if key == "target":
                if isinstance(val, str):
                    # Label: resolve to its address.
                    if val not in label_to_index:
                        raise AssemblerError(
                            line_number, f"branch target {val!r} outside the program"
                        )
                    resolved[key] = label_to_index[val]
                # Any target must name an instruction address in this program.
                if not 0 <= resolved[key] < index:
                    raise AssemblerError(
                        line_number,
                        f"branch target {resolved[key]!r} outside the program",
                    )
        try:
            descriptions.append(instruction(opcode, **resolved))
        except ValueError as exc:
            raise AssemblerError(line_number, f"{opcode}: {exc}")

    try:
        validate(descriptions)
    except ValueError as exc:
        raise AssemblerError(
            1, f"program rejected by validate: {exc}"
        )

    words = []
    for (line_number, _opcode, _operands), desc in zip(parsed_lines, descriptions):
        try:
            words.append(encode(desc))
        except ValueError as exc:
            raise AssemblerError(line_number, f"encode: {exc}")
    return words
