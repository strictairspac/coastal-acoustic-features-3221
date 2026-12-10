import tempfile
import unittest
from pathlib import Path

from app.screening.ledger import ScreeningLedger
from app.screening.store import ScreeningStore


class ScreeningCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="screening-tests-")
        self.addCleanup(temporary.cleanup)
        self.db_path = Path(temporary.name) / "screening.sqlite3"
        self.ledger = ScreeningLedger(ScreeningStore(self.db_path))

    def register(self, hall, screening_id, version, key=None):
        return self.ledger.register(
            hall, {"hall": hall, "screening_id": screening_id, "version": version},
            key or f"key-{hall}-{screening_id}")

    def complete(self, hall, screening_id, version, key=None):
        return self.ledger.complete(
            hall, {"hall": hall, "screening_id": screening_id, "version": version},
            key or f"key-done-{hall}-{screening_id}")

    def seed_version(self, version, east, west, east_done, west_done):
        for i in range(east):
            self.register("east", f"v{version}-e-{i}", version)
        for i in range(west):
            self.register("west", f"v{version}-w-{i}", version)
        for i in range(east_done):
            self.complete("east", f"v{version}-e-{i}", version)
        for i in range(west_done):
            self.complete("west", f"v{version}-w-{i}", version)
