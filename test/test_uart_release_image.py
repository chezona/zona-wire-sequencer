"""Load the staged assembly example into the exact filled gate model."""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from assembler import assemble
from test_serial_engine import Host
from test_uart_receive_pin import load_words
from tools.engine_contract import Instruction, encode, validate


@cocotb.test()
async def uart_release_image(dut):
    image = Path(os.environ["ZONA_UART_ASSEMBLY"])
    words = assemble(image.read_text(), Instruction, validate, encode)
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.ui_in.value = 4
    dut.uio_in.value = 0
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    await Timer(80, unit="ns")
    dut.rst_n.value = 1
    await Timer(160, unit="ns")
    host = Host(dut)
    assert int(dut.uio_oe.value) == 0
    await load_words(host, words, 64)
    host.pin(3, 1)
    for _ in range(12):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        if int(dut.uo_out.value) & 2:
            break
    else:
        raise AssertionError("RUN failed to arm")

    segments = [1, 0, *((0x96 >> i) & 1 for i in range(8)), 1]
    rows = []
    for bit in (b for segment in segments for b in [segment] * 4):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        value = int(dut.uio_out.value) & 1
        direction = int(dut.uio_oe.value)
        running = bool(int(dut.uo_out.value) & 2)
        assert (value, direction, running) == (bit, 1, True)
        rows.append([value, direction])
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    assert int(dut.uo_out.value) & 6 == 4 and int(dut.uio_oe.value) == 0
    host.pin(3, 0)
    status = await host.command(5)
    assert status[-1] == 2
    evidence = Path(os.environ["ZONA_UART_TRACE"])
    evidence.write_text(json.dumps({"image_words": words, "driven_cycles": rows,
                                    "halt_reason": status[-1]}, indent=2) + "\n")
