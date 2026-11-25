"""Check that host reads leave a full-rate programmable pin trace intact."""

import hashlib

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from test_serial_engine import Host, save_trace


@cocotb.test()
async def full_rate_fetch_with_host_reads(dut):
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.ui_in.value = 4
    dut.uio_in.value = 0
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    await Timer(80, unit="ns")
    dut.rst_n.value = 1
    await Timer(160, unit="ns")
    host = Host(dut, half=80)

    # The odd step visits distinct values, and JMP preserves the final value.
    values = bytes((0x87 + 29 * i) % 256 for i in range(63))
    words = [0x10FFFF00 | value for value in values] + [0x50000000]
    waveform = values + values[-1:]
    await host.command(1, b"\x40")
    for address, word in enumerate(words):
        await host.command(2, bytes([address]) + word.to_bytes(4, "little"))
    await host.command(3)
    assert int(dut.uo_out.value) & 0x18 == 0x10
    budget = 4096
    await host.command(6, budget.to_bytes(3, "little"))

    async def check_waveform():
        for _ in range(12):
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")
            if int(dut.uo_out.value) & 2:
                break
        else:
            raise AssertionError("missing RUN transition")
        assert int(dut.uio_oe.value) == 0, "first instruction executed early"
        digest = hashlib.sha256()
        for tick in range(budget):
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")
            status = int(dut.uo_out.value) & 0x1E
            oe = int(dut.uio_oe.value)
            driven = int(dut.uio_out.value)
            assert (status, oe, driven) == (0x12, 0xFF, waveform[tick % 64]), (
                tick, status, oe, driven, waveform[tick % 64]
            )
            digest.update(bytes([driven]))
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        assert int(dut.uo_out.value) & 0x1E == 0x18, "expected budget fault"
        assert int(dut.uio_oe.value) == 0, "budget fault failed to release pins"
        return digest.hexdigest()

    checker = cocotb.start_soon(check_waveform())
    host.pin(3, 1)
    await Timer(160, unit="ns")
    host.pin(3, 0)
    reads = []
    for address, phase in zip((63, 0, 31, 1, 62, 17, 45, 6), (0, 19, 5, 12, 2, 15, 9, 18)):
        assert int(dut.uo_out.value) & 2, "engine stopped before host read"
        host.phase = phase
        response = await host.command(4, bytes([address]))
        assert int(dut.uo_out.value) & 2, "engine stopped during host read"
        word = int.from_bytes(response[-4:], "big")
        assert word == words[address], (address, word, words[address])
        reads.append({"address": address, "word": word, "phase_ns": phase})
    trace_digest = await checker
    result = await host.command(5)
    assert result[-1] == 4, "wrong terminal reason"
    save_trace("full-rate-fetch", {"core_cycles": budget, "waveform_sha256": trace_digest, "reads": reads})
