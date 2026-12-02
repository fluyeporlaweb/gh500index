import contextlib
import csv
import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gh500


def make_repo(repo_id, full_name, stars, **overrides):
    row = {
        "id": repo_id,
        "full_name": full_name,
        "url": "https://github.com/" + full_name,
        "stars": stars,
        "forks": 0,
        "language": "Python",
        "archived": False,
        "description": "repo " + full_name,
        "pushed_at": "2025-01-01",
        "created_at": "2025-01-01",
    }
    row.update(overrides)
    return row


class TestGh500(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def run_main(self, *args):
        old_argv = sys.argv
        sys.argv = ["gh500.py"] + list(args)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                gh500.main()
        finally:
            sys.argv = old_argv
        return out.getvalue()

    def write_input(self, repos, name="input.json"):
        path = os.path.join(self.root, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"repos": repos}, f)
        return path

    def run_day(self, date, repos):
        path = self.write_input(repos, name="input-%s.json" % date)
        return self.run_main("--root", self.root, "--from-file", path, "--n", "5", "--date", date)

    def read(self, name):
        with open(os.path.join(self.root, name), encoding="utf-8") as f:
            return f.read()

    def history_rows(self):
        with open(os.path.join(self.root, "data", "history.csv"), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def two_days(self):
        day1 = [
            make_repo(1, "owner/alpha", 1000),
            make_repo(2, "owner/beta", 900),
            make_repo(3, "owner/gamma", 800),
            make_repo(4, "owner/delta", 700),
            make_repo(5, "owner/epsilon", 600),
        ]
        day2 = [
            make_repo(1, "owner/alpha", 1100),
            make_repo(2, "owner/beta", 950),
            make_repo(3, "owner/gamma", 850),
            make_repo(4, "owner/delta", 750),
            make_repo(6, "owner/zeta", 650),
        ]
        self.run_day("2026-01-01", day1)
        self.run_day("2026-01-02", day2)

    def test_rank_sorts_by_stars_desc_then_case_insensitive_name(self):
        rows = [
            make_repo(1, "Bravo/repo", 100),
            make_repo(2, "alpha/repo", 100),
            make_repo(3, "charlie/repo", 200),
        ]
        ranked = gh500.rank(rows)
        self.assertEqual(
            [r["full_name"] for r in ranked],
            ["charlie/repo", "alpha/repo", "Bravo/repo"],
        )
        self.assertEqual([r["rank"] for r in ranked], [1, 2, 3])

    def test_diff_detects_entries_exits_moves_and_deltas(self):
        prev = gh500.rank([
            make_repo(1, "a/one", 100),
            make_repo(2, "b/two", 90),
            make_repo(3, "c/three", 80),
        ])
        cur = gh500.rank([
            make_repo(2, "b/two", 120),
            make_repo(4, "d/four", 80),
            make_repo(1, "a/one", 50),
        ])
        entries, exits, renames, moves = gh500.diff(cur, prev)

        self.assertEqual([r["id"] for r in entries], [4])
        self.assertEqual([r["id"] for r in exits], [3])
        self.assertEqual(renames, [])

        by_id = {m["id"]: m for m in moves}
        self.assertEqual(set(by_id), {1, 2})
        self.assertEqual(by_id[1]["prev_rank"], 1)
        self.assertEqual(by_id[1]["d_rank"], -2)
        self.assertEqual(by_id[1]["d_stars"], -50)
        self.assertEqual(by_id[2]["prev_rank"], 2)
        self.assertEqual(by_id[2]["d_rank"], 1)
        self.assertEqual(by_id[2]["d_stars"], 30)

    def test_diff_same_id_different_name_is_rename(self):
        prev = gh500.rank([make_repo(7, "old/name", 100)])
        cur = gh500.rank([make_repo(7, "new/name", 100)])
        entries, exits, renames, moves = gh500.diff(cur, prev)

        self.assertEqual(entries, [])
        self.assertEqual(exits, [])
        self.assertEqual(len(renames), 1)
        self.assertEqual(renames[0][0]["full_name"], "old/name")
        self.assertEqual(renames[0][1]["full_name"], "new/name")
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0]["d_rank"], 0)

    def test_clip_truncates_to_140_with_ellipsis_and_replaces_pipes(self):
        clipped = gh500.clip("x" * 300)
        self.assertEqual(len(clipped), 140)
        self.assertTrue(clipped.endswith("…"))
        self.assertEqual(gh500.clip("a|b"), "a/b")
        self.assertEqual(gh500.clip("corto"), "corto")

    def test_clip_to_table_limit(self):
        self.assertEqual(len(gh500.clip("x" * 300, gh500.TABLE_CLIP)), gh500.TABLE_CLIP)
        self.assertEqual(gh500.clip("corto", gh500.TABLE_CLIP), "corto")

    def test_end_to_end_two_days(self):
        # as fetch_top would store it: description clipped to 140 before it reaches data/
        stored_desc = gh500.clip("x" * 200, 140)
        day1 = [
            make_repo(1, "owner/alpha", 1000),
            make_repo(2, "owner/beta", 900),
            make_repo(3, "owner/gamma", 800),
            make_repo(4, "owner/delta", 700),
            make_repo(5, "owner/epsilon", 600),
        ]
        day2 = [
            make_repo(1, "owner/alpha", 1100),
            make_repo(2, "owner/beta", 950, description=stored_desc),
            make_repo(3, "owner/gamma", 850),
            make_repo(4, "owner/delta", 750),
            make_repo(6, "owner/zeta", 650),
        ]
        self.run_day("2026-01-01", day1)
        self.run_day("2026-01-02", day2)

        readme = self.read("README.md")
        es = self.read("README.es.md")
        self.assertIn("Compared with 2026-01-01", readme)
        self.assertIn("Qué ha cambiado", es)
        self.assertIn("GH500 Index", self.read("llms.txt"))
        self.assertIn("owner/zeta", readme)
        self.assertIn("owner/epsilon", readme)

        # legend above the table, then the 6 compact columns, in EN and ES (no Description column)
        self.assertIn("Legend: **Δ**", readme)
        self.assertIn("| # | Δ | Repo | Stars | Δ stars | Language |", readme)
        self.assertIn("Leyenda: **Δ**", es)
        self.assertIn("| # | Δ | Repo | Estrellas | Δ est. | Lenguaje |", es)
        self.assertNotIn("escription |", readme)
        self.assertNotIn("escripción |", es)

        # Δ stars uses arrows when there is data (alpha went 1000 -> 1100)
        self.assertTrue(("▲" in readme or "▼" in readme), "expected ▲ or ▼ in the readme with two days")
        self.assertIn("▲100", readme)

        # storage keeps the 140 clip in the CSV
        with open(os.path.join(self.root, "data", "2026-01-02.csv"), encoding="utf-8") as f:
            csv_desc = [row["description"] for row in csv.DictReader(f) if row["repo"] == "owner/beta"][0]
        self.assertEqual(csv_desc, stored_desc)
        self.assertTrue(len(csv_desc) > gh500.TABLE_CLIP)

        # the description lives only in the link title attribute, never in a table cell
        table_desc = gh500.clip(stored_desc, gh500.TABLE_CLIP)
        self.assertIn('owner/beta](https://github.com/owner/beta "%s")' % table_desc, readme)
        self.assertIn('owner/beta](https://github.com/owner/beta "%s")' % table_desc, es)

        # every row of the main tables fits on one line: after stripping the link
        # title attributes, exactly 6 cells and no description text as a cell
        for text in (readme, es):
            for line in text.splitlines():
                cells = [c.strip() for c in line.strip().split("|")]
                if len(cells) >= 2 and cells[0] == "" and cells[1].isdigit():
                    bare = re.sub(r'(?:"(?:[^"\\]|\\.)*")\)', ")", line)
                    cells = [c.strip() for c in bare.strip().split("|")]
                    self.assertEqual(len(cells) - 2, 6, line)  # leading/trailing empty splits
                    for cell in cells[1:-1]:
                        self.assertNotIn(table_desc, cell)

        changelog = self.read("CHANGELOG.md")
        self.assertEqual(changelog.count("## 2026-01-0"), 2)
        self.assertLess(changelog.index("## 2026-01-02"), changelog.index("## 2026-01-01"))

        rows = self.history_rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["date"], "2026-01-01")
        self.assertEqual(rows[0]["index"], "100.00")

        self.assertTrue(os.path.exists(os.path.join(self.root, "data", "2026-01-01.csv")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "data", "2026-01-02.csv")))

    def test_title_attribute_escapes_quotes_and_backslashes(self):
        repos = [make_repo(i, "owner/repo%d" % i, 900 - i) for i in range(1, 6)]
        repos[0] = make_repo(1, "owner/odd", 900, description='He said "hi" \\ backslash')
        self.run_day("2026-02-01", repos)
        line = [l for l in self.read("README.md").splitlines() if l.strip().startswith("| 1 |")][0]
        # the title attribute survives with escaped quotes/backslashes and the row keeps 6 cells
        self.assertIn('owner/odd](https://github.com/owner/odd "He said \\"hi\\" \\\\ backslash")', line)
        bare = re.sub(r'(?:"(?:[^"\\]|\\.)*")\)', ")", line)
        cells = [c.strip() for c in bare.strip().split("|")]
        self.assertEqual(len(cells) - 2, 6)

    def test_same_day_run_is_idempotent(self):
        self.two_days()
        changelog_before = self.read("CHANGELOG.md")
        history_before = self.history_rows()

        day2 = [
            make_repo(1, "owner/alpha", 1100),
            make_repo(2, "owner/beta", 950),
            make_repo(3, "owner/gamma", 850),
            make_repo(4, "owner/delta", 750),
            make_repo(6, "owner/zeta", 650),
        ]
        self.run_day("2026-01-02", day2)

        changelog_after = self.read("CHANGELOG.md")
        history_after = self.history_rows()
        self.assertEqual(changelog_after, changelog_before)
        self.assertEqual(history_after, history_before)
        self.assertEqual(changelog_after.count("## 2026-01-02"), 1)
        self.assertEqual(len(history_after), 2)

    def test_fewer_repos_than_n_exits_without_snapshot(self):
        repos = [
            make_repo(1, "owner/a", 100),
            make_repo(2, "owner/b", 90),
            make_repo(3, "owner/c", 80),
            make_repo(4, "owner/d", 70),
        ]
        path = self.write_input(repos)
        with self.assertRaises(SystemExit):
            self.run_main("--root", self.root, "--from-file", path, "--n", "5", "--date", "2026-01-01")

        data_dir = os.path.join(self.root, "data")
        self.assertFalse(os.path.exists(os.path.join(data_dir, "2026-01-01.csv")))
        self.assertFalse(os.path.exists(os.path.join(data_dir, "latest.json")))
        self.assertFalse(os.path.exists(os.path.join(data_dir, "history.csv")))


if __name__ == "__main__":
    unittest.main()
