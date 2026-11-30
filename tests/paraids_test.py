"""One offline suite for package ownership, ID handling, and submission cleanup."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib/kicho"))
import paraids


class ParagraphIDs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "Paper With Spaces"
        self.root.mkdir()

    def cli(self, *args, env=None, cwd=None):
        return subprocess.run([os.environ.get("KICHO_TEST_BASH", "/bin/bash"),
                               str(ROOT / "bin/kicho"), *args], cwd=cwd or self.root,
                              env=env, capture_output=True, text=True)

    def project(self):
        (self.root / ".latexmkrc").write_text("test configuration\n")
        (self.root / "main.tex").write_text(r"""\documentclass{article}
\usepackage{amsmath,paragraphids,showkeys}
\usepackage{custom}
\setlength\paragraphnotewidth{25mm}
\renewcommand*{\paragraphidfont}{\tiny}
\begin{document}
\paraid{p-111111111111}
\paranote[12pt]{7}{A note with {nested} text.

Another line.}
First paragraph.

\input{body} Second paragraph.
\end{document}
""")
        (self.root / "body.tex").write_text("\\paraid{p-222222222222} Body text.\n")
        (self.root / "custom.sty").write_text("\\ProvidesPackage{custom}\n\\RequirePackage{showkeys}\n")
        (self.root / "build").mkdir()
        (self.root / "build/main.pdf").write_bytes(b"ANNOTATED WORKING PDF")
        result = self.cli("paraids", "install")
        self.assertEqual(result.returncode, 0, result.stderr)

    def snapshot(self):
        return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob("*") if p.is_file()}

    def fake_builder(self, status=0):
        directory = Path(self.temp.name) / "bin"
        directory.mkdir()
        command = directory / "latexmk"
        command.write_text("#!/bin/sh\nmkdir -p build\nprintf CLEAN-REBUILT-PDF > build/main.pdf\n"
                           + f"exit {status}\n")
        command.chmod(0o755)
        return dict(os.environ, PATH=str(directory) + os.pathsep + os.environ["PATH"])

    def test_install_generation_and_search_do_not_rewrite_sources(self):
        source = self.root / "main.tex"
        source.write_text("% \\paraid{p-111111111111}\n\\paraid{p-222222222222}\n"
                          "% \\paraid{p0008}\n\\paraid{p0002}\nText.\n")
        before = source.read_bytes()
        result = self.cli("paraids", "install", str(self.root))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "paragraphids.sty").exists())
        for _ in range(2):
            result = self.cli("paraids", "install")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "paragraphids.sty").read_bytes(),
                         (ROOT / "lib/kicho/latex/paragraphids.sty").read_bytes())
        result = self.cli("paraids", "new", "--count", "2")
        self.assertEqual(result.stdout.splitlines(), [r"\paraid{p0009}", r"\paraid{p0010}"])
        self.assertEqual(self.cli("paraids", "new", "--root", str(source)).stdout.strip(),
                         r"\paraid{p0011}")
        self.assertEqual(self.cli("paraids", "check").returncode, 0)
        self.assertEqual(self.cli("paraids", "find", "p0002").returncode, 0)
        self.assertIn("p0002", self.cli("paraids", "find", "0002").stdout)
        self.assertEqual(self.cli("paraids", "find", "222222222222").returncode, 0)
        self.assertEqual(self.cli("paraids", "find", "p-111111111111").returncode, 1)
        self.assertEqual(self.cli("paraids", "find", "p-111111111111", "--include-comments").returncode, 0)
        self.assertEqual(source.read_bytes(), before)
        (self.root / "paragraphids.sty").write_text("local customization")
        self.assertNotEqual(self.cli("paraids", "install").returncode, 0)
        self.assertNotEqual(self.cli("paraids", "install", "--upgrade").returncode, 0)
        self.assertRegex(self.cli("paraids", "new").stdout.strip(), r"^\\paraid\{p-[0-9a-f]{12}\}$")
        self.assertEqual((self.root / "paragraphids.sty").read_text(), "local customization")
        (self.root / "paragraphids.sty").unlink()
        (self.root / "paragraphids.sty").symlink_to(source)
        self.assertNotEqual(self.cli("paraids", "install").returncode, 0)
        self.assertEqual(source.read_bytes(), before)

    def test_parallel_issues_cross_four_digit_boundary_before_pasting(self):
        (self.root / "main.tex").write_text("\\paraid{p9998}\n")
        with ThreadPoolExecutor(max_workers=4) as pool:
            issued = list(pool.map(lambda _: self.cli("paraids", "new"), range(4)))
        self.assertCountEqual([r.stdout.strip() for r in issued],
                              [r"\paraid{p9999}", r"\paraid{p10000}", r"\paraid{p10001}", r"\paraid{p10002}"])
        for result in issued:
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_root_and_section_share_sequences_including_old_unpasted_ids(self):
        section = self.root / "sections/chapter"
        section.mkdir(parents=True)
        (self.root / ".latexmkrc").touch()
        (section / "main.tex").write_text("Chapter source.\n")
        (self.root / "main.tex").write_text("\\paraid{p0001}\n")
        ledger = section.parent / ".kicho-review-ids"
        ledger.write_text("p0041\nr0081\n")
        source = section / "part.tex"
        source.write_text("\\paraid{p0010}\n")
        for command, arguments, expected in (
                ("paraids", [], [r"\paraid{p0042}", r"\paraid{p0043}"]),
                ("proofread", ["--kind", "add", "--new", "文"], [r"\kichoadd{r0082}{文}", r"\kichoadd{r0083}{文}"])):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda cwd: self.cli(command, "new", *arguments, cwd=cwd),
                                        (self.root, section)))
            for result in results:
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertCountEqual([r.stdout.strip() for r in results], expected)
        self.assertEqual(self.cli("paraids", "new", "--root", str(source)).stdout.strip(), r"\paraid{p0044}")
        self.assertIn("main.tex", self.cli("paraids", "find", "0001", cwd=section).stdout)
        self.assertEqual(self.cli("paraids", "find", "0001", "--root", str(section)).returncode, 1)
        self.assertEqual(ledger.read_text(), "p0041\nr0081\n")
        self.assertFalse((section / ".kicho-review-ids").exists())

    def test_configured_output_is_excluded_from_check_find_and_new(self):
        (self.root / "main.tex").write_text("\\paraid{p0001}\n")
        (self.root / "kicho.conf").write_text("build_dir = ./cache//pdf/\n")
        output = self.root / "cache/pdf"
        output.mkdir(parents=True)
        (output / "generated.tex").write_text("\\paraid{p0001}\n\\paraid{p9911}\n")
        (output / ".kicho-review-ids").write_text("p9999\n")
        for i, (config, env_dir, flags) in enumerate((
                ("cache/pdf", "", []), ("other", "cache/pdf", []),
                ("other", "env-out", ["--build-dir", "./cache//pdf/"]))):
            (self.root / "kicho.conf").write_text("build_dir = " + config + "\n")
            env = dict(os.environ)
            env.pop("KICHO_BUILD_DIR", None)
            if env_dir:
                env["KICHO_BUILD_DIR"] = env_dir
            result = self.cli(*flags, "paraids", "check", env=env)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(self.cli(*flags, "paraids", "find", "9911", env=env).returncode, 1)
            self.assertEqual(self.cli(*flags, "paraids", "new", cwd=self.root / "cache", env=env).stdout.strip(),
                             "\\paraid{p%04d}" % (2 + i))

    def test_reservations_refuse_a_symlink(self):
        target = self.root / "untouched"
        target.write_text("p0010\n")
        (self.root / ".kicho-review-ids").symlink_to(target)
        self.assertNotEqual(self.cli("paraids", "new").returncode, 0)
        self.assertEqual(target.read_text(), "p0010\n")

    def test_section_file_shares_the_enclosing_manuscript_sequence(self):
        self.project()
        section = self.root / "sections/one.tex"
        section.parent.mkdir()
        section.write_text("\\paraid{p0001}\n")
        (self.root / "body.tex").write_text("% \\paraid{p0005}\n")
        result = self.cli("paraids", "new", "--root", str(section))
        self.assertEqual(result.stdout.strip(), r"\paraid{p0006}")
        self.assertEqual(self.cli("paraids", "new").stdout.strip(), r"\paraid{p0007}")
        self.assertFalse((section.parent / ".kicho-review-ids").exists())

    def test_literal_examples_and_duplicate_checks(self):
        source = self.root / "main.tex"
        source.write_text(r"""\verb|\paraid{p-111111111111}|
