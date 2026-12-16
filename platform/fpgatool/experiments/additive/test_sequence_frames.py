from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from audit_sequence_frames import (
    FRAME_WORDS, XrayFields, configuration_delta, control_packets, read_frames, verified_frames, verify_packing, stage,
)


class FrameAuditTest(unittest.TestCase):
    def test_frames_reject_a_payload_from_another_stage(self):
        with TemporaryDirectory() as temporary:
            archived = Path(temporary) / "ab.frames"
            part = Path(temporary) / "part.yaml"
            def frame(number):
                return ".frame 0x1\n" + f"{number:08x} " + "00000000 " * (FRAME_WORDS - 1) + "\n"
            archived.write_text(frame(2))

            def decode(command, **kwargs):
                number = int(Path(command[-1]).read_bytes().decode())
                Path(command[command.index("-o") + 1]).write_text(frame(number))

            with patch("audit_sequence_frames.subprocess.run", side_effect=decode):
                self.assertEqual(verified_frames(b"2", archived, part)[1][0], 2)
                with self.assertRaisesRegex(ValueError, "Bitstream does not match archived frames"):
                    verified_frames(b"1", archived, part)

    def test_packing_rejects_matching_bitstream_and_frames_from_another_stage(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            checkpoint = b"checkpoint A"
            digest = sha256(checkpoint).hexdigest()
            original = b"old header" + struct.pack(">2I", 0xAA995566, 0x12345678)
            packed = b"new header" + original[len(b"old header"):]
            substituted = b"ABC header" + struct.pack(">2I", 0xAA995566, 0x87654321)
            (directory / "routed.dcp").write_bytes(checkpoint)
            (directory / "packing-reference.bit").write_bytes(packed)
            receipt = directory / "packing.tsv"
            receipt.write_text(f"vivado_version\t2024.2\ncheckpoint_sha256\t{digest}\n"
                               f"bitstream_sha256\t{sha256(packed).hexdigest()}\n")
            self.assertIn("packing_receipt_sha256", verify_packing(directory, digest, original))
            with self.assertRaisesRegex(ValueError, "does not match checkpoint packing reference"):
                verify_packing(directory, digest, substituted)
            # Both candidate files are from ABC. The stage must reject them
            # before consulting the inventory or decoding the matching dump.
            (directory / "output.bit").write_bytes(substituted)
            (directory / "output.frames").write_text(".frame 0x1\n" + "00000000 " * FRAME_WORDS)
            with self.assertRaisesRegex(ValueError, "does not match checkpoint packing reference"):
                stage(directory, directory / "physical.tsv", directory / "part.yaml")
            (directory / "packing-reference.bit").write_bytes(substituted)
            with self.assertRaisesRegex(ValueError, "Packing receipt does not bind"):
                verify_packing(directory, digest, substituted)
            with self.assertRaisesRegex(ValueError, "Packing receipt does not bind"):
                verify_packing(directory, sha256(b"checkpoint ABC").hexdigest(), original)

    def test_full_frame_comparison_excludes_only_ecc(self):
        old = {1: [0] * FRAME_WORDS}
        new = {1: old[1].copy()}
        new[1][50] = (1 << 12) | (1 << 13)
        new[1][51] = 1 << 12
        self.assertEqual(configuration_delta(old, new), ({(1, 50, 13), (1, 51, 12)}, 1))
        with self.assertRaisesRegex(ValueError, "coverage changed"):
            configuration_delta(old, {2: new[1]})

    def test_frame_reader_rejects_missing_words_and_duplicate_addresses(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "output.frames"
            path.write_text(".frame 0x1\n" + "00000000 " * FRAME_WORDS + "\n")
            self.assertEqual(read_frames(path), {1: [0] * FRAME_WORDS})
            with path.open("a") as stream:
                stream.write(".frame 0x1\n")
            with self.assertRaisesRegex(ValueError, "Duplicate frame"):
                read_frames(path)
            path.write_text(".frame 0x1\n00000000\n")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                read_frames(path)

    def test_control_packets_compare_registers_but_ignore_frame_data_and_crc(self):
        def stream(mask, data, crc):
            return struct.pack(">8I", 0xAA995566, 0x3000C001, mask, 0x30004000,
                               0x50000001, data, 0x30000001, crc)

        reference = control_packets(stream(1, 2, 3))
        self.assertEqual(control_packets(stream(1, 9, 4)), reference)
        self.assertNotEqual(control_packets(stream(0, 2, 3)), reference)
        with self.assertRaisesRegex(ValueError, "Truncated"):
            control_packets(stream(1, 2, 3)[:-4])

    def test_pip_mask_preserves_required_zero_and_set_bits(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "fabric").mkdir()
            (root / "fabric/tilegrid.json").write_text(json.dumps({
                "T_X0Y0": {"type": "T", "sites": {}, "bits": {
                    "CLB_IO_CLK": {"baseaddr": "0x100", "frames": 2, "offset": 4, "words": 2},
                }},
            }))
            (root / "segbits_t.db").write_text("T.OUT.IN 00_03 !01_34\n")
            (root / "ppips_t.db").write_text("T.FIXED.IN always\nT.DEFAULT.IN default\nT.OUT.VCC default\n")
            db = XrayFields(root, "fabric")
            frames = {256: [0] * FRAME_WORDS, 257: [0] * FRAME_WORDS}
            frames[256][4] = 1 << 3
            self.assertEqual(db.pip("T_X0Y0/T.IN->>OUT", frames),
                             ("mapped", {(256, 4, 3): 1, (257, 5, 2): 0}))
            self.assertEqual(db.pip("T_X0Y0/T.IN->FIXED", frames), ("fixed", {}))
            self.assertEqual(db.pip("T_X0Y0/T.IN->DEFAULT", frames), ("unresolved", {}))
            self.assertEqual(db.pip("T_X0Y0/T.VCC->OUT", frames), ("unresolved", {}))
            frames[257][5] = 1 << 2
            self.assertEqual(db.pip("T_X0Y0/T.IN->>OUT", frames), ("unresolved", {}))
            self.assertEqual(db.pip("T_X0Y0/T.VCC->OUT", frames),
                             ("modeled_default", {(256, 4, 3): 1, (257, 5, 2): 1}))
