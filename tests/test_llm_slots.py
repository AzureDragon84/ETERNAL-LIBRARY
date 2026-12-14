import threading
import unittest

from lncrawl.exceptions import AbortedException
from lncrawl.services.llm.slots import RequestSlots


class RequestSlotTests(unittest.TestCase):
    def test_capacity_holds_extra_requests(self) -> None:
        slots = RequestSlots()
        slots.acquire(2, "translate")
        slots.acquire(2, "summary")
        started = threading.Event()

        def third() -> None:
            slots.acquire(2, "translate")
            started.set()
            slots.release("translate")

        worker = threading.Thread(target=third, daemon=True)
        worker.start()
        try:
            self.assertFalse(started.wait(0.3))
            snapshot = slots.snapshot()
            self.assertEqual(snapshot["in_flight"], 2)
            self.assertEqual(snapshot["waiting"], 1)

            slots.release("translate")
            self.assertTrue(started.wait(2))
        finally:
            worker.join(2)
            slots.release("summary")
            slots.release("translate")

        snapshot = slots.snapshot()
        self.assertEqual(snapshot["in_flight"], 0)
        self.assertEqual(snapshot["waiting"], 0)
        self.assertEqual(snapshot["peak"], 2)

    def test_stop_signal_ends_the_wait(self) -> None:
        slots = RequestSlots()
        slots.acquire(1, "glossary")
        signal = threading.Event()
        signal.set()
        try:
            with self.assertRaises(AbortedException):
                slots.acquire(1, "summary", signal)
        finally:
            slots.release("glossary")
        snapshot = slots.snapshot()
        self.assertEqual(snapshot["in_flight"], 0)
        self.assertEqual(snapshot["waiting"], 0)

    def test_a_larger_capacity_lets_waiters_in(self) -> None:
        slots = RequestSlots()
        slots.acquire(1, "translate")
        slots.acquire(2, "summary")
        self.assertEqual(slots.snapshot()["in_flight"], 2)
        slots.release("translate")
        slots.release("summary")
        self.assertEqual(slots.snapshot()["in_flight"], 0)


if __name__ == "__main__":
    unittest.main()