\begin{Verbatim*}
\paraid{p-111111111111}
\end{Verbatim*}
\\paraid{p-111111111111}
% \paraid{p-333333333333}
\paraid{p-222222222222}
Text.
""")
        self.assertEqual([x[0] for x in paraids.occurrences(source)], ["p-222222222222"])
        self.assertEqual(self.cli("paraids", "check").returncode, 0)
        with source.open("a") as stream:
            stream.write("\\paraid{p-222222222222}\n\\paraid{invalid}\n")
        result = self.cli("paraids", "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DUPLICATE", result.stdout)
        self.assertIn("INVALID", result.stdout)

    def test_cleanup_is_complete_idempotent_and_preserves_body_boundaries(self):
        source = r"""\usepackage[show]{paragraphids}
\PassOptionsToPackage{show}{paragraphids}
\RequirePackage{amsmath,showkeys}
\setlength{\paragraphidwidth}{19mm}
\renewcommand*\paragraphnotefont{\small}
\global\long\def\paragraphidfont{\tiny}
\ParagraphIDsOff
% \paraid{p-333333333333}
\paraid{p-111111111111}
\paranote[8pt]{2}{First {part}.

Last part.}
First paragraph.

\paraid{p-222222222222} Second paragraph.
\verb|\paraid{example}|
\begin{verbatim}
\paranote{1}{Literal text.}
\end{verbatim}
"""
        result = paraids.release_source(source)
        self.assertEqual(paraids.release_source(result), result)
        self.assertEqual(list(paraids.editorial_spans(result)), [])
        self.assertIn(r"\RequirePackage{amsmath}", result)
        self.assertNotIn(r"\global", paraids.visible_source(result))
        self.assertIn("First paragraph.\n\n% \\paraid{p-222222222222}\n Second paragraph.", result)
        self.assertNotIn("\n\nFirst paragraph", result)
        self.assertIn("% \\paraid{p-333333333333}", result)
        self.assertNotIn("% %", result)
        self.assertIn("\\begin{verbatim}\n\\paranote{1}{Literal text.}\n\\end{verbatim}", result)
        self.assertEqual(paraids.release_source("\\paraid{p-111111111111}   \nBody.\n"),
                         "% \\paraid{p-111111111111}   \nBody.\n")

    def test_public_zip_removes_only_notes_and_preserves_other_comments_and_literals(self):
        self.project()
        extra = r"""% Copyright 2026. Mention \paranote in the guide.
