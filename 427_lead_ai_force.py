# -*- coding: utf-8 -*-
"""probe_free.yml 은 인자를 못 넘겨서 만든 강제 재실행기"""
import sys, runpy, os
sys.argv.append("--force")
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "427_lead_ai.py"), run_name="__main__")
