"""LaTeX rendering in the style of an AP exam FRQ booklet."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Problem:
    number: int
    title: str
    points: int
    content: str  # LaTeX content for the problem
    parts: list[dict] | None = None  # Optional multi-part structure
    tikz_graph: str | None = None  # Optional TikZ code for graphs


@dataclass
class Section:
    title: str
    subtitle: str | None
    points: int
    problems: list[Problem]


def escape_latex(text: str) -> str:
    """Escape special LaTeX characters in text (but preserve math mode)."""
    # Don't escape if it looks like LaTeX math
    if "$" in text or "\\" in text:
        return text

    replacements = {
        "&": r"\&",
        "%": r"\%",
        "#": r"\#",
        "_": r"\_",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def sanitize_latex_content(text: str) -> str:
    """Convert problematic Unicode characters to LaTeX equivalents.

    This function is math-mode aware - it won't wrap characters in $$
    if they're already inside math mode.
    """
    # Simple replacements that don't need math mode detection
    simple_replacements = {
        "′": r"'",
        "″": r"''",
        "…": r"...",
        "—": r"---",
        "–": r"--",
        "‘": r"`",
        "’": r"'",
        "“": r"``",
        "”": r"''",
    }

    for old, new in simple_replacements.items():
        text = text.replace(old, new)

    # Math symbols - these need the raw LaTeX command (no $$ wrapper)
    # because they might already be in math mode
    math_replacements = {
        "°": r"^\circ",
        "±": r"\pm",
        "≤": r"\leq",
        "≥": r"\geq",
        "≠": r"\neq",
        "∞": r"\infty",
        "→": r"\to",
        "←": r"\leftarrow",
        "∈": r"\in",
        "∉": r"\notin",
        "⊂": r"\subset",
        "⊃": r"\supset",
        "∪": r"\cup",
        "∩": r"\cap",
        "√": r"\sqrt{}",
        "∑": r"\sum",
        "∏": r"\prod",
        "∂": r"\partial",
        "∇": r"\nabla",
        "α": r"\alpha",
        "β": r"\beta",
        "γ": r"\gamma",
        "δ": r"\delta",
        "ε": r"\varepsilon",
        "θ": r"\theta",
        "λ": r"\lambda",
        "μ": r"\mu",
        "π": r"\pi",
        "σ": r"\sigma",
        "τ": r"\tau",
        "φ": r"\phi",
        "ω": r"\omega",
        "Δ": r"\Delta",
        "Σ": r"\Sigma",
        "Π": r"\Pi",
        "Ω": r"\Omega",
    }

    # Process text character by character, tracking math mode
    result = []
    i = 0
    in_math = False

    while i < len(text):
        char = text[i]

        # Track math mode (simple $ delimiters)
        if char == '$':
            in_math = not in_math
            result.append(char)
            i += 1
            continue

        # Check if this character needs replacement
        if char in math_replacements:
            replacement = math_replacements[char]
            if in_math:
                # Already in math mode, just use the command
                result.append(replacement)
            else:
                # Not in math mode, wrap in $$
                result.append(f"${replacement}$")
            i += 1
            continue

        result.append(char)
        i += 1

    return ''.join(result)


def _topic_list(sections: list[Section]) -> str:
    """Build the cover-page topic line from section titles: 'A · B · C'."""
    topics = []
    for section in sections:
        title = section.title
        # Strip a "Section X: " prefix if the model included one
        if ": " in title:
            title = title.split(": ", 1)[1]
        title = re.sub(r"(?<!\\)&", r"\\&", sanitize_latex_content(title))
        if title and title not in topics:
            topics.append(title)
    return " \\ $\\cdot$ \\ ".join(topics)


def _render_question(problem: Problem) -> str:
    """Render one question on its own page with stretch-distributed workspace."""
    lines = [f"\\question{{{problem.number}}}", ""]

    if problem.tikz_graph:
        lines += ["\\begin{center}", problem.tikz_graph, "\\end{center}", ""]

    lines += [f"\\noindent {sanitize_latex_content(problem.content)}", ""]

    if problem.parts:
        lines += ["\\vspace{8pt}", "", "\\begin{enumerate}"]
        for part in problem.parts:
            lines.append(f"  \\item {sanitize_latex_content(part['content'])}")
            lines.append("  \\vspace{\\stretch{1}}")
        lines.append("\\end{enumerate}")
    else:
        lines.append("\\vspace{\\stretch{1}}")

    lines += ["", "\\newpage", ""]
    return "\n".join(lines)


def render_latex(
    sections: list[Section],
    topics_header: str,
    topics_subtitle: str,
    use_newtx: bool = True,
) -> str:
    """Render the full AP-style document: cover page, then one question per page."""

    problems = [p for s in sections for p in s.problems]
    total = len(problems)
    count_line = (
        f"\\textbf{{{total} free-response questions}}"
        if total != 1
        else "\\textbf{1 free-response question}"
    )

    header = escape_latex(topics_header)
    subtitle = escape_latex(topics_subtitle)
    topic_list = _topic_list(sections)
    topic_line = f"  {{\\small {topic_list}}}\n" if topic_list else ""

    # newtx gives the Times-like AP exam look; fall back to Computer Modern
    # when the TeX installation doesn't ship it
    fonts = "\\usepackage{newtxtext,newtxmath}\n" if use_newtx else ""

    questions = "".join(_render_question(p) for p in problems)

    return f"""\\documentclass[11pt,letterpaper]{{article}}

