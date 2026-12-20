"""1.0.370: the band's brief of the upgrade carries why a node never began."""
import pathlib
p = pathlib.Path('/home/claude/build/parts/88_upgrade.py')
s = p.read_text()
a = "                     'ended': 0 if plan['state'] == 'running' else last, 'steps': rows}"
b = "                     'ended': 0 if plan['state'] == 'running' else last, 'steps': rows}\n                if plan.get('stuck'):\n                    v['stuck'] = plan['stuck']          # why a node never began (1.0.370)"
assert s.count(a) == 1
p.write_text(s.replace(a, b))
print('brief ok')
