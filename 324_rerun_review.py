import sys, runpy
sys.argv = ["286_review.py", "--date", "2026-12-03", "--no-ai", "--report", "rv.md"]
runpy.run_path("286_review.py", run_name="__main__")
