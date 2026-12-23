import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fr_rcs_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        subjects = ('French RCS', 'France RCS', 'FR RCS', 'fr.rcs', 'French trade registration number', 'Registre du commerce')
        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for subject in ('RCS', 'trade registration number'):
            self.assertEqual(claims('We validate ' + subject), (False, False))
        self.assertEqual(claims(prose('```\nvalidate French RCS\n```\n~~~\ncheck fr.rcs\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fr.rcs\nstdnum.fr.rcs.validate(x)', 'import stdnum.fr.rcs as c\nc.is_valid(x)', 'from stdnum.fr import rcs as c\nc.validate(x)', 'from stdnum.fr.rcs import validate as v\nv(x)', 'validate_fr_rcs(x)', 'is_valid_french_rcs(x)', 'check_france_rcs(x)', 'verify_fr_rcs(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_rcs(x)', 'validate_trade_registration_number(x)', 'from stdnum.fr.rcs import validate\nvalidate = other\nvalidate(x)', 'from stdnum.fr import rcs as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.accise', 'stdnum.fr.nif', 'stdnum.fr.siren', 'stdnum.fr.siret', 'stdnum.fr.tva', 'stdnum.fr.nir', 'stdnum.pt.rcs'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_fr_rcs\nvalidate_fr_rcs(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate French RCS.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fr.rcs import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fr_rcs_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fr-rcs-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate French RCS.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fr.rcs import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fr-rcs-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check French RCS.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fr_rcs_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fr_rcs_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fr
        from stdnum.fr import rcs
        self.assertTrue({'accise', 'nif', 'nir', 'rcs', 'siren', 'siret', 'tva'}.issubset({m.name for m in pkgutil.iter_modules(stdnum.fr.__path__)}))
        for name in ('compact', 'validate', 'is_valid', 'format', 'to_siren'):
            self.assertTrue(callable(getattr(rcs, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(rcs, name), name)

    def test_valid_values(self):
        from stdnum.fr import rcs
        cases = (('RCS Nancy B 323 159 715', 'RCS Nancy B 323159715'),
                 ('RCS Nancy B323159715', 'RCS Nancy B 323159715'),
                 ('rcs nancy B 323159715', 'rcs nancy B 323159715'),
                 ('RCS NANCY A 323159715', 'RCS NANCY A 323159715'),
                 ('RCS Saint-Étienne B 323159715', 'RCS Saint-Étienne B 323159715'),
                 ('RCS Nancy B 323.159.715', 'RCS Nancy B 323159715'),
                 ('RCS\tNancy\tB\t323159715', 'RCS Nancy B 323159715'),
                 ('RCS Nancy B ３２３１５９７１５', 'RCS Nancy B 323159715'),
                 ('  RCS Nancy B 323159715\n', 'RCS Nancy B 323159715'),
                 ('RCS Paris B 000000000', 'RCS Paris B 000000000'),
                 ('RCS Lyon A 123456782', 'RCS Lyon A 123456782'),
                 ('RCS 75001 B 323159715', 'RCS 75001 B 323159715'),
                 ('RCS Nancy BB 323159715', 'RCS Nancy B B323159715'))
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(rcs.compact(value), expected)
                self.assertEqual(rcs.validate(value), expected)
                self.assertTrue(rcs.is_valid(value))
        self.assertEqual(rcs.format('RCS Nancy BB 323159715'), 'RCS Nancy B B 323 159 715')

    def test_compact_and_format(self):
        from stdnum.fr import rcs
        for value, expected in (('', ' '), ('RCS', 'RCS  '), ('RCS Nancy B', 'RCS Nancy B '), ('RCS Saint Etienne B 323159715', 'RCS Saint E tienneB323159715'), ('RCS Nancy B 323-159-715', 'RCS Nancy B 323-159-715')):
            self.assertEqual(rcs.compact(value), expected)
        for value, expected in (('rcs nancy B 323159715', 'RCS nancy B 323 159 715'), ('RCS Nancy B 323159716', 'RCS Nancy B 323 159 716')):
            self.assertEqual(rcs.format(value), expected)
        self.assertEqual(rcs.to_siren('RCS Nancy B 323159716'), '323159716')

    def test_errors(self):
        from stdnum.fr import rcs
        from stdnum.exceptions import InvalidFormat, InvalidChecksum
        bad = ('', ' ', 'RCS', 'RCS Nancy', 'RCS Nancy B', '323159715', 'RCSNancy B 323159715', 'Rcs Nancy B 323159715', 'RCS Nancy C 323159715', 'RCS Nancy b 323159715', 'RCS Nancy B 32315971', 'RCS Nancy B 3231597150', 'RCS Nancy B 323-159-715', 'RCS Nancy B 323159715 extra', 'RCS Nancy B 32315971A', 'RCS B 323159715', 'RCS Saint Etienne B 323159715')
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(InvalidFormat):
                    rcs.validate(value)
                self.assertFalse(rcs.is_valid(value))
        with self.assertRaises(InvalidChecksum):
            rcs.validate('RCS Nancy B 323159716')
        self.assertFalse(rcs.is_valid('RCS Nancy B 323159716'))
        for value in ('', 'RCS Nancy C 323159715'):
            for func in (rcs.format, rcs.to_siren):
                with self.assertRaises(InvalidFormat):
                    func(value)
