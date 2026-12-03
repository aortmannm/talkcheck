"""The audio a session received, without holding a whole talk in RAM.

Transcription only ever reads from the last transcribed sample onwards, so RAM keeps just
that tail. Everything else is either appended to a spool file on disk (when the audio is
kept as WAV) or not needed at all. An hour of 16 kHz Int16 is 110 MiB.
"""

from pathlib import Path

import numpy as np


class PcmBuffer:
    """Int16 PCM bytes, addressed by sample position since the start of the talk.

    `spool`: file every byte is appended to; the WAV is made from it at the end.
    `keep`: the full audio must stay retrievable. With `keep` and no spool (unit tests),
    nothing is ever forgotten.
    """

    def __init__(self, spool: Path | None = None, keep: bool = True):
        self.spool, self.keep = spool, keep
        self._file = None
        self.base = 0  # byte position of ram[0]
        self.ram = bytearray()

    def __len__(self) -> int:
        """Bytes received in total."""
        return self.base + len(self.ram)

    def extend(self, data: bytes) -> None:
        if self.spool is not None:
            if self._file is None:
                self._file = open(self.spool, "ab")  # noqa: SIM115 - open for the whole talk, closed in close()
            self._file.write(data)
        self.ram.extend(data)

    def samples(self, start: int, n: int) -> np.ndarray:
        """int16 samples [start, start + n); `start` must not be forgotten yet."""
        off = start * 2 - self.base
        if off < 0:
            raise IndexError(f"sample {start} was already dropped from memory")
        return np.frombuffer(self.ram, dtype=np.int16, count=n, offset=off)

    def forget_before(self, sample: int) -> None:
        """Drop RAM before `sample` (no-op when the audio is kept and has no spool file)."""
        if self.keep and self.spool is None:
            return
        drop = sample * 2 - self.base
        if drop > 0:
            del self.ram[:drop]
            self.base += drop

    def close(self) -> Path | None:
        """Finish writing; the spool file (None without one, or if nothing came)."""
        if self._file is not None:
            self._file.close()
            self._file = None
            return self.spool
        return None

    def discard(self) -> None:
        self.close()
        if self.spool is not None:
            self.spool.unlink(missing_ok=True)
