# -*- coding: utf-8 -*-
"""주봉 추세 수집만 다시 실행(글로벌 수집 전체를 기다리지 않기 위한 래퍼). 결과: wk347.md"""
import subprocess, sys
r = subprocess.run([sys.executable, "122_weekly_trend.py", "--report", "wk347.md"])
sys.exit(r.returncode)
