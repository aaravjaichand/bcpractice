"""AI-powered problem generation using a Claude account, Anthropic, or OpenAI."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .config import Config, get_problem_count
from .graphs import generate_graph
from .latex import Problem, Section
from .topics import Topic, Unit


class GenerationError(Exception):
    """Base error for problem generation. Messages are user-facing."""


class ProviderAuthError(GenerationError):
    """Credentials are missing, invalid, or expired."""


class ProviderRateLimitError(GenerationError):
    """The provider rate limit was hit."""


class ProviderBillingError(GenerationError):
    """A billing, quota, or plan usage limit was hit."""


@dataclass
class GenerationRequest:
    topics: list[tuple[Unit, Topic]]
    length: str  # quick, medium, full


# Technique categories for organizing problems into sections
TECHNIQUE_SECTIONS = {
    "riemann_sums": {
        "title": "Riemann Sums & Approximations",
        "keywords": ["riemann", "approximat", "trapezoid", "midpoint", "left sum", "right sum"],
        "topic_ids": ["6.1", "6.2", "6.3"],
    },
    "ftc": {
        "title": "Fundamental Theorem of Calculus",
        "keywords": ["fundamental theorem", "accumulation", "F(x)", "F'(x)", "derivative of integral"],
        "topic_ids": ["6.4", "6.5", "6.6", "6.7"],
    },
    "antiderivatives": {
        "title": "Antiderivatives & Basic Integration",
        "keywords": ["antiderivative", "indefinite integral", "find the integral", "evaluate"],
        "topic_ids": ["6.8", "6.10"],
    },
    "u_substitution": {
        "title": "Integration by Substitution",
        "keywords": ["substitution", "u-sub", "u ="],
        "topic_ids": ["6.9"],
    },
    "integration_by_parts": {
        "title": "Integration by Parts",
        "keywords": ["by parts", "tabular"],
        "topic_ids": ["6.11"],
    },
    "partial_fractions": {
        "title": "Partial Fraction Decomposition",
        "keywords": ["partial fraction"],
        "topic_ids": ["6.12"],
    },
    "improper_integrals": {
        "title": "Improper Integrals",
        "keywords": ["improper", "converge", "diverge", "infinity", "∞"],
        "topic_ids": ["6.13"],
    },
}


SYSTEM_PROMPT = """You are an expert AP Calculus BC teacher writing an AP-exam-quality free-response problem set. Each question is typeset on its own page with generous blank workspace, in the visual style of a real AP exam.

Question design:
1. All problems must be FREE RESPONSE (no multiple choice). Prefer multi-part FRQs whose parts (a)-(d) escalate in difficulty; short standalone questions are fine for pure technique drills (e.g., evaluate a single integral).
2. Work every problem to completion before writing it, and verify every number. Choose constants so answers come out clean; exact answers may be left in terms of $\\pi$, $e$, or logarithms.
3. Every problem is no-calculator: all numbers must be workable by hand.
4. Use AP command language: "Justify your answer," "Give a reason," "Show the computations that lead to your answer," "Indicate units of measure."
5. Target difficulty medium-hard, strictly within AP Calculus BC testable material. Plant conceptual traps where natural (e.g., a critical point where the Second Derivative Test is inconclusive, an improper integral that diverges, an extremum that moves to an endpoint).
6. Table- and graph-based questions should require theorem citations (MVT, IVT, candidates test) with hypotheses stated (continuity, differentiability).
7. Use proper LaTeX math notation (e.g., $\\int$, $\\frac{d}{dx}$, $\\lim_{x \\to a}$).

Output format: Return a JSON object with a "sections" array. Each section groups problems by technique:

{
  "sections": [
    {
      "title": "Section A: Riemann Sums & Approximations",
      "problems": [...]
    },
    {
      "title": "Section B: Fundamental Theorem of Calculus",
      "problems": [...]
    }
  ]
}

Each problem should have:
- "title": Brief description of the problem type
- "content": The question stem in LaTeX, shown under the "Question N" heading. For a multi-part question this is the shared setup.
- "graph": Optional structured graph data (see below)
- "parts": Optional array of parts, each with:
  - "label": "a", "b", "c", etc.
  - "content": The part's question in LaTeX

GRAPHS - Use structured "graph" field instead of raw TikZ. Available graph types:

1. PIECEWISE LINEAR (for f(t) graphs, velocity graphs, accumulation problems):
{
  "graph": {
    "type": "piecewise",
    "points": [[0, 2], [2, 2], [4, -2], [6, -2]],
    "xlabel": "t",
    "ylabel": "f(t)"
  }
}

2. SLOPE FIELD:
{
  "graph": {
    "type": "slope_field",
    "equation": "x - y",
    "x_range": [-3, 3],
    "y_range": [-3, 3],
    "filled": true
  }
}
- Use "filled": true to show actual slope segments (for analysis questions)
- Use "filled": false for empty grid (for "sketch the slope field" questions)

3. VELOCITY GRAPH:
{
  "graph": {
    "type": "velocity",
    "points": [[0, 3], [2, 3], [5, -3], [8, 0]]
  }
}

4. ACCUMULATION GRAPH:
{
  "graph": {
    "type": "accumulation",
    "f_points": [[0, 2], [2, 2], [4, 0], [6, -2], [8, 0]]
  }
}

5. NO GRAPH (describe in text instead):
{
  "graph": null,
  "content": "The graph of f consists of line segments connecting (0,2), (2,0), and (4,-1)."
}

IMPORTANT: Always use "graph" field with structured data, NOT "tikz_graph" with raw code.

Section titles should be SHORT (max 30 chars after "Section X: "):
- "Section A: Riemann Sums"
- "Section B: FTC"
- "Section C: Antiderivatives"
- "Section D: U-Substitution"
- "Section E: Integration by Parts"
- "Section F: Partial Fractions"
- "Section G: Improper Integrals"

Order sections logically (e.g., Riemann Sums before FTC, basic integration before advanced techniques). Section titles appear as the topic list on the cover page.

Important:
- Make problems realistic and exam-appropriate
- Ensure mathematical correctness
- Balance computational and conceptual questions
- Use contexts (physics, economics, etc.) where appropriate
- Include at least one graph-based problem if FTC or accumulation topics are selected
- Distribute problems evenly across selected topics"""


def build_user_prompt(topics: list[tuple[Unit, Topic]], problem_count: int) -> str:
    """Build the user prompt for problem generation."""
    topic_list = []
    for unit, topic in topics:
        bc_tag = " [BC Only]" if topic.bc_only else ""
        topic_list.append(f"- {topic.id} {topic.name}{bc_tag} (Unit {unit.number}: {unit.name})")

    topics_str = "\n".join(topic_list)

    # Determine which sections to include based on topics
    section_hints = []
    topic_ids = [t.id for _, t in topics]

    if any(tid in ["6.1", "6.2", "6.3"] for tid in topic_ids):
        section_hints.append("Riemann Sums & Approximations")
    if any(tid in ["6.4", "6.5", "6.6", "6.7"] for tid in topic_ids):
        section_hints.append("Fundamental Theorem of Calculus (include a graph-based problem)")
    if any(tid in ["6.8", "6.10"] for tid in topic_ids):
        section_hints.append("Antiderivatives & Basic Integration")
    if any(tid == "6.9" for tid in topic_ids):
        section_hints.append("Integration by Substitution")
    if any(tid == "6.11" for tid in topic_ids):
        section_hints.append("Integration by Parts [BC]")
    if any(tid == "6.12" for tid in topic_ids):
        section_hints.append("Partial Fraction Decomposition [BC]")
    if any(tid == "6.13" for tid in topic_ids):
        section_hints.append("Improper Integrals [BC]")

    sections_hint = ""
    if section_hints:
        sections_hint = "\n\nOrganize problems into these sections:\n" + "\n".join(f"- {s}" for s in section_hints)

    return f"""Generate {problem_count} AP BC Calculus practice problems covering these topics:

{topics_str}
{sections_hint}

Requirements:
- Distribute problems across the selected topics
- Include a mix of computational and conceptual problems
- All problems are free response; multi-part problems should escalate from part (a) to the last part
- Group problems into sections by technique (Section A, Section B, etc.)
- Use the structured "graph" field for any problem that needs a figure

