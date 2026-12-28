"""Run each command as the owner of the mounted project, including on Linux."""
import os
from pathlib import Path
import sys

owner = Path("/workspace").stat()
if os.getuid() == 0:
    os.setgroups([])
    os.setgid(owner.st_gid)
    os.setuid(owner.st_uid)
home = Path("/cache", str(os.getuid()))
home.mkdir(mode=0o700, exist_ok=True)
os.environ["HOME"] = str(home)
os.environ["MAVEN_USER_HOME"] = str(home / ".m2")
os.environ["MAVEN_OPTS"] = f"-Duser.home={home}"
os.execvp(sys.argv[1], sys.argv[1:])
