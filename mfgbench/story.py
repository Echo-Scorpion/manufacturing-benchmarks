"""One deterministic, disposable server-side history for an independent client."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .audit import require_equal
from .jsonio import integer
from .replay import recipe
from .store import InventoryStore, project
from .view import request, message


class Story:
    def __init__(self):
        self.config = recipe()
        self.temp = TemporaryDirectory(prefix="manufacturing ")
        self.path = Path(self.temp.name) / "projection.sqlite"
        self.step = 0
        self.db = InventoryStore(self.path)
        try:
            self.db.seed(self.config["count"], self.config["seed"])
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.db:
            self.db.close()
            self.db = None
        self.temp.cleanup()

    def _page(self, generation, page=1, *, base=None):
        owner = request(generation, page, self.config["size"])
        rev, count, raw = self.db.query(page, self.config["size"])
        return message(owner, rev, count, project(raw), base=base)

    def advance(self, index):
        if self.step != integer(index, "step", 0, 9):
            raise ValueError("start a new replay or request the next step")
        command = self.config["command"]
        frame, status = None, None
        if index == 0:
            frame = self.initial = self._page(1)
        elif index == 1:
            frame = self._page(2, base=self.initial)
        elif index == 2:
            frame = self._page(3, 2)
        elif index == 3:
            self.late = self._page(4)
            frame = self.back = self._page(5)
        elif index == 4:
            require_equal(["applied", 11], list(self.db.change(*command)))
            status = "lost"
        elif index == 5:
            self.db = InventoryStore(self.path)
            require_equal(["recovered", 11], list(self.db.change(*command)))
            frame = self._page(6, base=self.back)
        elif index == 6:
            frame = self.late
        elif index == 7:
            status, revision = self.db.change("stale-18", 10, "0006", "3.000000")
            require_equal(11, revision)
        elif index == 8:
            self.db.close()
            self.db = InventoryStore(self.path)
            frame = self._page(7)
        elif index == 9:
            # No server data may cross the boundary after revocation.
            status = "denied"
        result = dict(status=status, effects=self.db.effects(), frame=frame)
        if index == 4:
            self.db.close()
            self.db = None
        self.step += 1
        return result


def transcript():
    with closing(Story()) as story:
        return [story.advance(i) for i in range(10)]