% \paranote[4pt]{2}{PRIVATE old {nested} text
% and its second line.} % keep this license
Adjacent\paranote{3}{PRIVATE inline}text; \verb|\paranote{1}{literal example}|
\begin% opening delimiter
{verbatim}
% \paranote{4}{literal block}
\end{verbatim}
"""
        body = self.root / "body.tex"
        body.write_text(extra)
        (self.root / "custom.sty").write_text("% \\paranote{1}{PRIVATE style}\n")
        (self.root / "build/main.bbl").write_text("% \\paranote{1}{PRIVATE bbl}\n")
        result = self.cli("submit", "--strip-notes", "--arxiv")
        self.assertEqual(result.returncode, 0, result.stderr)
        with zipfile.ZipFile(self.root / "submission/arxiv-source.zip") as archive:
            for name in ("main.tex", "body.tex", "custom.sty", "main.bbl"):
                text = archive.read(name).decode()
                self.assertNotIn("PRIVATE", text)
                self.assertNotIn("its second line.", text)
                self.assertNotIn("A note with", text)
                self.assertNotIn("Another line.", text)
            text = archive.read("body.tex").decode()
            for kept in ("Copyright 2026", "% keep this license", "Adjacent{}text",
                         r"\verb|\paranote{1}{literal example}|", r"% \paranote{4}{literal block}"):
                self.assertIn(kept, text)
        self.assertEqual(body.read_text(), extra)
        body.write_text("% \\paranote{1}{PRIVATE unclosed\nActual body.\n")
        result = self.cli("submit", "--arxiv", "--strip-notes", "--output", "broken")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "broken").exists())

    def test_bad_cleanup_never_partially_rewrites_files(self):
        (self.root / "main.tex").write_text("\\usepackage{paragraphids}\n")
        for bad in ["\\paranote{1}{Unclosed\n", "\\paragraphidwidth=19mm\n"]:
            (self.root / "z.tex").write_text(bad)
            before = self.snapshot()
            with self.assertRaises(ValueError):
                paraids.prepare_release(self.root)
            self.assertEqual(before, self.snapshot())

    def test_both_submissions_clean_all_sources_and_archive_keeps_marks(self):
        self.project()
        self.assertEqual(self.cli("paraids", "new").returncode, 0)
        original = self.snapshot()
        result = self.cli("archive")
        self.assertEqual(result.returncode, 0, result.stderr)
        archive = next((self.root / "archives").glob("*/source"))
        self.assertEqual((archive / "paragraphids.sty").read_bytes(), (self.root / "paragraphids.sty").read_bytes())
        self.assertEqual((archive / "main.tex").read_bytes(), (self.root / "main.tex").read_bytes())
        self.assertEqual((archive / ".kicho-review-ids").read_bytes(), (self.root / ".kicho-review-ids").read_bytes())
        self.assertEqual(self.cli("paraids", "check").returncode, 0)
        self.assertEqual(self.cli("paraids", "check", "--root", str(archive)).returncode, 0)
        result = self.cli("submit", "--arxiv", "--output", "arxiv-export")
        self.assertEqual(result.returncode, 0, result.stderr)
        with zipfile.ZipFile(self.root / "arxiv-export/arxiv-source.zip") as archive:
            self.assertNotIn("paragraphids.sty", archive.namelist())
            self.assertNotIn(".kicho-review-ids", archive.namelist())
            for name in ("main.tex", "body.tex", "custom.sty"):
                self.assertEqual(list(paraids.editorial_spans(archive.read(name).decode())), [])
            self.assertIn("Body text.", archive.read("body.tex").decode())
        result = self.cli("submit", "--output", "standard-export", env=self.fake_builder())
        self.assertEqual(result.returncode, 0, result.stderr)
        exported = self.root / "standard-export"
        self.assertEqual((exported / "main.pdf").read_bytes(), b"CLEAN-REBUILT-PDF")
        self.assertFalse((exported / "paragraphids.sty").exists())
        self.assertFalse((exported / ".kicho-review-ids").exists())
        self.assertFalse((exported / "build").exists())
        self.assertEqual(self.cli("paraids", "check", "--include-comments").returncode, 0)
        for name, value in original.items():
            self.assertEqual(hashlib.sha256((self.root / name).read_bytes()).hexdigest(), value, name)

    def test_failed_release_build_and_malformed_marks_do_not_publish(self):
        self.project()
        original = self.snapshot()
        result = self.cli("submit", env=self.fake_builder(status=7))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "submission").exists())
        self.assertEqual(self.snapshot(), original)
        (self.root / "body.tex").write_text("\\paranote{1}{Unclosed\n")
        original = self.snapshot()
        result = self.cli("submit", "--arxiv")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "submission").exists())
        self.assertEqual(self.snapshot(), original)


if __name__ == "__main__":
    unittest.main()
