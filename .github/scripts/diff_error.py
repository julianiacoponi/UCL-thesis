#!/usr/bin/env python3
"""Pull the error that stopped a failed latexdiff compile out of its log.

Usage: diff_error.py main-diff.log > latexdiff-error.txt

LuaLaTeX run with -interaction=nonstopmode recovers from most errors (latexdiff
markup inside tables produces many harmless 'Misplaced \\noalign' ones), so the
error worth reporting is the one that ended the run: the last '!' message
before 'Emergency stop' / 'Fatal error', together with any 'Runaway argument?'
lines just above it, which show the text that was being read. A typical case is
an unbalanced brace in the BASE revision: latexdiff wraps the deleted text in
\\DIFdel{...}, the stray brace leaves that argument open, and the run ends with
'File ended while scanning use of \\DIFdel'.
"""
import sys

lines = open(sys.argv[1], encoding='utf-8', errors='replace').read().splitlines()
stop = next((i for i, l in enumerate(lines) if 'Emergency stop' in l or 'Fatal error occurred' in l), None)
if stop is None:
    # No fatal stop in the log: report the first error instead.
    stop = next((i + 1 for i, l in enumerate(lines) if l.startswith('!')), None)
if stop is None:
    sys.exit(0)

# last '!' line before the stop that is not the stop message itself
bang = max((i for i in range(stop) if lines[i].startswith('!') and 'Emergency stop' not in lines[i]),
           default=stop)
start = bang
while start > 0 and start > bang - 4 and lines[start - 1].strip():
    start -= 1  # include 'Runaway argument?' and the argument it shows
print('\n'.join(lines[start:min(len(lines), bang + 8)]).rstrip())
