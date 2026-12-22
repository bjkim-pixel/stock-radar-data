# -*- coding: utf-8 -*-
"""probe_free.yml 은 인자를 못 넘겨서 만든 과거 재현 실행기"""
import sys, runpy, os
sys.argv.append("--backfill")
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "426_lead_radar.py"), run_name="__main__")
