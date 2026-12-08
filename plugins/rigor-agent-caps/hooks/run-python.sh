#!/bin/sh
# Find a working Python >= 3.8 and exec it with the given arguments.
# The version probe rejects the Microsoft Store alias stub and Python 2.
# -I is isolated mode, for the probe and for the hook alike: PYTHONPATH, PYTHONHOME,
# PYTHONSTARTUP and the other PYTHON* variables are ignored, and neither the directory
# of the script, the current directory nor the user's site-packages is on sys.path. A
# project cannot plant a module (json.py, sitecustomize.py) that a hook would import.
# The hooks import only the standard library.
# The interpreter is looked up from the folder of this script, not from the current
# directory, which is the project: with an empty or relative entry in PATH (".", "bin")
# a python3 planted in the project would otherwise be the one found. Only an absolute
# path is accepted, and that path is what runs. The current directory itself is left
# as it is for the hook.
here=.
case "$0" in
  */*) here=${0%/*} ;;
  *\\*) here=${0%\\*} ;;  # started by a Windows path: C:\...\run-python.sh
esac
for name in python3 python py; do
  py=$({ CDPATH= cd -- "${here:-/}" 2>/dev/null || cd /; } && command -v "$name") || continue
  case "$py" in
    /*) ;;
    *) continue ;;
  esac
  three=
  if [ "$name" = py ]; then three=-3; fi
  if "$py" $three -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' </dev/null >/dev/null 2>&1; then
    exec "$py" $three -I "$@"
  fi
done
echo "run-python.sh: no Python >= 3.8 found (tried python3, python, py -3)" >&2
exit 1
