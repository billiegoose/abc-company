"""Capture evidence must fail closed on missing, blank or corrupted frames."""
import json
from pathlib import Path
import tempfile
import unittest

from simulation.capture import capture_metrics, verify
from simulation.vga import Frame


class CaptureEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.black = Frame(1920,1080, bytes(1920*1080*3))
        self.pattern = Frame(1920,1080, b'\xff\xff\xff'+bytes(1920*1080*3-3))
        for base, frame in ((self.root,self.pattern),(self.root/'control',self.black)):
            base.mkdir(exist_ok=True)
            for i in range(1,5):
                frame.save(base/f'frame-{i:04d}.png')
            frame.save(base/'frame.png')
            (base/'capture.json').write_text(json.dumps(dict(backend='hdl',frames=4,width=1920,height=1080,elapsed_seconds=1.0)))

    def test_pixel_difference_is_not_an_exact_text_assertion(self):
        # One white pixel satisfies the existing assertion; no text oracle.
        self.assertEqual(verify(self.root)['changed_pixels'], 1)
        self.assertEqual(capture_metrics(self.root)['blank_colors'], 1)

    def test_missing_complete_frame_is_rejected(self):
        (self.root/'frame-0002.png').unlink()
        with self.assertRaisesRegex(ValueError,'incomplete retained'):
            verify(self.root)

    def test_nonblack_control_is_rejected_even_when_uniform(self):
        white = Frame(1920,1080,b'\xff'*(1920*1080*3))
        for path in (self.root/'control').glob('*.png'):
            white.save(path)
        with self.assertRaisesRegex(ValueError,'not black'):
            verify(self.root)

    def test_blank_stimulus_is_rejected(self):
        for path in self.root.glob('*.png'):
            self.black.save(path)
        with self.assertRaisesRegex(ValueError,'no visible pattern'):
            verify(self.root)

    def test_final_export_must_be_the_fourth_frame(self):
        self.black.save(self.root/'frame.png')
        with self.assertRaisesRegex(ValueError,'fourth frame'):
            verify(self.root)

    def test_qualification_replay_rejects_changed_retained_frames(self):
        from unittest.mock import patch
        import fpgatool as tool
        import qualification as q
        from build_manifest import file_identity
        from recipes import recipe_digest
        from nix_targets import discover
        recipe = discover(Path(__file__).resolve().parents[3])[0].resolve('tests/uart-text-capture')
        proof = dict(pixels=verify(self.root), files=[file_identity(p,self.root)
                     for p in self.root.rglob('*') if p.is_file()])
        (self.root/'verification.json').write_text(json.dumps(proof))
        (self.root/'nix-execution.json').write_text('{}')
        row = dict(status='passed', proof=proof,
                   verification=file_identity(self.root/'verification.json',self.root),
                   execution=file_identity(self.root/'nix-execution.json',self.root))
        record = self.root/'qualification.json'
        record.write_text(json.dumps(dict(schema=2, attempt_id=self.root.name,
            target=recipe.id, engine='nix', finished_at='complete',
            recipe_sha256=recipe_digest(recipe), source=dict(input_sha256='test'),
            build=dict(status='not-applicable'),
            behavioral=dict(status='passed',checks={'uart-text-hdl-capture':row}))))
        with patch.object(q,'identity',return_value=dict(input_sha256='test')):
            self.assertIsNone(q.verify_qualification(tool,recipe,record)[1])
            self.black.save(self.root/'frame-0001.png')
            with self.assertRaisesRegex(q.QualificationError,'identity mismatch'):
                q.verify_qualification(tool,recipe,record)
