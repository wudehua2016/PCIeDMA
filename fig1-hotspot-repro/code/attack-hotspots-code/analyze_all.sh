#!/bin/bash
set -e
cd "$(dirname "$0")"
python3 analyze_staged.py
python3 classify_hotspots.py
python3 fpr_eval.py
python3 classify_servers.py
python3 analyze_mixed.py
python3 analyze_mixed_precision.py
python3 plot_academic_figs.py
