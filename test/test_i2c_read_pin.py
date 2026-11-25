"""Check one-byte I2C reads using the sequencer and the CRC serial host."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from test_serial_engine import Host, save_trace, start_collect
from test_uart_receive_pin import load_words
from tools.engine_contract import Instruction, encode
from tools.host_protocol import crc8


def i2c_read_image(address, half_period, timeout):
    def drive(value, mask=3):
        return encode(Instruction("DRIVE", mask=mask, direction=mask, value=value))

    def wait(count):
        return encode(Instruction("WAIT", count=count))

    clock_high = [drive(1, 1), encode(Instruction("WAITMATCH", count=timeout, mask=1, value=1))]
    code = [
        encode(Instruction("OD", mask=3, value=3)),
        drive(3),
        encode(Instruction("WAITMATCH", count=timeout, mask=3, value=3)),
        drive(0, 2),  # START with SCL released.
        wait(half_period - 1),
        encode(Instruction("LDI", value=(address << 1) | 1)),
        encode(Instruction("LDI", register=1, value=8)),
    ]
    send_bit = len(code)
    code.extend([
        drive(0, 1),
        encode(Instruction("SHIFT", pin=1, msb=1)),
        wait(half_period - 2),
        *clock_high,
        wait(half_period - 2),
        encode(Instruction("DJNZ", register=1, target=send_bit)),
        drive(2),  # Low clock, released SDA for the target's ACK.
        wait(half_period - 1),
        *clock_high,
        wait(half_period - 3),
        (13 << 28) | (1 << 4),  # Capture the address ACK and update sampled pins.
    ])
    nack_branch = len(code)
    code.append(0)
    code.append(encode(Instruction("LDI", register=1, value=8)))
    read_bit = len(code)
    code.extend([
        drive(2),
        wait(half_period - 1),
        *clock_high,
        wait(half_period // 2),
        (11 << 28) | (1 << 4),  # Capture the resolved SDA bit, MSB first.
        wait(half_period - half_period // 2 - 3),
        encode(Instruction("DJNZ", register=1, target=read_bit)),
        drive(2),  # Keep SDA released for the controller's ninth-clock NACK.
        wait(half_period - 1),
        *clock_high,
        wait(half_period - 2),
        12 << 28,
    ])
    code[nack_branch] = encode(Instruction("JMATCH", mask=2, value=2, target=len(code)))
    code.extend([drive(0), wait(half_period - 1), *clock_high, wait(half_period - 2), drive(2, 2), 0])
    assert len(code) <= 64
    return code


async def target_and_trace(dut, stop, address, payload, accept, stretch, stuck_after):
    """Respond solely to resolved bus edges and record the electrical intent."""
    old_scl = old_sda = 1
    old_drive = 0
    peer_sda_low = False
    hold = 0
    stuck = False
    active = False
    bits, boundaries, stretch_events = [], [], []
    while not stop[0]:
        await RisingEdge(dut.clk)
        await Timer(2, unit="ns")
        drive = int(dut.uio_oe.value)
        assert not drive & ~3, "controller drove an unrelated pin"
        assert not drive & int(dut.uio_out.value), "controller drove high on the wired bus"
        controller_scl_low = bool(drive & 1)
        if active and old_drive and not controller_scl_low:
            if stretch:
                hold = stretch
                stretch_events.append(len(bits))
            if len(bits) == stuck_after:
                stuck = True
        peer_scl_low = hold > 0 or stuck
        hold = max(0, hold - 1)
        scl = int(not (controller_scl_low or peer_scl_low))
        if active and old_scl and not scl:
            addressed = bits[:8] == [(address << 1 | 1) >> shift & 1 for shift in range(7, -1, -1)]
            upcoming = len(bits)
            peer_sda_low = accept and addressed and (
                upcoming == 8 or (9 <= upcoming < 17 and not (payload >> (16 - upcoming) & 1))
            )
        sda = int(not (drive & 2 or peer_sda_low))
        if old_scl and scl and old_sda != sda:
            boundaries.append("STOP" if sda else "START")
            active = not sda
        if active and not old_scl and scl:
            if 8 <= len(bits) < (18 if accept else 9):
                assert not drive & 2, "controller held SDA during a target bit or NACK"
            bits.append(sda)
        dut.uio_in.value = scl | (sda << 1)
        old_scl, old_sda, old_drive = scl, sda, controller_scl_low
    return bits, boundaries, stretch_events


async def read_slot(host, slot):
    request = bytes([7, slot])
    response = await host.transfer(request + bytes([crc8(request), 0, 0]))
    return bool(response[-2] & 128), response[-1]


@cocotb.test()
async def i2c_read_loaded_over_host(dut):
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.ui_in.value = 4
    dut.uio_in.value = 3
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    await Timer(80, unit="ns")
    dut.rst_n.value = 1
    await Timer(160, unit="ns")
    host = Host(dut, phase=11)
    for address, payload, half, ack, stretch, stuck_after in (
        (0x42, 0x96, 12, True, 0, None),
        (0x2C, 0x00, 250, True, 16, None),
        (0x42, 0xD3, 12, False, 0, None),
        (0x42, 0xD3, 12, True, 0, 12),
    ):
        dut.uio_in.value = 3
        timeout = max(80, 3 * half)
        image = i2c_read_image(address, half, timeout)
        budget = 48 * half + timeout
        await load_words(host, image, budget)
        stop = [False]
        task = cocotb.start_soon(target_and_trace(dut, stop, address, payload, ack, stretch, stuck_after))
        rows = await start_collect(host, budget=budget)
        stop[0] = True
        bits, boundaries, stretches = await task
        addr_bits = [(address << 1 | 1) >> shift & 1 for shift in range(7, -1, -1)]
        assert bits[:9] == [*addr_bits, int(not ack)], (address, bits)
        slots = [await read_slot(host, slot) for slot in range(3)]
        assert await read_slot(host, 3) == (False, 0)
        if stuck_after is None:
            expected = [*addr_bits, int(not ack)]
            if ack:
                expected.extend([(payload >> bit) & 1 for bit in range(7, -1, -1)] + [1])
            assert bits == [*expected, 0], (address, bits, expected)
            assert boundaries == ["START", "STOP"], boundaries
            assert rows[-1][3] & 12 == 4, "expected a clean HALT"
            assert slots == [(True, int(not ack)), (ack, payload if ack else 0), (False, 0)]
        else:
            assert len(bits) == stuck_after and boundaries == ["START"]
            assert rows[-1][3] & 12 == 8, "expected timeout fault"
            assert (await host.command(5))[-1] == 6
            assert slots == [(False, 0)] * 3, "timeout left a published result"
        assert len(stretches) == (19 if stretch else 0)
        save_trace("I2C-read", {"address": address, "payload": payload, "word_count": len(image),
                               "address_ack": ack, "stretch_cycles": stretch, "stuck_after": stuck_after,
                               "bits": bits, "boundaries": boundaries, "stretched_edges": stretches, "slots": slots})
    dut._log.info("PASS I2C read: two payloads, address NACK, stretching and cleared results after timeout")