\\usepackage[margin=0.8in,top=0.7in,bottom=0.8in]{{geometry}}
\\usepackage{{amsmath,amssymb}}
{fonts}\\usepackage{{tikz}}
\\usepackage{{pgfplots}}
\\pgfplotsset{{compat=1.18}}
\\usepackage{{enumitem}}
\\usepackage{{fancyhdr}}
\\usepackage{{lastpage}}
\\usepackage{{array}}

\\flushbottom % required so \\vspace{{\\stretch{{..}}}} distributes workspace to fill each page

% ---------- headers ----------
\\pagestyle{{fancy}}
\\fancyhf{{}}
\\renewcommand{{\\headrulewidth}}{{0.4pt}}
\\fancyhead[L]{{\\small\\itshape AP Calculus BC}}
\\fancyhead[R]{{\\small\\itshape {header}}}
\\fancyfoot[C]{{\\small Page \\thepage\\ of \\pageref{{LastPage}}}}

\\fancypagestyle{{firstpage}}{{%
  \\fancyhf{{}}%
  \\renewcommand{{\\headrulewidth}}{{0pt}}%
  \\fancyfoot[C]{{\\small Page \\thepage\\ of \\pageref{{LastPage}}}}%
}}

% ---------- question heading ----------
\\newcommand{{\\question}}[1]{{%
  \\noindent{{\\large\\bfseries Question #1}}\\par
  \\vspace{{2pt}}\\noindent\\rule{{\\textwidth}}{{0.8pt}}\\par
  \\vspace{{8pt}}%
}}

\\setlist[enumerate,1]{{label=(\\alph*),leftmargin=2.2em,itemsep=0pt}}

\\begin{{document}}

% ================= COVER / DIRECTIONS =================
\\thispagestyle{{firstpage}}

\\begin{{center}}
  {{\\LARGE\\bfseries AP Calculus BC}}\\\\[6pt]
  {{\\large Problem Set: {subtitle}}}\\\\[4pt]
{topic_line}\\end{{center}}

\\vspace{{18pt}}

\\noindent Name: \\rule{{2.6in}}{{0.4pt}} \\hfill Date: \\rule{{1.4in}}{{0.4pt}} \\hfill Period: \\rule{{0.8in}}{{0.4pt}}

\\vspace{{18pt}}

\\noindent\\fbox{{\\parbox{{\\dimexpr\\textwidth-2\\fboxsep-2\\fboxrule}}{{%
  \\vspace{{4pt}}
  {{\\bfseries Directions.}} This problem set consists of {count_line}. \\textbf{{A calculator may not be used on any part of this problem set.}}
  \\begin{{itemize}}[leftmargin=1.6em,itemsep=2pt,topsep=6pt]
    \\item Show all of your work in the space provided. Clearly label any functions, graphs, tables, or other objects that you use. Your work will be scored on the correctness and completeness of your methods as well as your answers. Answers without supporting work may not receive credit.
    \\item Justifications require that you give mathematical reasons based on calculus, and that you verify the needed conditions under which relevant theorems, properties, definitions, or tests are applied.
    \\item Unless otherwise specified, answers (numeric or algebraic) need not be simplified. Exact answers, including those involving $\\pi$, should be left in exact form.
    \\item Unless otherwise specified, the domain of a function $f$ is assumed to be the set of all real numbers $x$ for which $f(x)$ is a real number.
  \\end{{itemize}}
  \\vspace{{2pt}}
}}}}

\\vspace{{\\stretch{{1}}}}

\\begin{{center}}
  \\small\\itshape Each question begins on a new page. You may use the blank space beneath each part for your work.
\\end{{center}}

\\vspace{{\\stretch{{2}}}}

\\newpage

{questions}\\end{{document}}
"""
