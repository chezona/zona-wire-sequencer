"""Executable proposal for cycle semantics. Not RTL and not a proof.

Inputs are already synchronized, digital observations. Output rows are post-edge.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Instruction:
    op: str
    mask: int = 0
    value: int = 0
    direction: int = 0
    count: int = 0
    target: int = 0
    register: int = 0
    pin: int = 0
    msb: int = 0


@dataclass(frozen=True)
class Row:
    cycle: int
    pc: int
    data: int
    oe: int
    status: str


def validate(program):
    if not 1 <= len(program) <= 64:
        raise ValueError('program size must be 1..64')
    for ins in program:
        if ins.op not in OPCODES:
            raise ValueError('unknown opcode')
        if any(not 0 <= n <= 255 for n in (ins.mask, ins.value, ins.direction)):
            raise ValueError('pin operand outside 8 bits')
        if ins.register not in (0, 1) or ins.msb not in (0, 1) or not 0 <= ins.pin <= 7:
            raise ValueError('invalid register, shift direction or pin')
        if ins.op == 'WAIT' and not 1 <= ins.count <= 0xffffff:
            raise ValueError('WAIT count must be 1..2^24-1')
        if ins.op == 'WAITMATCH' and (not ins.mask or not 1 <= ins.count <= 4095):
            raise ValueError('WAITMATCH needs a nonempty mask and 1..4095 observations')
        if ins.op in {'JMP', 'JMATCH', 'DJNZ'} and not 0 <= ins.target < len(program):
            raise ValueError('branch target not loaded')


def execute(program, inputs=(), *, budget=1024, abort_cycles=(), wait_extra=0,
            force_oe=None):
    """Mutation switches are experiments only; the default is the proposed model."""
    validate(program)
    for _rec in program:
        if _rec.op in ("CAPBIT", "CAPBOOL", "PUBLISH"):
            raise ValueError(_rec.op)
    if not 1 <= budget <= 0xffffff:
        raise ValueError('run budget must be positive and fit 24 bits')
    samples = list(inputs)
    aborts = set(abort_cycles)
    pc = value = direction = od = remaining = sampled = 0
    registers = [0, 0]
    trace = []
    for cycle in range(budget + 1):
        status = 'RUNNING'
        before_pc = pc
        if cycle in aborts:
            status = 'ABORT'
        elif cycle == budget:
            status = 'BUDGET'
        elif not 0 <= pc < len(program):
            status = 'FETCH'
        else:
            ins = program[pc]
            if ins.op == 'DRIVE':
                value = (value & ~ins.mask) | (ins.value & ins.mask)
                direction = (direction & ~ins.mask) | (ins.direction & ins.mask)
                pc += 1
            elif ins.op == 'OD':
                od = (od & ~ins.mask) | (ins.value & ins.mask)
                pc += 1
            elif ins.op == 'LDI':
                registers[ins.register] = ins.value
                pc += 1
            elif ins.op == 'SHIFT':
                data_bit = (registers[ins.register] >> (7 if ins.msb else 0)) & 1
                pin_mask = 1 << ins.pin
                value = (value & ~pin_mask) | (data_bit << ins.pin)
                direction |= pin_mask
                registers[ins.register] = ((registers[ins.register] << 1) if ins.msb else (registers[ins.register] >> 1)) & 255
                pc += 1
            elif ins.op == 'DJNZ':
                registers[ins.register] = (registers[ins.register] - 1) & 255
                pc = ins.target if registers[ins.register] else pc + 1
            elif ins.op == 'SAMPLE':
                sampled = samples[cycle] if cycle < len(samples) else 0
                pc += 1
            elif ins.op == 'JMATCH':
                pc = ins.target if (sampled & ins.mask) == (ins.value & ins.mask) else pc + 1
            elif ins.op == 'JMP':
                pc = ins.target
            elif ins.op == 'HALT':
                status = 'HALT'
            elif ins.op in {'WAIT', 'WAITMATCH'}:
                if remaining == 0:
                    remaining = ins.count + (wait_extra if ins.op == 'WAIT' else 0)
                observed = samples[cycle] if cycle < len(samples) else 0
                match = ins.op == 'WAITMATCH' and (observed & ins.mask) == (ins.value & ins.mask)
                remaining -= 1
                if match:
                    remaining = 0
                    pc += 1
                elif remaining == 0:
                    if ins.op == 'WAITMATCH':
                        status = 'TIMEOUT'
                    else:
                        pc += 1
        if status != 'RUNNING':
            direction = 0
        data = value & ~od & 255
        oe = direction & (~od | ~value) & 255
        if force_oe is not None and status == 'RUNNING':
            oe = force_oe
        trace.append(Row(cycle, before_pc, data, oe, status))
        if status != 'RUNNING':
            break
    return trace


def uart_program(payload, bit_cycles):
    """Lower unrolled 8N1 TX to the proposed instruction subset."""
    if bit_cycles < 1:
        raise ValueError('positive bit period required')
    program = [Instruction('DRIVE', mask=1, value=1, direction=1)]
    for byte in payload:
        if not 0 <= byte <= 255:
            raise ValueError('payload byte outside 8 bits')
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            program.append(Instruction('DRIVE', mask=1, value=bit, direction=1))
            if bit_cycles > 1:
                program.append(Instruction('WAIT', count=bit_cycles - 1))
    program.append(Instruction('HALT'))
    validate(program)
    return program


OPCODES = {'HALT': 0, 'DRIVE': 1, 'OD': 2, 'WAIT': 3,
           'WAITMATCH': 4, 'JMP': 5, 'SAMPLE': 6, 'JMATCH': 7, 'LDI': 8, 'SHIFT': 9, 'DJNZ': 10,
           'CAPBIT': 11, 'PUBLISH': 12, 'CAPBOOL': 13}


def encode_capture_operand(pin):
    """Return the bits for a validated capture pin."""
    if type(pin) is not int:
        raise ValueError("capture pin must be an integer")
    if pin < 0 or pin > 7:
        raise ValueError(f"invalid capture pin: {pin}")
    return pin << 4


def encode(ins):
    """Canonical 32-bit encoding; reject ignored structured operands."""
    if ins.op not in OPCODES:
        raise ValueError('unknown opcode')
    word = OPCODES[ins.op] << 28
    if ins.op == 'DRIVE':
        word |= ins.mask << 16 | ins.direction << 8 | ins.value
    elif ins.op == 'OD':
        word |= ins.mask << 16 | ins.value
    elif ins.op == 'WAIT':
        word |= ins.count
    elif ins.op == 'WAITMATCH':
        word |= ins.count << 16 | ins.mask << 8 | ins.value
    elif ins.op == 'JMP':
        word |= ins.target
    elif ins.op == 'JMATCH':
        word |= ins.mask << 16 | ins.value << 8 | ins.target
    elif ins.op == 'LDI':
        word |= ins.register << 8 | ins.value
    elif ins.op == 'SHIFT':
        word |= ins.msb << 9 | ins.register << 8 | ins.pin << 4
    elif ins.op == 'DJNZ':
        word |= ins.register << 8 | ins.target
    elif ins.op in ('CAPBIT', 'CAPBOOL'):
        word |= encode_capture_operand(ins.pin)
    if decode(word) != ins:
        raise ValueError('noncanonical or out-of-range operands')
    return word


def decode(word):
    if not isinstance(word, int) or not 0 <= word <= 0xffffffff:
        raise ValueError('instruction outside 32 bits')
    op = word >> 28
    masks = [0, 0xffffff, 0xff00ff, 0xffffff, 0xfffffff, 0x3f, 0, 0xffff3f, 0x1ff, 0x370, 0x13f, 0x70, 0x0, 0x70]
    if op >= len(masks) or word & 0xfffffff & ~masks[op]:
        raise ValueError('illegal opcode or reserved bits')
    name = list(OPCODES)[op]
    if name == 'DRIVE':
        return Instruction(name, mask=word >> 16 & 255, direction=word >> 8 & 255, value=word & 255)
    if name == 'OD':
        return Instruction(name, mask=word >> 16 & 255, value=word & 255)
    if name == 'WAIT':
        if not word & 0xffffff:
            raise ValueError('zero wait')
        return Instruction(name, count=word & 0xffffff)
    if name == 'WAITMATCH':
        ins = Instruction(name, count=word >> 16 & 4095, mask=word >> 8 & 255, value=word & 255)
        if not ins.count or not ins.mask:
            raise ValueError('empty waitmatch')
        return ins
    if name == 'JMP':
        return Instruction(name, target=word & 63)
    if name == 'JMATCH':
        return Instruction(name, mask=word >> 16 & 255, value=word >> 8 & 255, target=word & 63)
    if name == 'LDI':
        return Instruction(name, register=word >> 8 & 1, value=word & 255)
    if name == 'SHIFT':
        return Instruction(name, register=word >> 8 & 1, msb=word >> 9 & 1, pin=word >> 4 & 7)
    if name == 'DJNZ':
        return Instruction(name, register=word >> 8 & 1, target=word & 63)
    if name in ('CAPBIT', 'CAPBOOL'):
        pin = (word >> 4) & 7
        return Instruction(name, pin=pin)
    return Instruction(name)


class ImageLoader:
    """Transport-independent stopped-only contiguous image loading contract."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.words = []
        self.length = 0
        self.valid = self.busy = False

    def cancel(self):
        self.reset()

    def begin(self, length, *, running=False):
        if running:
            raise ValueError('load while running')
        self.reset()
        if not 1 <= length <= 64:
            raise ValueError('image length')
        self.length, self.busy = length, True

    def write(self, address, word):
        if not self.busy or address != len(self.words) or address >= self.length:
            self.cancel()
            raise ValueError('noncontiguous or excessive write')
        try:
            decode(word)
        except ValueError:
            self.cancel()
            raise
        self.words.append(word)

    def commit(self):
        try:
            if not self.busy or len(self.words) != self.length:
                raise ValueError('incomplete image')
            validate([decode(w) for w in self.words])
        except ValueError:
            self.cancel()
            raise
        self.valid, self.busy = True, False

    def read(self, address):
        if not self.valid or not 0 <= address < self.length:
            raise ValueError('read outside committed image')
        return self.words[address]

    def program(self):
        if not self.valid:
            raise ValueError('no committed image')
        return [decode(w) for w in self.words]
