"""Each simulator directory owns one selection, independent of its NAND."""
from enum import Enum
import os
from tempfile import NamedTemporaryFile

class Chip(Enum):
    F1C100S = 32
    F1C200S = 64

    @property
    def ram(self):
        return self.value << 20

    @property
    def label(self):
        return f'{self.name}     {self.value} MiB'

    @classmethod
    def load(cls, home):
        try:
            with (home/'EPASS-chip.txt').open(encoding='utf-8-sig') as f:
                return cls[f.read(64).strip().upper()]
        except (KeyError, OSError, UnicodeError):
            return cls.F1C200S

    def save(self, home):
        # A flash or a NAND restore must not reset the host device selection.
        dest=home/'EPASS-chip.txt'
        with NamedTemporaryFile(dir=home,prefix='.chip-',delete=False) as tmp:
            try:
                tmp.write((self.name+'\n').encode('ascii'))
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp.close()
                os.replace(tmp.name,dest)
            finally:
                tmp.close()
                try:os.unlink(tmp.name)
                except FileNotFoundError:pass
