"""Check family recognition and reject ambiguous or third-party metadata."""
import unittest

from lens_badges import classify_lens


class LensBadgeRecognition(unittest.TestCase):
    def test_recognizes_actual_family_names(self):
        examples = [
            ('FE 50mm F1.4 ZA', 'zeiss'),  # Actual local Sony photograph.
            ('Planar T* FE 50mm F1.4 ZA', 'zeiss'),
            ('Vario-Tessar T* FE 16-35mm F4 ZA OSS', 'zeiss'),
            ('FE 24-70mm F2.8 GM II', 'gm'),
            ('FE 70-200mm F2.8 GM OSS II', 'gm'),
            ('Sony FE 85mm F1.4 G Master', 'gm'),
            ('FE 200-600mm F5.6-6.3 G OSS', 'g'),
            ('FE 20-70mm F4 G', 'g'),
            ('E PZ 18-105mm F4 G OSS', 'g'),
            ('SONY SEL50F14Z', 'zeiss'),
            ('SEL2470GM2', 'gm'),
            ('SEL70200GM2', 'gm'),
            ('SEL200600G', 'g'),
            ('SELP1020G', 'g'),
            ('SEL70200G2', 'g'),
        ]
        for lens, expected in examples:
            with self.subTest(lens=lens):
                self.assertEqual(classify_lens(dict(lens=lens, make='SONY')), expected)

    def test_lens_maker_can_supply_missing_identity(self):
        for meta, expected in [
            (dict(lens='50mm F1.4 GM', lens_make='Sony Corporation'), 'gm'),
            (dict(lens='Batis 2/25', lens_make='Carl Zeiss'), 'zeiss'),
            (dict(lens='ZEISS Batis 2/25'), 'zeiss'),
            (dict(lens='fe 24-70mm f2.8 gm ii', lens_make='SONY'), 'gm'),
            (dict(lens='FE 50mm F1.4 ZA', model=''), 'zeiss'),
        ]:
            with self.subTest(metadata=meta):
                self.assertEqual(classify_lens(meta), expected)

    def test_does_not_infer_from_camera_or_substrings(self):
        for lens in ['', '65535', '50mm F1.4', '50mm F1.4 GM',
                     'FE 50mm F1.8', 'FE 24-240mm F3.5-6.3 OSS',
                     '24-70mm F2.8 DG DN', 'FE 50mm F1.4 DG DN',
                     'FE 70-200mm F4 GOSS', 'SEL50F18F',
                     'FE 50mm F1.4 ZA GM', 'FE 50mm F1.4 G GM']:
            with self.subTest(lens=lens):
                self.assertIsNone(classify_lens(dict(lens=lens, make='SONY', model='ILCE-7RM3')))

    def test_rejects_explicit_other_makers(self):
        for lens, maker in [
            ('SIGMA 24-70mm F2.8 DG DN | Art', ''),
            ('TAMRON 70-180mm F2.8 Di III VC VXD G2', ''),
            ('Samyang AF 35mm F1.4 FE G', ''),
            ('FE 200-600mm F5.6-6.3 G OSS', 'SIGMA'),
            ('FE 50mm F1.4 ZA', 'Tamron Co., Ltd.'),
            ('FE 24-70mm F2.8 GM', 'Unknown Manufacturer'),
            ('Nikon AF-S 50mm f/1.8 G', ''),
        ]:
            with self.subTest(lens=lens, maker=maker):
                self.assertIsNone(classify_lens(dict(lens=lens, lens_make=maker, make='SONY')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
