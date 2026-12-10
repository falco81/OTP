"""1.0.357 (server, PARTS): every action - done, set or looked at - written down as an event, for the SIEM.
Part A: the pages' routes in 90_api.py; part B: the other routes, the command line, the daemon; part C: the
backup and dump made from the pages say who."""
import os, runpy, sys
here = os.path.dirname(os.path.abspath(__file__))
for part in ('part_a.py', 'part_b.py', 'part_c.py'):
    sys.argv = [part, sys.argv[1] if len(sys.argv) > 1 else '']
    runpy.run_path(os.path.join(here, part), run_name='__main__')
    print('p357', part, 'ok')
