"""Test doubles for the hardware-facing pieces."""


class FakeGameSense:
    """Records what the Display asked the OLED to do."""

    def __init__(self):
        self.calls = []

    def show(self, artist, title, quality=""):
        self.calls.append(("show", artist, title, quality))

    def clear(self):
        self.calls.append(("clear",))

    def heartbeat(self):
        self.calls.append(("heartbeat",))

    def kinds(self):
        return [c[0] for c in self.calls]

    def take(self):
        """Return and forget the calls so far."""
        out, self.calls = self.calls, []
        return out
