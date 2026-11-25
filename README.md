# Zona Wire Sequencer

Zona runs host-loaded pin programs on an 8×4 Tiny Tapeout IHP CMOS5L tile.
Its 64-word dual-port SRAM holds 32-bit instructions. One port supplies
instruction fetches while the serial host can read committed words through
the other port. A cycle counter bounds execution. Capture instructions pack
received bits into host-readable results. [Pins, wire frames and ISA](docs/info.md)

## Firmware and verification

The hardware expects a reset followed by a CRC-protected serial upload and
a RUN edge. Assemble the UART example from the repository root to reproduce
the binary used in its bundled host transaction vector.

```sh
python3 -B firmware/assemble_zona.py firmware/uart_tx_96.asm > uart.bin
```

With the tile selected, pulse `rst_n` low. Send each hex line in
[`firmware/uart_tx_96.frames`](firmware/uart_tx_96.frames) as a separate
transfer on the host pins using SPI mode 0, MSB first. Keep SCLK low when
asserting CS and hold CS low throughout the transfer. The portable bench
uses at least four core cycles per SCLK half-period and for CS setup and
hold. Bring CS high between transfers. Once `uo[4]` reports a committed
image and `uo[3]` is clear, raise `ui[3]` from low to high to start the program.

- `uart_tx_96.asm` sends an 8N1 frame on pin 0.
- `uart_rx_434.asm` receives an 8N1 frame on pin 0 with 434 core cycles
  per bit. After clean HALT, read RESULT slot 0 and reverse its bit order.
- `spi_tx_a5.asm` sends a mode 0 SPI byte using SCK on pin 0, MOSI on
  pin 1, MISO on pin 2, and active-low CS on pin 3.
- `i2c_write_52_1237.asm` sends two data bytes to address 0x52.
  Attach pull-ups to SCL on pin 0 and SDA on pin 1.

Each example has a matching `.frames` file with its BEGIN, WRITE, COMMIT
and BUDGET transactions. `tools.host_protocol.frame` builds individual
transactions. For example, this prints the request and reply-clock bytes
for RESULT slot 0, including the CRC and the two trailing dummy bytes.

```sh
python3 -B -c 'from tools.host_protocol import frame; print(frame(7, bytes([0])).hex())'
```

The assembler accepts all documented capture mnemonics. The testbench
drives the serial host interface,
checks readback and verifies wire behavior after upload. Run `make` from
`test/` with Icarus and the packages in `test/requirements.txt`. The Tiny
Tapeout gate action uses the same test modules and supplies the routed
netlist and PDK cell models.

## Provenance

This tree uses Tiny Tapeout's Apache-2.0 Verilog template at
`1b6c4c79c9f29510ba8bfe4a61c7dfcc9f202063`. The Zona design follows the
project-owned I119 path. Earlier development examined public competition
entries including Tempo. The earlier experimental release at `448d0d6`
and its results are historical. The current file inventory records the
origins of Zona's RTL, firmware and testbenches. AI assistants helped with
bounded implementation, checks and review. Raw tool outputs support the
stated verification results.

The two behavioral sources in `test/models/` retain the IHP PDK Authors'
copyright and Apache-2.0 headers. They are verbatim copies from Ciel PDK
pin `89d42ee6d2fd9b50b86a1aada6fee6673c3e6008`. The physical macro views
come from the installed PDK. See [LICENSE](LICENSE).

This source candidate includes the eleven-gap SRAM power-grid hook. The
separate filled-reference DEF repair passed strict local LVS and the pinned
local Tiny Tapeout precheck. The source hook still needs a native rebuild.
SRAM electrical closure and hosted Tiny Tapeout acceptance remain pending.
