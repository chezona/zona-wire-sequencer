"""Pin-level UART receive check through the CRC serial host interface."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from test_serial_engine import Host, save_trace
from tools.engine_contract import Instruction, encode
from tools.host_protocol import crc8


def receiver_image(bit_cycles):
    """Build a diagnostic image from the instruction and UART timing contracts."""
    half = bit_cycles // 2
    ins = Instruction
    head = [
        ins("WAITMATCH", count=2 * bit_cycles, mask=1, value=0),
        ins("WAIT", count=half - 1),
        ins("SAMPLE"),
        ins("JMATCH", mask=1, value=0, target=5),
        ins("HALT"),  # A short low pulse has not framed a byte.
        ins("WAIT", count=bit_cycles - 2),
    ]
    words = [encode(op) for op in head]
    for _ in range(8):
        words.append(11 << 28)  # CAPBIT on pin 0.
        words.append(encode(ins("WAIT", count=bit_cycles - 1)))
    publish = len(words) + 3
    words.extend([
        encode(ins("SAMPLE")),
        encode(ins("JMATCH", mask=1, value=1, target=publish)),
        encode(ins("HALT")),
        12 << 28,  # PUBLISH once the stop bit has been observed high.
        encode(ins("HALT")),
    ])
    return words


async def load_words(host, words, budget):
    await host.command(1, bytes([len(words)]))
    for index, word in enumerate(words):
        await host.command(2, bytes([index]) + word.to_bytes(4, "little"))
    await host.command(3)
    assert int(host.dut.uo_out.value) & 24 == 16
    for index, word in enumerate(words):
        response = await host.command(4, bytes([index]))
        assert int.from_bytes(response[-4:], "big") == word
    await host.command(6, budget.to_bytes(3, "little"))


async def observe_input_only(dut, stop):
    cycles = 0
    while not stop[0]:
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        assert int(dut.uio_oe.value) == 0, "receiver drove a protocol pin"
        cycles += 1
    return cycles


async def drive_and_read(host, levels, durations, phase):
    dut = host.dut
    dut.uio_in.value = 1
    await Timer(160, unit="ns")
    stop = [False]
    observer = cocotb.start_soon(observe_input_only(dut, stop))
    host.pin(3, 1)
    await Timer(160, unit="ns")
    assert int(dut.uo_out.value) & 2, "firmware failed to arm"
    host.pin(3, 0)
    await Timer(phase, unit="ns")
    for level, duration in zip(levels, durations, strict=True):
        dut.uio_in.value = level
        await Timer(duration, unit="ns")
    dut.uio_in.value = 1
    await Timer(160, unit="ns")
    stop[0] = True
    cycles = await observer
    assert int(dut.uo_out.value) & 30 == 20, "expected clean HALT with image valid"

    request = bytes([7, 0])
    response = await host.transfer(request + bytes([crc8(request), 0, 0]))
    return response[-2], response[-1], cycles


@cocotb.test()
async def uart_receive_loaded_over_host(dut):
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.ui_in.value = 4
    dut.uio_in.value = 1
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    await Timer(80, unit="ns")
    dut.rst_n.value = 1
    await Timer(160, unit="ns")
    host = Host(dut, phase=7)
    cases = []
    for bit_cycles, frames in (
        (17, [(0x96, 333, 3), (0x00, 340, 11), (0xFF, 347, 17)]),
        (434, [(0x53, 8580, 7), (0x80, 8780, 13)]),
    ):
        await load_words(host, receiver_image(bit_cycles), budget=14 * bit_cycles)
        for payload, period, phase in frames:
            bits = list(reversed([int(b) for b in f"{payload:08b}"]))
            status, received, cycles = await drive_and_read(host, [0, *bits, 1], [period] * 10, phase)
            assert status & 128, "missing received result"
            # The generic result shift fills from the right. Decode UART bit order at the host.
            recovered = int(f"{received:08b}"[::-1], 2)
            assert recovered == payload, (payload, period, phase, recovered)
            cases.append({"payload": payload, "wire_bit_ns": period, "phase_ns": phase, "cycles": cycles})
        payload, period, phase = frames[0]
        bits = list(reversed([int(b) for b in f"{payload:08b}"]))
        status, received, _ = await drive_and_read(host, [0, *bits, 0], [period] * 10, phase)
        assert not status & 128 and received == 0, "bad stop published a byte"
        status, received, _ = await drive_and_read(host, [0, 1], [period // 4, period], phase)
        assert not status & 128 and received == 0, "short start pulse published a byte"
    save_trace("UART-RX", {"frames": cases, "bad_stops_rejected": 2, "short_starts_rejected": 2})
    dut._log.info("PASS UART RX: five asynchronous frames, two bad stops and two short starts")
