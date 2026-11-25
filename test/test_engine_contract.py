"""Independent protocol/deadline checks of the proposed software contract.

No RTL, upstream build, solver or physical timing claim follows from this suite.
"""
import unittest
from tools.engine_contract import Instruction as I, execute, uart_program, validate


def check_uart(trace, payload, bit_cycles):
    # Derive required levels from 8N1 framing, without decoding engine opcodes.
    expected = [1]
    for byte in payload:
        bits = [0] + [(byte >> bit) & 1 for bit in range(8)] + [1]
        expected.extend(level for level in bits for _ in range(bit_cycles))
    if len(trace) != len(expected) + 1:
        raise AssertionError('trace length/completeness')
    for cycle, (row, level) in enumerate(zip(trace, expected)):
        if row.cycle != cycle or row.status != 'RUNNING':
            raise AssertionError('missing/reordered/running observation')
        if row.oe != 1 or row.data != level:
            raise AssertionError(f'pin/OE mismatch at {cycle}')
    last = trace[-1]
    if last.cycle != len(expected) or last.status != 'HALT' or last.oe != 0:
        raise AssertionError('terminal observation/release')


class ContractExperiments(unittest.TestCase):
    def test_uart_two_images_and_short_periods(self):
        for payload, period in [([0x55, 0xa3], 16), ([0, 255], 23), ([0x55], 1), ([0xa3], 2)]:
            with self.subTest(payload=payload, period=period):
                check_uart(execute(uart_program(payload, period)), payload, period)

    def test_uart_checker_rejects_wait_shift_wrong_oe_loss_and_data(self):
        payload, period = [0x55, 0xa3], 16
        program = uart_program(payload, period)
        for trace in [execute(program, wait_extra=1), execute(program, force_oe=0),
                      execute(program)[:-1], execute(program)[1:],
                      execute(uart_program([0x54, 0xa3], period))]:
            with self.subTest(first=trace[0], length=len(trace)):
                with self.assertRaises(AssertionError):
                    check_uart(trace, payload, period)

    def test_event_before_at_after_deadline_and_no_event(self):
        # WAITMATCH starts at edge 1; N=4 permits observations 1,2,3,4.
        # Its successor drives at the next edge after a successful observation.
        program = [I('DRIVE', mask=1, value=0, direction=1),
                   I('WAITMATCH', mask=2, value=2, count=4),
                   I('DRIVE', mask=1, value=1, direction=1), I('HALT')]
        for event in [0, 1, 2, 3, 4, 5, None]:
            # Isolated pulses: edge 0 is before arming and must not be latched.
            inputs = [2 if edge == event else 0 for edge in range(9)]
            rows = execute(program, inputs)
            if event in [1, 2, 3, 4]:
                self.assertEqual(rows[-1].status, 'HALT')
                changed = [r.cycle for r in rows if r.oe == 1 and r.data == 1]
                self.assertEqual(changed[0], event + 1)
            else:
                self.assertEqual(rows[-1].status, 'TIMEOUT')
                self.assertEqual(rows[-1].cycle, 4)
            self.assertEqual(rows[-1].oe, 0)

    def test_abort_dominates_event_and_deadline_at_all_wait_phases(self):
        program = [I('DRIVE', mask=1, direction=1), I('WAITMATCH', mask=2, value=2, count=4), I('HALT')]
        for edge in range(5):
            inputs = [2 if n == edge else 0 for n in range(8)]
            rows = execute(program, inputs, abort_cycles=[edge])
            self.assertEqual((rows[-1].cycle, rows[-1].status, rows[-1].oe), (edge, 'ABORT', 0))

    def test_open_drain_stretch_primitive_and_stuck_peer(self):
        # SCL=pin0 is released while SDA=pin1 stays driven low.
        # This is a stretch primitive, not an entire I2C transaction.
        program = [I('OD', mask=3, value=3),
                   I('DRIVE', mask=3, value=1, direction=3),
                   I('WAITMATCH', mask=1, value=1, count=4),
                   I('DRIVE', mask=3, value=0, direction=3), I('HALT')]
        for released_at in [2, 3, 4, 5, 6, None]:
            samples = [int(released_at is not None and n >= released_at) for n in range(10)]
            rows = execute(program, samples)
            if released_at in [2, 3, 4, 5]:
                self.assertEqual(rows[-1].status, 'HALT')
                for row in rows[1:released_at + 1]:
                    self.assertEqual((row.data, row.oe), (0, 2))
                self.assertEqual(rows[released_at + 1].oe, 3)
            else:
                self.assertEqual((rows[-1].cycle, rows[-1].status), (5, 'TIMEOUT'))
            self.assertEqual(rows[-1].oe, 0)

    def test_budget_exact_limit_and_nonterminating_branch(self):
        rows = execute([I('DRIVE', mask=1, direction=1), I('JMP', target=1)], budget=5)
        self.assertEqual((len(rows), rows[-1].cycle, rows[-1].status, rows[-1].oe), (6, 5, 'BUDGET', 0))
        self.assertEqual(execute([I('HALT')], budget=1)[-1].status, 'HALT')
        self.assertEqual(execute([I('WAIT', count=1), I('HALT')], budget=1)[-1].status, 'BUDGET')

    def test_open_drain_can_only_drive_zero_or_release(self):
        for direction in range(4):
            for value in range(4):
                rows = execute([I('OD', mask=3, value=3), I('DRIVE', mask=3, value=value, direction=direction), I('HALT')])
                row = rows[1]
                self.assertEqual(row.data & 3, 0)
                self.assertEqual(row.oe & 3, direction & (~value & 3))
                self.assertEqual(rows[-1].oe, 0)

    def test_invalid_programs_rejected_and_fallthrough_faults(self):
        for program in [[], [I('WAIT', count=0)], [I('WAITMATCH', count=4)],
                        [I('WAITMATCH', mask=1, count=4096)], [I('JMP', target=2)],
                        [I('BOGUS')], [I('DRIVE', value=256)], [I('HALT')] * 65]:
            with self.assertRaises(ValueError):
                validate(program)
        row = execute([I('DRIVE', mask=1, direction=1)])[-1]
        self.assertEqual((row.status, row.oe), ('FETCH', 0))


if __name__ == '__main__':
    unittest.main()
