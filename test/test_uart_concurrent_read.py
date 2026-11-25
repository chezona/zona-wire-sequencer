"""Verify the host can read program words during pin-level UART receive."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer

from test_serial_engine import Host, save_trace
from test_uart_receive_pin import load_words, observe_input_only, receiver_image
from tools.host_protocol import crc8


async def incoming_frame(dut, payload, period):
    await Timer(7, unit="ns")
    for level in [0, *((payload >> i) & 1 for i in range(8)), 1]:
        dut.uio_in.value = level
        await Timer(period, unit="ns")


@cocotb.test()
async def uart_receive_with_host_program_reads(dut):
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.ui_in.value = 4
    dut.uio_in.value = 1
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    await Timer(80, unit="ns")
    dut.rst_n.value = 1
    await Timer(160, unit="ns")
    host = Host(dut, phase=9)
    words = receiver_image(434)
    await load_words(host, words, budget=14 * 434)

    stop = [False]
    observer = cocotb.start_soon(observe_input_only(dut, stop))
    host.pin(3, 1)
    await Timer(160, unit="ns")
    host.pin(3, 0)
    payload = 0x73
    peer = cocotb.start_soon(incoming_frame(dut, payload, 8681))
    reads = []
    for address in (0, 5, 18, len(words) - 1):
        assert int(dut.uo_out.value) & 2, "engine must run before host read"
        response = await host.command(4, bytes([address]))
        assert int(dut.uo_out.value) & 2, "engine must run after host read"
        observed = int.from_bytes(response[-4:], "big")
        assert observed == words[address], (address, observed)
        reads.append({"address": address, "word": observed})
    await peer
    await Timer(160, unit="ns")
    stop[0] = True
    observed_cycles = await observer
    assert int(dut.uo_out.value) & 30 == 20

    request = bytes([7, 0])
    response = await host.transfer(request + bytes([crc8(request), 0, 0]))
    status, received = response[-2:]
    assert status & 128
    assert int(f"{received:08b}"[::-1], 2) == payload
    save_trace("UART-RX-host-read", {"reads": reads, "payload": payload, "cycles": observed_cycles})
    dut._log.info("PASS UART RX with four concurrent host instruction readbacks")