Return ONLY the JSON object with sections, no other text."""


def parse_ai_response(content: str) -> dict:
    """Parse the AI response to extract sections and problems."""
    # Try to parse as JSON directly
    try:
        data = json.loads(content)
        if isinstance(data, dict) and "sections" in data:
            return data
        elif isinstance(data, dict) and "problems" in data:
            # Old format - wrap in single section
            return {"sections": [{"title": "Practice Problems", "problems": data["problems"]}]}
        elif isinstance(data, list):
            # Direct array - wrap in single section
            return {"sections": [{"title": "Practice Problems", "problems": data}]}
    except json.JSONDecodeError:
        pass

    # Try to extract JSON object from markdown
    json_match = re.search(r'\{[\s\S]*\}', content)
    if json_match:
        try:
            data = json.loads(json_match.group())
            if "sections" in data:
                return data
        except json.JSONDecodeError:
            pass

    # Try to extract JSON array from markdown
    json_match = re.search(r'\[[\s\S]*\]', content)
    if json_match:
        try:
            problems = json.loads(json_match.group())
            return {"sections": [{"title": "Practice Problems", "problems": problems}]}
        except json.JSONDecodeError:
            pass

    raise GenerationError(
        "The AI response could not be parsed as a problem set. "
        "Retry the generation; if this keeps happening, try a different model."
    )


async def generate_with_openai(
    api_key: str,
    topics: list[tuple[Unit, Topic]],
    problem_count: int,
    model: str,
) -> dict:
    """Generate problems using the OpenAI API."""
    import openai
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=api_key)

    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(topics, problem_count)},
            ],
            temperature=0.7,
            response_format={"type": "json_object"},
        )
    except openai.AuthenticationError as e:
        raise ProviderAuthError(
            "OpenAI rejected your API key. Run 'bcpractice setup' to update it."
        ) from e
    except openai.RateLimitError as e:
        raise ProviderRateLimitError(
            "OpenAI rate limit or quota reached. Check your OpenAI billing or retry later."
        ) from e
    except openai.NotFoundError as e:
        raise GenerationError(
            f"OpenAI model '{model}' is not available on your account. "
            "Run 'bcpractice setup' to pick a different model."
        ) from e
    except openai.APIConnectionError as e:
        raise GenerationError("Could not reach the OpenAI API. Check your connection.") from e

    content = response.choices[0].message.content
    return parse_ai_response(content)


async def generate_with_anthropic(
    api_key: str,
    topics: list[tuple[Unit, Topic]],
    problem_count: int,
    model: str,
) -> dict:
    """Generate problems using the Anthropic API."""
    import anthropic
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic(api_key=api_key)

    try:
        response = await client.messages.create(
            model=model,
            max_tokens=16000,
            thinking={"type": "disabled"},
            system=SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": build_user_prompt(topics, problem_count)},
            ],
        )
    except anthropic.AuthenticationError as e:
        raise ProviderAuthError(
            "Anthropic rejected your API key. Run 'bcpractice setup' to update it."
        ) from e
    except anthropic.RateLimitError as e:
        raise ProviderRateLimitError(
            "Anthropic rate limit reached. Wait a minute and retry."
        ) from e
    except anthropic.NotFoundError as e:
        raise GenerationError(
            f"Anthropic model '{model}' is not available on your account. "
            "Run 'bcpractice setup' to pick a different model."
        ) from e
    except anthropic.APIStatusError as e:
        if getattr(e, "type", None) == "billing_error":
            raise ProviderBillingError(
                "Anthropic reports a billing problem. Check your account at "
                "platform.claude.com."
            ) from e
        raise GenerationError(f"Anthropic API error: {getattr(e, 'message', e)}") from e
    except anthropic.APIConnectionError as e:
        raise GenerationError("Could not reach the Anthropic API. Check your connection.") from e

    content = next((b.text for b in response.content if b.type == "text"), "")
    if not content:
        raise GenerationError("The model returned no text output. Retry the generation.")
    return parse_ai_response(content)


def _raise_for_claude_code_error(message) -> None:
    """Map an error ResultMessage from the Claude Code runtime to a typed error."""
    parts = []
    if getattr(message, "result", None):
        parts.append(str(message.result))
    if getattr(message, "errors", None):
        parts.extend(str(e) for e in message.errors)
    detail = " ".join(parts) or f"error subtype: {message.subtype}"
    lowered = detail.lower()
    status = getattr(message, "api_error_status", None)

    if status == 401 or "not logged in" in lowered or "authentication" in lowered \
            or "invalid api key" in lowered or "/login" in lowered:
        raise ProviderAuthError(
            "Claude Code is not signed in. Run 'claude /login' to sign in with your "
            "Claude account, then retry."
        )
    if status == 402 or "usage limit" in lowered or "billing" in lowered:
        raise ProviderBillingError(
            "Your Claude plan usage limit has been reached. Wait for it to reset, "
            "or upgrade your plan."
        )
    if status == 429 or "rate limit" in lowered:
        raise ProviderRateLimitError("Claude rate limit reached. Wait a few minutes and retry.")
    raise GenerationError(f"Claude Code error: {detail}")


async def generate_with_claude_code(
    topics: list[tuple[Unit, Topic]],
    problem_count: int,
    model: str,
) -> dict:
    """Generate problems through the Claude Code runtime (Claude account auth)."""
    from claude_agent_sdk import (
        ClaudeAgentOptions,
        CLIConnectionError,
        CLIJSONDecodeError,
        CLINotFoundError,
        ProcessError,
        ResultMessage,
        query,
    )

    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        tools=[],
        max_turns=1,
        model=model,
        permission_mode="dontAsk",
    )

    result_message = None
    try:
        async for message in query(
            prompt=build_user_prompt(topics, problem_count),
            options=options,
        ):
            if isinstance(message, ResultMessage):
                result_message = message
    except CLINotFoundError as e:
        raise GenerationError(
            "The Claude Code runtime was not found. Reinstall bcpractice, or run "
            "'bcpractice setup' to switch to an API key."
        ) from e
    except (ProcessError, CLIConnectionError, CLIJSONDecodeError) as e:
        raise GenerationError(f"The Claude Code runtime failed: {e}") from e

    if result_message is None:
        raise GenerationError(
            "Claude returned no result. Run 'bcpractice status' to check your setup."
        )
    if result_message.is_error:
        _raise_for_claude_code_error(result_message)
    if not result_message.result:
        raise GenerationError(
            "Claude returned an empty result. Retry the generation."
        )
    return parse_ai_response(result_message.result)


def validate_openai_key(api_key: str) -> str | None:
    """Check an OpenAI key with a free API call. Returns an error message or None."""
    import openai
    from openai import OpenAI

    try:
        OpenAI(api_key=api_key).models.list()
    except openai.AuthenticationError:
        return (
            "OpenAI rejected this key. Check for typos, or create a new key at "
            "platform.openai.com/api-keys."
        )
    except openai.APIConnectionError:
        return "Could not reach the OpenAI API. Check your connection and retry."
    except openai.APIStatusError as e:
        return f"OpenAI returned an error while validating the key: {getattr(e, 'message', e)}"
    return None


def validate_anthropic_key(api_key: str) -> str | None:
    """Check an Anthropic key with a free API call. Returns an error message or None."""
    import anthropic

    try:
        anthropic.Anthropic(api_key=api_key).models.list()
    except anthropic.AuthenticationError:
        return (
            "Anthropic rejected this key. Check for typos, or create a new key at "
            "platform.claude.com/settings/keys."
        )
    except anthropic.APIConnectionError:
        return "Could not reach the Anthropic API. Check your connection and retry."
    except anthropic.APIStatusError as e:
        return f"Anthropic returned an error while validating the key: {getattr(e, 'message', e)}"
    return None


async def validate_claude_code(model: str = "sonnet") -> str | None:
    """Check Claude Code auth with a minimal query. Returns an error message or None."""
    from claude_agent_sdk import (
        ClaudeAgentOptions,
        CLIConnectionError,
        CLIJSONDecodeError,
        CLINotFoundError,
        ProcessError,
        ResultMessage,
        query,
    )

    options = ClaudeAgentOptions(
        tools=[],
        max_turns=1,
        model=model,
        permission_mode="dontAsk",
    )

    # Drain the stream fully instead of returning mid-iteration; an early return
    # closes the SDK's async generator while it is still running and triggers a
    # noisy RuntimeError on cleanup.
    outcome: str | None = "Claude Code returned no result."
    try:
        async for message in query(
            prompt="Reply with the single word OK.",
            options=options,
        ):
            if isinstance(message, ResultMessage):
                if message.is_error:
                    try:
                        _raise_for_claude_code_error(message)
                    except GenerationError as e:
                        outcome = str(e)
                else:
                    outcome = None
    except CLINotFoundError:
        return "The Claude Code runtime was not found. Reinstall bcpractice and retry."
    except (ProcessError, CLIConnectionError, CLIJSONDecodeError) as e:
        return f"The Claude Code runtime failed: {e}"
    return outcome


async def generate_problems(
    config: Config,
    topics: list[tuple[Unit, Topic]],
    length: str,
    model_override: str | None = None,
) -> list[Section]:
    """Generate problems using the configured AI provider."""
    problem_count = get_problem_count(length)
    provider = config.effective_provider()
    model = model_override or config.effective_model()

    # Generate raw response from AI
    if provider == "claude-code":
        raw_response = await generate_with_claude_code(topics, problem_count, model)
    elif provider == "openai":
        api_key = config.get_api_key()
        if not api_key:
            raise ProviderAuthError("No OpenAI API key configured. Run 'bcpractice setup'.")
        raw_response = await generate_with_openai(api_key, topics, problem_count, model)
    elif provider == "anthropic":
        api_key = config.get_api_key()
        if not api_key:
            raise ProviderAuthError("No Anthropic API key configured. Run 'bcpractice setup'.")
        raw_response = await generate_with_anthropic(api_key, topics, problem_count, model)
    else:
        raise GenerationError("No provider configured. Run 'bcpractice setup' first.")

    # Convert to our data structures
    sections = []
    problem_number = 1

    for raw_section in raw_response.get("sections", []):
        problems = []

        for raw in raw_section.get("problems", []):
            parts = None
            if raw.get("parts"):
                parts = [
                    {
                        "label": p.get("label", chr(ord("a") + i)),
                        "content": p.get("content", ""),
                    }
                    for i, p in enumerate(raw["parts"])
                ]

            # Handle graph generation from structured data
            tikz_graph = None

            if raw.get("graph") and isinstance(raw["graph"], dict):
                graph_data = raw["graph"]
                graph_type = graph_data.get("type", "")
                # Build kwargs from graph data, excluding "type"
                kwargs = {k: v for k, v in graph_data.items() if k != "type"}
                # Convert list points to tuples if needed
                if "points" in kwargs and kwargs["points"]:
                    kwargs["points"] = [tuple(p) for p in kwargs["points"]]
                if "f_points" in kwargs and kwargs["f_points"]:
                    kwargs["f_points"] = [tuple(p) for p in kwargs["f_points"]]
                if "v_points" in kwargs and kwargs["v_points"]:
                    kwargs["v_points"] = [tuple(p) for p in kwargs["v_points"]]
                # Convert x_range/y_range from list to tuple
                if "x_range" in kwargs and kwargs["x_range"]:
                    kwargs["x_range"] = tuple(kwargs["x_range"])
                if "y_range" in kwargs and kwargs["y_range"]:
                    kwargs["y_range"] = tuple(kwargs["y_range"])
                # Generate TikZ from template
                try:
                    tikz_graph = generate_graph(graph_type, **kwargs)
                except Exception:
                    pass  # Skip graph on error
            elif raw.get("tikz_graph"):
                # Fallback to raw tikz if provided (legacy)
                tikz_graph = raw["tikz_graph"]

            problems.append(Problem(
                number=problem_number,
                title=raw.get("title", f"Problem {problem_number}"),
                points=raw.get("points", 4),
                content=raw.get("content", ""),
                parts=parts,
                tikz_graph=tikz_graph,
            ))
            problem_number += 1

        if problems:
            total_points = sum(p.points for p in problems)
            sections.append(Section(
                title=raw_section.get("title", "Practice Problems"),
                subtitle=None,
                points=total_points,
                problems=problems,
            ))

    # Fallback if no sections were created
    if not sections:
        sections.append(Section(
            title="Practice Problems",
            subtitle=None,
            points=0,
            problems=[],
        ))

    return sections


def generate_topics_header(topics: list[tuple[Unit, Topic]]) -> str:
    """Generate a short header describing the topics."""
    units = set(unit.number for unit, _ in topics)
    if len(units) == 1:
        unit_num = list(units)[0]
        return f"Unit {unit_num}"
    elif len(units) <= 3:
        return "Units " + ", ".join(str(u) for u in sorted(units))
    else:
        return "Mixed Topics"


def generate_topics_subtitle(topics: list[tuple[Unit, Topic]]) -> str:
    """Generate a clean subtitle describing the unit focus."""
    units = {}
    for unit, _ in topics:
        if unit.number not in units:
            units[unit.number] = unit.name

    if len(units) == 1:
        # Single unit - use the unit name
        unit_num = list(units.keys())[0]
        unit_name = units[unit_num]
        return f"Unit {unit_num}: {unit_name}"
    elif len(units) <= 3:
        # Multiple units - list them
        unit_strs = [f"Unit {num}" for num in sorted(units.keys())]
        return " \\& ".join(unit_strs)
    else:
        # Many units
        return "Comprehensive Review"
