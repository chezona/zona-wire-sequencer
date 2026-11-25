"""Exercise program readback over the pins at the SRAM address boundaries."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer

from test_serial_engine import Host, save_trace
from tools.host_protocol import frame


@cocotb.test()
async def program_read_boundaries(dut):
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
    reads = []

    async def read(address, expected, phase=3, *, bad_crc=False):
        host.phase = phase
        request = bytearray(frame(4, bytes([address])))
        if bad_crc:
            request[2] ^= 1
        response = await host.transfer(request)
        observed = int.from_bytes(response[-4:], "big")
        assert observed == expected, (address, observed, expected, bad_crc)
        reads.append(dict(address=address, word=observed, phase=phase, bad_crc=bad_crc))

    async def write_image(words):
        await host.command(1, bytes([len(words)]))
        for address, word in enumerate(words):
            await host.command(2, bytes([address]) + word.to_bytes(4, "little"))

    # Each address has a distinct legal WAIT word, using several data bytes.
    words = [0x30000000 | (1 + address * 0x3817) for address in range(64)]
    await read(63, 0)
    await write_image(words)
    await read(63, 0)
    await host.command(3)
    assert int(dut.uo_out.value) & 0x18 == 0x10, "full image commit failed"
    # The stride visits all 64 addresses. Vary the phase within one core cycle.
    for step in range(64):
        address = (63 + 17 * step) % 64
        await read(address, words[address], phase=step % 20)
    await read(63, 0, bad_crc=True)
    assert int(dut.uo_out.value) & 0x18 == 0x18, "CRC fault lost the active image"
    await read(0, words[0])
    await read(64, 0)
    await read(255, 0)
    await read(63, words[63])

    short_image = [0x30123456]
    await write_image(short_image)
    await read(0, 0)
    await host.command(3)
    assert int(dut.uo_out.value) & 0x18 == 0x10, "short image commit failed"
    await read(0, short_image[0])
    await read(1, 0)
    await read(63, 0)
    save_trace("program-read-boundaries", {"full_image_words": 64, "reads": reads})
