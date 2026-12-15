"""Exercise CLI interpretation off-camera."""
import contextlib
import io
import sys
import unittest
from unittest.mock import patch

import c2


class Preset(unittest.TestCase):
    def arguments(self, flags):
        with patch.object(sys,'argv',['c2.py','b','--dry',*flags]), \
                patch.object(c2.lc,'WpdCamera',side_effect=AssertionError('No USB')), \
                patch.object(c2,'geometry',wraps=c2.geometry) as geometry, \
                contextlib.redirect_stdout(io.StringIO()) as text, \
                contextlib.redirect_stderr(io.StringIO()):
            c2.main()
            return text.getvalue(),geometry.call_args.args

    def test_recipe(self):
        actual=self.arguments(['--preset','s194-25p'])
        self.assertEqual(actual,self.arguments('--ref1 0xf236b000 --d0a0 1 --start 26 --ch 2624 --pyr 660 --impy 4 --adjacent-stop'.split()))
        self.assertEqual(actual[1],(2624,2576,4))
        self.assertEqual(self.arguments(['--preset','verified-tall'])[1],(2640,2576,None))

    def test_overrides_rejected(self):
        for flags in ('--class','--ring 41','--ref1 0xb2c3e000','--pyr 666',
                      '--d0a0 2','--impy 14','--offy 4','--ch 2640'):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                self.arguments(['--preset','s194-25p',*flags.split()])
