"""End-to-end tests for machine responses, replayed scans and safe edits."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "bin/kicho"


class Manuscript(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "原稿 with spaces"
        for name in ("bib", "figures", "build", "parts"):
            (self.root / name).mkdir(parents=True)
        self.write(".latexmkrc", "$pdf_mode = 1;\n")
        self.write("main.tex", r"""\documentclass{article}
\newcommand{\Tree}[1]{T(#1)}
\begin{document}
\section{Topology}
\input{parts/b}
\input{parts/a}
\end{document}
""")
        self.write("parts/b.tex", r"""% \paraid{p9980}
\begin{theorem}\label{th:one}
\paraid{p0001} Original text. \Tree{X} \cite[Thm. 3]{smith,doe}
\end{theorem}
\begin{proof}
\paraid{p0002}
Next step. \ref{th:one}
\end{proof}
""")
        self.write("parts/a.tex", r"""\begin{comment}\paraid{p0001}\label{skip}\end{comment}
\paraid{p0003} Another sentence.
""")
        self.write("bib/refs.bib", "@article{smith,\n title={Title}}\n")
        self.write("build/main.aux", "\\newlabel{th:one}{{2.7}{11}{Title}{theorem.1}{}}\n")

    def write(self, name, value):
        path = self.root / name
        path.write_bytes(value.encode())
        return path

    def call(self, *args, data=None, ok=True, env=None):
        proc = subprocess.run([os.environ.get("KICHO_TEST_BASH", "/bin/bash"), str(CLI), *args, "--json"],
                              input=data, capture_output=True, text=True, cwd=self.root, timeout=40, env=env)
        self.assertEqual(proc.returncode == 0, ok, (args, proc.stdout, proc.stderr))
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["success"], ok, report)
        self.assertEqual(report["errors"], sum(d["severity"] == "error" for d in report["diagnostics"]))
        for item in report["diagnostics"]:
            self.assertRegex(item["code"], r"^[A-Z_]+$")
        return report

    def snapshot(self):
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*")
                if path.is_file() and not path.is_symlink()}

    def test_machine_options_and_errors(self):
        self.assertEqual(self.call("--version")["version"], "0.4.0-alpha.1")
        for args, code in [(("context", "p9999"), "UNKNOWN_PARAGRAPH_ID"),
                           (("check", "--bad"), "INVALID_ARGUMENT"),
                           (("not-a-command",), "UNKNOWN_COMMAND"),
                           (("edit", "replace", "p0001"), "INVALID_ARGUMENT"),
                           (("proofread", "show", "r0001"), "UNKNOWN_CORRECTION_ID")]:
            self.assertEqual(self.call(*args, ok=False)["diagnostics"][0]["code"], code)
        self.write("main.tex", "\\input{missing}\n")
        self.assertEqual(self.call("check", ok=False)["diagnostics"][0]["code"], "MISSING_INPUT")
        self.write("kicho.conf", "main = ../outside.tex\n")
        self.assertEqual(self.call("status", ok=False)["diagnostics"][0]["code"], "INVALID_CONFIG")

    def test_inventory_and_order(self):
        outline = self.call("outline")["items"]
        self.assertEqual((outline[0]["first"], outline[0]["last"]), ("p0001", "p0003"))
        self.assertEqual(self.call("outline", "--theorems")["items"][0]["number"], "2.7")
        self.assertEqual(len(self.call("outline", "--proofs")["items"]), 1)
        self.assertEqual(len(self.call("refs")["items"]), 2)
        self.assertEqual(self.call("refs", "th:one")["items"][1]["paragraph"], "p0002")
        self.assertEqual({s["role"] for s in self.call("cites", "smith")["items"]}, {"definition", "use"})
        self.assertEqual([s["role"] for s in self.call("macros")["items"]], ["definition", "use"])
        result = self.call("context", "0002", "--before", "1", "--after", "1", "--definitions", "--references")
        first, second, third = result["paragraphs"]
        self.assertEqual([r["id"] for r in (first, second, third)], ["p0001", "p0002", "p0003"])
        self.assertEqual(first["sections"], ["Topology"])
        self.assertEqual(first["environments"], ["theorem"])
        self.assertEqual(first["citations"], ["smith", "doe"])
        self.assertIn("Tree", [entry["name"] for entry in first["definitions"]])
        self.assertEqual(second["references"][0]["name"], "th:one")
        self.assertEqual(second["sha256"], hashlib.sha256(second["text"].encode()).hexdigest())
        self.assertEqual(self.call("status")["paragraph_ids"], 3)
        self.assertFalse((self.root / ".kicho").exists())

    def test_multiple_ids_and_byte_budget(self):
        self.write("parts/a.tex", "\\paraid{p0003} " + "位相" * 1200 + "\n")
        result = self.call("paraids", "find", "0003", "p0001")
        self.assertEqual([row["id"] for row in result["results"]], ["p0003", "p0001"])
        result = self.call("context", "0003", "--max-bytes", "500")
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())+1, 500)
        result = self.call("context", "p0001", "0003")
        self.assertEqual(len(result["paragraphs"]), 2)

    def test_correction_and_separate_approval(self):
        proposal = json.dumps(dict(paragraph="p0001", old="Original", new="Revised", reason="clarity"))
        before = self.snapshot()
        preview = self.call("proofread", "propose", "--stdin", "--dry-run", data=proposal)
        self.assertIn("kichoreplace", preview["files"][0]["diff"])
        self.assertEqual(before, self.snapshot())
        applied = self.call("proofread", "propose", "--stdin", data=proposal)
        self.assertEqual(applied["operations"][0]["id"], "r0001")
        history = self.root / applied["history"]
        self.assertEqual((history / "before/parts/b.tex").read_bytes(), before["parts/b.tex"])
        self.assertEqual(json.loads((history / "manifest.json").read_bytes())["operations"][0]["reason"], "clarity")
        self.assertEqual(self.call("status")["submission"]["reasons"], ["PENDING_CORRECTIONS"])
        self.call("edit", "replace", "0001", "--stdin", data="bypass", ok=False)
        pending = self.snapshot()
        self.call("proofread", "approve", "--all", "--author", "Writer", "--dry-run")
        self.assertEqual(pending, self.snapshot())
        self.call("proofread", "approve", "--all", "--author", "Writer")
        self.assertEqual(self.call("status")["proofreading"], {"pending": 0, "approved": 1})

    def test_batch_checks_every_record_before_reservation_or_writes(self):
        proposal = dict(action="proofread", paragraph="p0001", old="Original", new="Revised")
        before = self.snapshot()
        for bad in [proposal, dict(proposal, paragraph="p9999"), dict(proposal, expect_sha256="0"*64),
                    dict(proposal, old="missing"), dict(proposal, new="{bad"),
                    dict(proposal, new=r"\kichoadd{r9999}{bad}"), dict(action="approve"), dict(action="shell")]:
            data = json.dumps(proposal) + "\n" + json.dumps(bad)
            self.call("batch", "--input", "-", "--apply", data=data, ok=False)
            self.assertEqual(self.snapshot(), before)
        data = "\n".join(map(json.dumps, (proposal, dict(proposal, paragraph="p0003", old="Another"),
                                         dict(action="note", paragraph="p0002", text="Check this."))))
        self.call("batch", "--input", "-", "--dry-run", data=data)
        self.assertEqual(self.snapshot(), before)
        result = self.call("batch", "--input", "-", "--apply", data=data)
        self.assertEqual(len(result["files"]), 2)
        self.assertEqual((self.root / ".kicho-review-ids").read_text(), "r0002\n")
        self.assertEqual([s["id"] for s in self.call("proofread", "show", "0002", "0001")["results"]],
                         ["r0002", "r0001"])
        self.assertEqual(self.call("context", "0002")["paragraphs"][0]["notes"][0]["text"], "Check this.")

    def test_edit_detects_stale_hash_and_preserves_line_endings(self):
        original = "\\paraid{p0003} Before text.\r\n"
        path = self.write("parts/a.tex", original)
        current = self.call("context", "0003")["paragraphs"][0]["sha256"]
        self.call("edit", "replace", "p0003", "--expect-sha256", current, "--stdin", data="After text.\n")
        self.assertEqual(path.read_bytes(), original.replace("Before", "After").encode())
        after = self.snapshot()
        error = self.call("edit", "replace", "0003", "--stdin", "--expect-sha256", current, data="Oops", ok=False)
        self.assertEqual(error["diagnostics"][0]["code"], "SOURCE_CHANGED")
        self.assertEqual(self.snapshot(), after)

    def test_structural_edits(self):
        # The commented p9980 is reserved even though it is not a visible paragraph.
        split = self.call("edit", "split", "0003", "--at", "7")
        self.assertEqual(split["operations"][0]["id"], "p9981")
        self.call("edit", "insert-before", "0003", "--stdin", data="New.")
        self.call("edit", "insert-after", "9981", "--stdin", data="Last.")
        self.call("edit", "move", "9982", "--after", "9983")
        result = self.call("context", "p0003", "--after", "3")
        self.assertEqual([p["id"] for p in result["paragraphs"]], ["p0003", "p9981", "p9983", "p9982"])
        self.call("paraids", "check")

    def test_incremental_replays_graphics_and_validates_fresh_paths(self):
        self.write("main.tex", "\\graphicspath{{figures/}}\n\\input{parts/image}\n")
        self.write("parts/image.tex", "\\includegraphics{plot}\n")
        figure = self.write("figures/plot.pdf", "a")
        self.call("index")
        self.assertEqual(self.call("index")["events"]["parsed"], 0)
        self.assertEqual(self.call("check"), self.call("check", "--changed"))
        figure.unlink()
        self.assertEqual(self.call("check", ok=False), self.call("check", "--changed", ok=False))
        (self.root / "alternate").mkdir()
        self.write("alternate/plot.pdf", "b")
        self.write("main.tex", "\\graphicspath{{alternate/}}\n\\input{parts/image}\n")
        self.assertEqual(self.call("check"), self.call("check", "--changed"))
        self.write("alternate/plot.pdf", "c").unlink()
        (self.root / "alternate/plot.pdf").symlink_to(self.root / "main.tex")
        self.assertEqual(self.call("check", ok=False), self.call("check", "--changed", ok=False))

    def test_content_invalidation_and_baseline(self):
        self.call("index")
        path = self.root / "parts/a.tex"
        stamp = path.stat().st_mtime_ns
        path.write_bytes(path.read_bytes().replace(b"Another", b"Changed"))
        os.utime(path, ns=(stamp, stamp))
        self.call("check", "--changed")
        self.assertIn("Changed", self.call("context", "0003")["paragraphs"][0]["text"])
        diff = self.call("diff", "--paragraphs")["items"]
        self.assertEqual([(r["id"], r["change"]) for r in diff], [("p0003", "changed")])
        self.write("parts/a.tex", "\\input{broken}\n")
        self.assertEqual(self.call("check", ok=False), self.call("check", "--changed", ok=False))
        self.assertEqual(self.call("index")["events"]["parsed"], 0)

    def test_unmatched_group_boundaries_cross_cached_inputs(self):
        self.write("figures/one.pdf", "first")
        self.write("parts/two.pdf", "second")
        self.write("parts/open.tex", "{\\textbf{ignored {group}}\\paraid{p0100}\n")
        self.write("parts/close.tex", "\\emph{ignored}}\\includegraphics{one}\n")
        self.write("main.tex", "\\graphicspath{{figures/}}\\input{parts/open}\n"
                   "\\graphicspath{{parts/}}\\includegraphics{two}\\input{parts/close}\n")
        self.call("index")
        self.assertEqual(self.call("check"), self.call("check", "--changed"))
        self.write("parts/open.tex", "\\textbf{no outer group}\n")
        self.assertEqual(self.call("check", ok=False), self.call("check", "--changed", ok=False))

    def test_add_delete_and_unknown_commands_cannot_bypass_review(self):
        operations = [dict(action="proofread", paragraph="p0001", kind="delete", old="Original"),
                      dict(action="proofread", paragraph="p0002", kind="add", new="Added.")]
        self.call("batch", "--input", "-", "--apply", data="\n".join(map(json.dumps, operations)))
        self.assertEqual(self.call("status")["proofreading"]["pending"], 2)
        self.assertEqual(self.call("submit", "--arxiv", ok=False)["diagnostics"][0]["code"],
                         "PENDING_CORRECTIONS")
        self.assertFalse((self.root / "submission").exists())

    def test_concordance_tracks_ids_not_translation_meaning(self):
        other = self.root.parent / "Other"
        other.mkdir()
        original = "\\paraid{p0001} 和訳\n\\paraid{p0042} 補足\n"
        (other / "main.tex").write_text(original)
        first = self.call("concordance", str(other), "--record")
        self.assertEqual(first["matched"], ["p0001"])
        self.assertEqual(first["left_only"], ["p0002", "p0003"])
        self.assertEqual(first["right_only"], ["p0042"])
        (other / "main.tex").write_text(original.replace("和訳", "訂正"))
        second = self.call("concordance", str(other))
        self.assertEqual(second["changed_since_sync"], ["p0001"])
        self.assertFalse((other / ".kicho").exists())

    def test_unsafe_index_falls_back_without_touching_target(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (self.root / ".kicho").symlink_to(outside, target_is_directory=True)
        self.call("index", ok=False)
        self.assertEqual(self.call("check", "--changed")["diagnostics"][0]["code"], "INDEX_UNAVAILABLE")
        self.assertEqual(list(outside.iterdir()), [])

    def test_build_json_and_enabled_baseline(self):
        self.call("index")
        tool = self.write("latexmk", """#!/bin/bash
printf 'LaTeX Warning: Citation missing undefined.\\n\\nOverfull \\\\hbox (3pt)\\n' > build/main.log
printf PDF > build/main.pdf
echo transcript
""")
        tool.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])
        result = self.call("build", "--strict", "--summary", env=env, ok=False)
        self.assertEqual(result["undefined_citations"], 1)
        self.assertEqual(result["overfull_boxes"], 1)
        self.assertNotIn("output", result)
        self.assertEqual(len(self.call("log", "--overfull")["items"]), 1)
        self.call("build", env=env)
        self.assertEqual(self.call("diff", "--paragraphs", "--since", "last-build")["items"], [])
        self.assertEqual(self.call("status")["build"]["freshness"], "no_newer_inputs")


if __name__ == "__main__":
    unittest.main()
