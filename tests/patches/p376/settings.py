"""1.0.376: a cluster-wide setting saved equal to this node's config.json value was dropped."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import sub
sub('80_daemon.py', [(
"""            if v == FILE_CONFIG.get(k, DEFAULTS[k]) and k not in KEPT_OFF_KEYS:
                self.store.drop_setting(k)""",
"""            # Dropped only when it is the default and no node has the setting in its own
            # config.json (1.0.376): equal to this node's file value it was dropped, "saved" was
            # said, and the other node went on with its own file's value or the default.
            if (v == DEFAULTS[k] and k not in KEPT_OFF_KEYS
                    and not any(node_file_has(self.store, n, k)
                                for n in set(self.cluster_nodes() + [node_name()]))):
                self.store.drop_setting(k)""")])
print('settings 376 ok')
