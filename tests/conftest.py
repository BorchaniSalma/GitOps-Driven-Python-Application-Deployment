import os
import sys

# Make app/main.py importable as "main" (the container runs it from /app).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
