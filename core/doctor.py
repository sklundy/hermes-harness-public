# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
"""Read-only platform capability report. No provider requests or installations."""
import json,os,sys
print(json.dumps({"python":sys.version.split()[0],"platform":sys.platform,"posix_process":os.name=="posix","posix_file_pin":hasattr(os,"O_NOFOLLOW") and hasattr(os,"O_DIRECTORY"),"native_dispatch_enabled":False},indent=2))
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
