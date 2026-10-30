#!/usr/bin/env bash
# Checks that the tools you need are installed. Safe to run any time.
source "$(dirname "$0")/lib.sh"
missing=0
for tool in gcloud bq python3 node npm; do
  if command -v "$tool" >/dev/null 2>&1; then ok "$tool found"; else echo "    ✗ $tool missing"; missing=1; fi
done
python3 -c 'import sys; assert sys.version_info >= (3, 11)' && ok "Python 3.11+" || { echo "    ✗ need Python 3.11+"; missing=1; }
gcloud config get-value account 2>/dev/null | grep -q @ && ok "gcloud logged in as $(gcloud config get-value account 2>/dev/null)" || { echo "    ✗ run: gcloud auth login"; missing=1; }
[[ "$missing" == 0 ]] && echo -e "\nAll good." || { echo -e "\nInstall the missing pieces, then run this again."; exit 1; }
