from pathlib import Path
import os,sys
root=Path(__file__).resolve().parents[1];os.chdir(root);sys.path.insert(0,str(root))
from matlab_agent.startup import launch
raise SystemExit(launch())
