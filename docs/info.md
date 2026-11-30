# Zona Wire Sequencer interface

Zona Wire Sequencer is the local release name for the independent rebuild.
An external host uploads a program of up to 64 32-bit words after reset.
The program executes against eight digital pins. The SRAM variant provides
a separate host read port so the host can inspect the program during a run.
The target is 8×4 IHP CMOS5L at 50 MHz. The local reference met setup and
hold at this target. See the [verification status](../README.md#verification-status).

## Pins and host transactions

| Pins | Purpose |
|---|---|
| `ui[0:2]` | Host SCLK, MOSI and active-low CS, in that order |
| `ui[3]`, `ui[4]` | RUN rising edge and ABORT level |
| `ui[7:5]` | Reserved |
| `uo[0]` | Host MISO |
| `uo[5:1]` | Loading, image valid, fault, HALT and running, in descending order |
| `uo[7:6]` | Zero |
| `uio[7:0]` | Programmable digital pins |

Use SPI mode 0, most significant bit first within each byte. Keep SCLK low
when asserting CS. The portable regression used a minimum of four core
clocks per host half-period and for CS setup and hold. Host and protocol
inputs pass through two synchronizer stages. Reset and tile disable gate
the protocol output enables. Assert a fresh RUN edge after loading.

Each request contains a command byte, the listed payload, and a CRC-8 byte.
The CRC covers command and payload, with polynomial `0x07`, initial zero,
no reflection, and final XOR zero. `123456789` yields `0xF4`. Transmit one
dummy byte for each expected response byte after the request CRC.

| Command | Payload | Response |
|---|---|---|
| `0x01` BEGIN | Word count 1–64 | None |
| `0x02` WRITE | Address and a 32-bit little-endian word | None |
| `0x03` COMMIT | Empty | None |
| `0x04` READ | Word address 0–63 | Word, big-endian |
| `0x05` STATUS | Empty | Status byte, reason byte |
| `0x06` BUDGET | Positive 24-bit count, little-endian | None |
| `0x07` RESULT | Byte slot 0–2 | Status byte, result byte |

BEGIN invalidates the current image and WRITE must fill contiguous addresses
from zero. COMMIT requires exactly the declared word count. Mutating frames
are acted on after a valid CRC and exact length at CS release. READ sends
zero outside the committed image. RESULT sends a valid byte only after clean
HALT and only for a populated slot with no capture error. STATUS and RESULT
sample state at request CRC acceptance. Their low status bits match the pin
status, with bit 0 zero. Serial status bit 3 also reports capture errors.
RESULT status bit 7 indicates a valid byte. Read results before starting a
new run, which clears the capture state.

Reason codes are 0 idle, 1 running, 2 HALT, 3 ABORT, 4 budget exhausted,
5 invalid fetch, 6 wait timeout, 7 rejected RUN and 8 disabled. The same
engine ticks drive both instruction timing and the run budget. The first
instruction executes one core edge after accepted RUN. A budget of N permits
N instruction or wait cycles. ABORT wins over the next instruction.

## Instruction words

Opcode occupies bits `[31:28]`. All unused operand bits are zero. Branch
targets are word addresses within the uploaded image. `R` selects scratch
register 0 or 1. `P` selects a `uio` pin from 0 through 7.

| Opcode | Operands | Action |
|---|---|---|
| `0` HALT | None | Stop and release the driven pins |
| `1` DRIVE | mask `[23:16]`, direction `[15:8]`, value `[7:0]` | Update output direction and value at masked pins |
| `2` OD | mask `[23:16]`, value `[7:0]` | Update open-drain mode at masked pins |
| `3` WAIT | count `[23:0]`, positive | Remain on the instruction for the specified number of core cycles |
| `4` WAITMATCH | count `[27:16]`, mask `[15:8]`, value `[7:0]` | Advance on a live input match, or time out after the specified observations. Count and mask must be nonzero |
| `5` JMP | target `[5:0]` | Jump to the target |
| `6` SAMPLE | None | Save the synchronized inputs |
| `7` JMATCH | mask `[23:16]`, value `[15:8]`, target `[5:0]` | Jump on a masked match of the saved inputs |
| `8` LDI | R `[8]`, value `[7:0]` | Load a scratch register |
| `9` SHIFT | MSB-first flag `[9]`, R `[8]`, P `[6:4]` | Drive the selected end bit of R onto P and shift R toward that end |
| `A` DJNZ | R `[8]`, target `[5:0]` | Decrement R modulo 256 and jump if the new value is nonzero |
| `B` CAPBIT | P `[6:4]` | Save the input sample and shift P into the capture byte, first bit becoming the MSB |
| `C` PUBLISH | None | Publish exactly eight captured bits to the next result slot and clear the bit accumulator |
| `D` CAPBOOL | P `[6:4]` | With an empty bit accumulator, save the input sample and publish P as byte value 0 or 1 |

There are three result slots. Overcapture, a premature PUBLISH, CAPBOOL
with a partial byte, or publishing past the third slot sets the capture
error. CAPBIT and CAPBOOL both update the saved input snapshot. UART sends
payload bits least significant first, so the current receiver fixture
reverses the captured byte at the host. I²C reads shift the first data bit
into the MSB as sent on the wire. Open-drain output data stays low, with
output enable controlling whether the pin is driven or released.

The mapped core has accepted and read back all 17 legal words for CAPBIT,
PUBLISH and CAPBOOL and rejected 80 directed invalid encodings. The serial
host path, complete release assembler and routed timing have separate gates.
