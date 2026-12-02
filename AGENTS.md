# AGENTS.md

Instructions for coding agents working in this repository.

- `README.md`, `README.es.md`, `llms.txt`, `CHANGELOG.md`, `post_x*.txt` and everything in `data/` are **generated** by `python3 gh500.py`. Never edit them by hand.
- The daily GitHub Action (`.github/workflows/daily.yml`, 03:17 UTC) runs the tests, runs `gh500.py` and commits the snapshot. Do not change the schedule or the data format without a PR that explains why.
- Repos are identified by numeric GitHub id, so a rename is not an exit plus an entry. Keep it that way.
- No invented numbers: every figure comes from the GitHub API.
- Work on a branch and open a PR. Never push to `main` by hand (the daily Action is the only exception).
- Run `python3 -m unittest discover -s tests -v` before every PR. Tests use no network.
