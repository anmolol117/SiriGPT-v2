import os
import sys

# In a packaged .app there is no spawnable python — sys.executable is the app stub. The code-exec
# sandbox re-invokes this stub with SIRI_RUN_SCRIPT set so it runs the model's script and exits,
# instead of launching the GUI. (In dev, sandbox.py spawns the real interpreter directly.)
_script = os.environ.get("SIRI_RUN_SCRIPT")
if _script:
    import runpy

    sys.argv = [_script]
    runpy.run_path(_script, run_name="__main__")
    raise SystemExit(0)

from .main import main

main()
