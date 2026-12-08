import os

# Tests must be deterministic and independent of any private resume in
# config/resumes/local/. Use the synthetic FDE fixture instead.
os.environ.setdefault("JOBHUNTER_RESUME", "test_fde")
