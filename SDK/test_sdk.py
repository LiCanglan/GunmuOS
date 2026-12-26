import unittest, struct, zlib
from intertidal import validate

class Format(unittest.TestCase):
    def image(self, at=0):
        buf = struct.pack("<II", 4, at)
        return struct.pack("<8I", 0x31414d47,1,1,4,8,0,1,zlib.crc32(buf)) + buf

    def test_relative(self):
        validate(self.image())

    def test_invalid(self):
        b = self.image()
        for data in (b[:8],b[:-1],b+b"x",b[:-1]+b"x",self.image(4),self.image(1)):
            with self.assertRaises(ValueError):
                validate(data)
