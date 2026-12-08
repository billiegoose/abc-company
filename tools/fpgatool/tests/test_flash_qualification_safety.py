import unittest
from flash_qualification import audit_scratch, verify_write_cycle, FLASH_SIZE, SCRATCH_START, INDEX_START
from programming.mini_filesystem import HEADER_MAGIC, INDEX_HEADER_BYTES, encode_entry
from qualification_checks import QualificationError


class ScratchSafetyTests(unittest.TestCase):
    def test_requires_two_complete_identical_dumps(self):
        original=b'\xff'*FLASH_SIZE
        self.assertEqual(audit_scratch(original,original)['extents'],[])
        for changed in (original[:-1],b'\x00'+original[1:]):
            with self.assertRaises(QualificationError): audit_scratch(original,changed)

    def test_rejects_ambiguous_index(self):
        original=bytearray(b'\xff'*FLASH_SIZE)
        original[INDEX_START:INDEX_START+len(HEADER_MAGIC)]=HEADER_MAGIC
        original[INDEX_START+INDEX_HEADER_BYTES]=0
        with self.assertRaises(QualificationError): audit_scratch(bytes(original),bytes(original))

    def test_full_restoration_and_exact_write(self):
        original=b'\x00'*FLASH_SIZE
        record=bytes.fromhex('a51234d9')
        written=original[:SCRATCH_START]+record+b'\xff'*(FLASH_SIZE-SCRATCH_START-4)
        verify_write_cycle(original,written,original,record)
        with self.assertRaises(QualificationError): verify_write_cycle(original,b'\xff'+written[1:],original,record)
        with self.assertRaises(QualificationError): verify_write_cycle(original,written,written,record)
