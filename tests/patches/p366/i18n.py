"""1.0.366: i18n/cs_366.py into the i18n folder and its words into make_cs.py.
  OTP_I18N=<i18n> python3 i18n.py"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
I = (os.environ.get('OTP_I18N') or '/home/claude/i18n').rstrip('/') + '/'
shutil.copyfile(os.path.join(HERE, 'cs_366.py'), I + 'cs_366.py')
p = I + 'make_cs.py'
s = open(p, encoding='utf-8').read()
# after all the others: a word otp has already keeps its Czech (the kit's Accept, Back, ...
# never change a word of another page)
a = "P.pop('{0} out', None)"
assert s.count(a) == 1 and 'cs_366' not in s
s = s.replace(a, 'from cs_366 import S366, P366\nfor _k, _v in S366.items(): S.setdefault(_k, _v)\n'
              'for _k, _v in P366.items(): P.setdefault(_k, _v)\n' + a)
open(p, 'w', encoding='utf-8').write(s)
print('i18n 366 ok')
