"""Test that all skill directories have the expected structure."""

from __future__ import annotations

import pathlib
import re

import pytest

SKILLS_DIR = pathlib.Path(__file__).parent.parent / "src" / "dcc_mcp_blender" / "skills"
SKILLS_INDEX = SKILLS_DIR / "SKILLS_INDEX.md"

# Controlled vocabulary for ``metadata.dcc-mcp.layer``.
#
# The values mirror the ``LAYER_*`` constants in dcc-mcp-core
# ``crates/dcc-mcp-skills/src/catalog/scoring.rs``, which multiplies the BM25
# score by a per-layer coefficient. ``domain`` and an unset layer both carry a
# 1.00 multiplier, so backfilling ``layer: domain`` is rank-neutral.
ALLOWED_LAYERS = frozenset({"domain", "infrastructure", "thin-harness", "example"})

# Bundled Blender skills are domain skills except the two infrastructure ones
# (scripting escape hatch and extension installation), which are penalised on
# purpose so typed domain skills win recall. Never ship ``example`` here.
EXPECTED_LAYER_BY_SKILL = {
    "blender-extensions": "infrastructure",
    "blender-scripting": "infrastructure",
}
DEFAULT_LAYER = "domain"

# Controlled vocabulary for ``metadata.dcc-mcp.stage``: the coarse
# progressive-loading phase a skill belongs to. Derived from the SKILLS_INDEX
# "Stage Map" plus the stages already merged into the front matter.
ALLOWED_STAGES = frozenset(
    {
        "bootstrap",
        "scene",
        "authoring",
        "lookdev",
        "animation",
        "simulation",
        "render",
        "interchange",
        "import",
        "pipeline",
        "validation",
        "diagnostics",
    }
)

# Controlled vocabulary for ``metadata.dcc-mcp.domain`` and
# ``metadata.dcc-mcp.recall-context.domain``: the 10 canonical Blender domains
# documented once in ``SKILLS_INDEX.md``.
ALLOWED_DOMAINS = frozenset(
    {
        "scene",
        "modeling",
        "character",
        "animation",
        "simulation",
        "lookdev",
        "render",
        "interchange",
        "pipeline",
        "diagnostics",
    }
)

CANONICAL_DOMAIN_LABELS = (
    "Scene and organization",
    "Modeling and geometry",
    "Character and grooming",
    "Animation and rigging",
    "Simulation",
    "Materials and lookdev",
    "Camera, lighting, and rendering",
    "Interchange and assets",
    "Pipeline and validation",
    "Diagnostics and automation",
)

# Escape-hatch skills must opt in explicitly and stay last in task chains and
# the SKILLS_INDEX Stage Map.
ESCAPE_HATCH_SKILLS = frozenset({"blender-scripting"})

_FRONTMATTER_RE = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.DOTALL)
# `metadata:` has to sit at column 0. An indented `metadata:` belongs to
# whichever mapping owns that indent, so it is never the block that
# dcc-mcp-core reads and must not anchor the taxonomy lookup. The trailing
# `(?:#.*)?` keeps the anchor working when the key carries an end-of-line
# comment (`metadata: # taxonomy`): YAML ignores that comment, so the block it
# opens is still the one dcc-mcp-core scores.
_METADATA_RE = re.compile(r"^metadata:[ \t]*(?:#.*)?$", re.MULTILINE)
# Indentation is matched with [ \t] rather than \s so an indent group can never
# swallow the preceding newline, which inflates its length and drops the key.
_SCALAR_RE = re.compile(
    r"^(?P<indent>[ \t]+)(?P<key>[A-Za-z_][A-Za-z0-9_-]*):[ \t]*(?P<value>\S+)[ \t]*$", re.MULTILINE
)

EXPECTED_SKILLS = [
    "blender-scene",
    "blender-objects",
    "blender-mesh",
    "blender-materials",
    "blender-render",
    "blender-render-farm",
    "blender-scripting",
    "blender-animation",
    "blender-lighting",
    "blender-camera",
    "blender-collection",
    "blender-geometry",
    "blender-shader-nodes",
    "blender-geometry-nodes",
    "blender-physics",
    "blender-import-to-scene",
]


def test_expected_skills_exist():
    """All expected skill directories should exist."""
    for skill in EXPECTED_SKILLS:
        skill_dir = SKILLS_DIR / skill
        assert skill_dir.is_dir(), f"Missing skill directory: {skill}"


def test_each_skill_has_skill_md():
    """Every skill directory must contain a SKILL.md."""
    for skill_dir in SKILLS_DIR.iterdir():
        if skill_dir.is_dir():
            skill_md = skill_dir / "SKILL.md"
            assert skill_md.exists(), f"Missing SKILL.md in {skill_dir.name}"


def test_each_skill_has_scripts_dir():
    """Every skill directory must contain a scripts/ subdirectory."""
    for skill_dir in SKILLS_DIR.iterdir():
        if skill_dir.is_dir():
            scripts = skill_dir / "scripts"
            assert scripts.is_dir(), f"Missing scripts/ in {skill_dir.name}"


def test_scripts_have_main_entry():
    """Every script should define a main() function and skill_entry decorator."""
    errors = []
    for skill_dir in SKILLS_DIR.iterdir():
        if not skill_dir.is_dir():
            continue
        for script in (skill_dir / "scripts").glob("*.py"):
            text = script.read_text(encoding="utf-8")
            if "def main(" not in text:
                errors.append(f"{skill_dir.name}/{script.name}: missing main() function")
            if "skill_entry" not in text:
                errors.append(f"{skill_dir.name}/{script.name}: missing @skill_entry decorator")

    if errors:
        assert False, "Script structure errors:\n" + "\n".join(f"  - {e}" for e in errors)


def test_skills_index_mentions_every_bundled_skill():
    """The bundled skill index should stay in sync with skill directories."""
    text = SKILLS_INDEX.read_text(encoding="utf-8")
    indexed = set(re.findall(r"\| `(?P<name>blender-[a-z0-9-]+)` \|", text))
    actual = {path.name for path in SKILLS_DIR.iterdir() if path.is_dir()}

    assert indexed == actual


def _bundled_skill_dirs() -> list[pathlib.Path]:
    """Every bundled skill directory, sorted for stable failure output."""
    return sorted((path for path in SKILLS_DIR.iterdir() if path.is_dir()), key=lambda path: path.name)


def _indent_width(line: str) -> int:
    """Number of leading spaces/tabs on ``line``."""
    return len(line) - len(line.lstrip(" \t"))


def _strip_comment(line: str) -> str:
    """Return ``line`` without its trailing YAML comment.

    ``#`` only opens a comment at the start of a line or after a space/tab, and
    never inside a quoted scalar, so ``description: "rank #1"`` keeps its ``#``
    while ``dcc-mcp: # taxonomy`` collapses to ``dcc-mcp:``. A comment-only line
    becomes an empty line instead of disappearing: the scanners below key off
    line positions, so dropping lines would shift them.

    A quoted scalar ends at the first *unescaped* quote of the same kind: in a
    double-quoted scalar a backslash escapes the next character, so ``\"`` is a
    literal quote, and in a single-quoted scalar a quote is escaped by doubling
    it, so ``''`` is a literal quote. Closing on an escaped quote ends the
    scalar early and lets a ``#`` inside the value open a comment.
    """
    quote = ""
    previous = ""
    escaped = False
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if escaped:
                # Already consumed by the backslash that escaped it, so it can
                # never delimit the scalar.
                escaped = False
            elif char == "\\" and quote == '"':
                escaped = True
            elif char == quote == "'" and line[index + 1 : index + 2] == "'":
                # A doubled single quote is one literal quote: eat the pair.
                index += 1
            elif char == quote:
                quote = ""
        elif char in "\"'":
            # A quote only opens a scalar at the start of a value; a mid-word
            # apostrophe (`blender's`) stays plain text.
            if previous in (" ", "\t"):
                quote = char
        elif char == "#" and (index == 0 or previous in (" ", "\t")):
            return line[:index]
        previous = char
        index += 1
    return line


def _strip_comments(lines: list[str]) -> list[str]:
    """Return ``lines`` with every YAML comment stripped, one entry per input line.

    Idempotent, so a scanner may run it on lines another scanner already cleaned
    without changing the result.
    """
    return [_strip_comment(line) for line in lines]


def _nested_block(lines: list[str], parent_indent: int) -> list[str]:
    """Return the leading run of ``lines`` nested deeper than ``parent_indent``.

    The run stops at the first non-blank line that is not indented deeper than
    the owning key: that line is a sibling or a dedented parent, never a child.

    Comments are stripped first, so a comment-only line — at any indent,
    column 0 included — is blank and cannot end the run. The lines returned
    are stripped too, which is what lets ``_SCALAR_RE`` read a value written as
    ``layer: domain # note``.
    """
    collected = []
    for line in _strip_comments(lines):
        if line.strip() and _indent_width(line) <= parent_indent:
            break
        collected.append(line)
    return collected


def _direct_child_indent(lines: list[str]) -> int:
    """Indent width of the direct children in ``lines``; ``0`` when there are none.

    Every line of a mapping block is indented past its owning key, so a width
    of ``0`` never describes a real child and doubles as "nothing nested here".
    Comments are stripped first: a comment indented shallower than the block is
    not a child and must not define the child indent.
    """
    widths = [_indent_width(line) for line in _strip_comments(lines) if line.strip()]
    return min(widths) if widths else 0


def _find_direct_key(lines: list[str], key: str) -> int:
    """Return the line index of ``key:`` among ``lines``' direct children.

    Returns ``-1`` when the key is absent, and also when it only appears
    indented deeper — a grandchild is not a direct child of the mapping that
    owns ``lines``, and matching it would let a nested decoy stand in for the
    real field.

    Comments are stripped first, so ``dcc-mcp: # taxonomy`` still counts as the
    ``dcc-mcp:`` child.
    """
    child_indent = _direct_child_indent(lines)
    for index, line in enumerate(_strip_comments(lines)):
        if _indent_width(line) == child_indent and line.strip() == key + ":":
            return index
    return -1


def _frontmatter_dcc_mcp_lines(skill_md: pathlib.Path) -> tuple[str, list[str]]:
    """Return ``(front_matter_body, metadata.dcc-mcp child lines)``."""
    text = skill_md.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    assert match, "%s has no YAML front matter" % skill_md

    body = match.group("body")
    metadata_match = _METADATA_RE.search(body)
    assert metadata_match, "%s front matter has no top-level 'metadata' mapping" % skill_md

    metadata_lines = _nested_block(body[metadata_match.end() :].splitlines(), 0)
    dcc_mcp_index = _find_direct_key(metadata_lines, "dcc-mcp")
    assert dcc_mcp_index >= 0, "%s front matter has no 'metadata.dcc-mcp' mapping" % skill_md

    dcc_mcp_lines = _nested_block(metadata_lines[dcc_mcp_index + 1 :], _direct_child_indent(metadata_lines))
    return body, dcc_mcp_lines


def _frontmatter_skill(skill_md: pathlib.Path) -> dict[str, str]:
    """Return the ``metadata.dcc-mcp`` scalar keys declared in a SKILL.md.

    The lookup is anchored twice: first on the top-level ``metadata:`` key,
    then on its **direct** ``dcc-mcp:`` child. A ``dcc-mcp:`` mapping parked
    anywhere else — under a sibling key, or on an indented line inside a folded
    ``description`` scalar — therefore cannot declare ``layer`` / ``stage`` and
    satisfy the taxonomy assertions without those fields existing where
    dcc-mcp-core reads them.

    Deliberately regex/indent based (no PyYAML import) so the assertion runs on
    any interpreter, including the Python 3.7 lane, without a Blender host.
    """
    _, dcc_mcp_lines = _frontmatter_dcc_mcp_lines(skill_md)
    child_indent = _direct_child_indent(dcc_mcp_lines)

    return {
        match_key.group("key"): match_key.group("value")
        for match_key in _SCALAR_RE.finditer("\n".join(dcc_mcp_lines))
        if len(match_key.group("indent")) == child_indent
    }


def _frontmatter_top_level_name(skill_md: pathlib.Path) -> str:
    """Return the top-level ``name`` scalar declared in a SKILL.md."""
    text = skill_md.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    assert match, "%s has no YAML front matter" % skill_md

    for line in _strip_comments(match.group("body").splitlines()):
        if _indent_width(line) == 0 and line.startswith("name:"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return ""


def _frontmatter_recall_context(skill_md: pathlib.Path) -> dict[str, str]:
    """Return scalar fields under ``metadata.dcc-mcp.recall-context``."""
    _, dcc_mcp_lines = _frontmatter_dcc_mcp_lines(skill_md)
    rc_index = _find_direct_key(dcc_mcp_lines, "recall-context")
    if rc_index < 0:
        return {}
    rc_lines = _nested_block(dcc_mcp_lines[rc_index + 1 :], _direct_child_indent(dcc_mcp_lines))
    child_indent = _direct_child_indent(rc_lines)
    return {
        match_key.group("key"): match_key.group("value")
        for match_key in _SCALAR_RE.finditer("\n".join(rc_lines))
        if len(match_key.group("indent")) == child_indent
    }


def _frontmatter_search_aliases(skill_md: pathlib.Path) -> list[str]:
    """Return ``metadata.dcc-mcp.search-aliases`` items (flow or block style)."""
    _, dcc_mcp_lines = _frontmatter_dcc_mcp_lines(skill_md)
    child_indent = _direct_child_indent(dcc_mcp_lines)
    for index, line in enumerate(_strip_comments(dcc_mcp_lines)):
        if _indent_width(line) != child_indent:
            continue
        stripped = line.strip()
        if not stripped.startswith("search-aliases:"):
            continue
        raw_value = stripped.split(":", 1)[1].strip()
        if raw_value.startswith("[") and raw_value.endswith("]"):
            inner = raw_value[1:-1].strip()
            if not inner:
                return []
            return [item.strip().strip("\"'") for item in inner.split(",") if item.strip().strip("\"'")]
        if raw_value:
            return [raw_value.strip("\"'")]
        items = []
        block = _nested_block(dcc_mcp_lines[index + 1 :], child_indent)
        for item_line in block:
            item_stripped = item_line.strip()
            if item_stripped.startswith("- "):
                value = item_stripped[2:].strip().strip("\"'")
                if value:
                    items.append(value)
        return items
    return []


def test_every_skill_declares_layer_and_stage():
    """Every bundled SKILL.md must declare taxonomy ``layer`` and ``stage``."""
    skill_dirs = _bundled_skill_dirs()
    assert skill_dirs, "no bundled skills found under %s" % SKILLS_DIR

    errors = []
    for skill_dir in skill_dirs:
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            errors.append("%s: missing SKILL.md" % skill_dir.name)
            continue
        fields = _frontmatter_skill(skill_md)
        for field in ("layer", "stage"):
            if not fields.get(field):
                errors.append("%s: missing 'metadata.dcc-mcp.%s'" % (skill_dir.name, field))

    assert not errors, "Skill taxonomy errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_layer_and_stage_use_the_controlled_vocabulary():
    """``layer`` / ``stage`` values must match the agreed taxonomy vocabulary."""
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        fields = _frontmatter_skill(skill_md)

        layer = fields.get("layer", "")
        if layer not in ALLOWED_LAYERS:
            errors.append("%s: layer=%r is not one of %s" % (skill_dir.name, layer, ", ".join(sorted(ALLOWED_LAYERS))))

        stage = fields.get("stage", "")
        if stage not in ALLOWED_STAGES:
            errors.append("%s: stage=%r is not one of %s" % (skill_dir.name, stage, ", ".join(sorted(ALLOWED_STAGES))))

    assert not errors, "Skill taxonomy errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_infrastructure_skills_keep_their_ranking_penalty():
    """Only the escape-hatch/install skills may declare a penalised layer.

    ``domain`` scores the same as an unset layer, so backfilling it is safe.
    Marking a domain skill as ``infrastructure`` (0.35) or ``thin-harness``
    (0.20) would silently demote it in skill recall and must stay explicit.
    """
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        fields = _frontmatter_skill(skill_md)
        expected = EXPECTED_LAYER_BY_SKILL.get(skill_dir.name, DEFAULT_LAYER)
        actual = fields.get("layer", "")
        if actual != expected:
            errors.append("%s: layer=%r expected %r" % (skill_dir.name, actual, expected))

    assert not errors, "Skill layer errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_taxonomy_fields_must_live_under_metadata_dcc_mcp(tmp_path):
    """A sibling mapping must not satisfy the taxonomy assertions.

    Guards the front-matter parser: matching four-space scalars anywhere in the
    front matter would let an unrelated mapping declare ``layer`` / ``stage``
    and let the taxonomy tests pass on a SKILL.md that never declares them
    under ``metadata.dcc-mcp``.
    """
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: blender-decoy\n"
        'description: "Decoy skill with taxonomy declared outside dcc-mcp"\n'
        "metadata:\n"
        "  dcc-mcp:\n"
        "    dcc: blender\n"
        '    version: "1.0.0"\n'
        "  decoy:\n"
        "    layer: domain\n"
        "    stage: authoring\n"
        "---\n"
        "\n"
        "# blender-decoy\n",
        encoding="utf-8",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["dcc"] == "blender"
    assert "layer" not in fields
    assert "stage" not in fields


def test_dcc_mcp_mapping_outside_top_level_metadata_is_ignored(tmp_path):
    """A ``dcc-mcp:`` mapping parked outside ``metadata`` must not be read.

    Combines the two ways a decoy can hide from a naive first-match search:
    under an unrelated top-level key, and under an **indented** ``metadata:``
    that only looks like the real one. Both declare ``layer`` / ``stage`` while
    ``metadata.dcc-mcp`` carries neither, so reading either would let the
    taxonomy tests pass on a SKILL.md dcc-mcp-core cannot score.
    """
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: blender-decoy\n"
        'description: "Decoy skill with a dcc-mcp mapping outside the top-level metadata"\n'
        "x-preview:\n"
        "  metadata:\n"
        "    dcc-mcp:\n"
        "      layer: domain\n"
        "      stage: authoring\n"
        "metadata:\n"
        "  dcc-mcp:\n"
        "    dcc: blender\n"
        '    version: "1.0.0"\n'
        "---\n"
        "\n"
        "# blender-decoy\n",
        encoding="utf-8",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["dcc"] == "blender"
    assert "layer" not in fields
    assert "stage" not in fields


def test_indented_dcc_mcp_inside_a_description_scalar_is_ignored(tmp_path):
    """An indented ``dcc-mcp:`` inside a folded ``description`` is prose, not config.

    ``_FRONTMATTER_RE`` is non-greedy, so the description still sits inside the
    front-matter body: an indented ``dcc-mcp:`` written there is text, and only
    appears as a mapping to a line-oriented parser.
    """
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: blender-decoy\n"
        "description: >\n"
        "  Mentions a nested mapping in prose:\n"
        "    dcc-mcp:\n"
        "      layer: domain\n"
        "      stage: authoring\n"
        "metadata:\n"
        "  dcc-mcp:\n"
        "    dcc: blender\n"
        '    version: "1.0.0"\n'
        "---\n"
        "\n"
        "# blender-decoy\n",
        encoding="utf-8",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["dcc"] == "blender"
    assert "layer" not in fields
    assert "stage" not in fields


def test_metadata_without_a_dcc_mcp_child_is_rejected(tmp_path):
    """``metadata`` that never declares ``dcc-mcp`` must fail loudly.

    ``dcc-mcp-preview`` is a near-miss key: prefix matching would accept it and
    then report an empty taxonomy instead of a missing one.
    """
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: blender-decoy\n"
        'description: "Decoy skill whose metadata has no dcc-mcp child"\n'
        "metadata:\n"
        "  source: bundled\n"
        "  dcc-mcp-preview:\n"
        "    layer: domain\n"
        "    stage: authoring\n"
        "---\n"
        "\n"
        "# blender-decoy\n",
        encoding="utf-8",
    )

    with pytest.raises(AssertionError, match="metadata.dcc-mcp"):
        _frontmatter_skill(skill_md)


def test_dcc_mcp_nested_below_metadata_is_rejected(tmp_path):
    """``metadata.catalog.dcc-mcp`` is a grandchild, not ``metadata.dcc-mcp``.

    dcc-mcp-core reads the taxonomy at exactly ``metadata.dcc-mcp``, so a
    mapping nested one level deeper is misplaced and must be reported rather
    than silently adopted.
    """
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: blender-decoy\n"
        'description: "Decoy skill with dcc-mcp nested one level too deep"\n'
        "metadata:\n"
        "  catalog:\n"
        "    dcc-mcp:\n"
        "      layer: domain\n"
        "      stage: authoring\n"
        "---\n"
        "\n"
        "# blender-decoy\n",
        encoding="utf-8",
    )

    with pytest.raises(AssertionError, match="metadata.dcc-mcp"):
        _frontmatter_skill(skill_md)


def _write_front_matter(tmp_path: pathlib.Path, body: str) -> pathlib.Path:
    """Write a throwaway SKILL.md whose front matter is exactly ``body``."""
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text("---\n" + body + "---\n\n# blender-comment-fixture\n", encoding="utf-8")
    return skill_md


def test_comment_stripping_keeps_a_hash_inside_a_quoted_scalar():
    """Only a comment-forming ``#`` is stripped; a literal one is kept.

    ``#`` opens a comment at the start of a line or after a space/tab, but never
    inside a quoted scalar and never mid-token, so values such as
    ``"rank #1"`` or a URL fragment survive intact.
    """
    assert _strip_comment("  dcc-mcp: # taxonomy") == "  dcc-mcp: "
    assert _strip_comment("# column 0 comment") == ""
    assert _strip_comment('  note: "rank #1"') == '  note: "rank #1"'
    assert _strip_comment("  url: https://example.com#anchor") == "  url: https://example.com#anchor"


def test_comment_stripping_consumes_escaped_quotes_in_quoted_scalars():
    """A quoted scalar ends at the first *unescaped* quote of the same kind.

    In a double-quoted scalar a backslash escapes the next character, so ``\\"``
    is a literal quote; in a single-quoted scalar a quote is escaped by doubling
    it, so ``''`` is a literal quote. Closing on the escaped quote ends the
    scalar early, and every ``#`` left after it then opens a comment that
    truncates the value.
    """
    # Double-quoted: `\"` is a literal quote, so the scalar runs to the last `"`
    # and the `#1` inside it is part of the value.
    assert _strip_comment('  note: "say \\" hi #1"') == '  note: "say \\" hi #1"'
    # Single-quoted: `''` is a literal quote, same shape.
    assert _strip_comment("  note: 'say '' hi #1'") == "  note: 'say '' hi #1'"
    # An escaped quote must not reopen the comment scan: the trailing comment is
    # still the only one stripped.
    assert _strip_comment('  layer: "do\\"main" # owner') == '  layer: "do\\"main" '
    # Same value with a `#` past the escaped quote, where closing early truncates.
    assert _strip_comment('  layer: "do\\"main #x" # owner') == '  layer: "do\\"main #x" '
    assert _strip_comment("  layer: 'don''t #x' # owner") == "  layer: 'don''t #x' "
    # An escaped backslash escapes itself, so the quote after it still closes.
    assert _strip_comment('  path: "a\\\\" # real') == '  path: "a\\\\" '


def test_metadata_key_may_carry_an_end_of_line_comment(tmp_path):
    """``metadata: # taxonomy`` must still anchor the taxonomy lookup.

    Regression from PR #217: the anchored parser demanded a bare ``metadata:``
    line, so a trailing comment failed the anchor assertion on a file the
    pre-#217 parser read fine. Comments carry no meaning in YAML, so the anchor
    has to survive one.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture with a commented metadata anchor"\n'
        "metadata: # taxonomy\n"
        "  dcc-mcp:\n"
        "    layer: domain\n"
        "    stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["layer"] == "domain"
    assert fields["stage"] == "authoring"


def test_column_zero_comment_between_metadata_and_dcc_mcp_is_skipped(tmp_path):
    """A column 0 comment above ``dcc-mcp:`` must not end the ``metadata:`` block.

    Regression from PR #217: ``_nested_block`` stopped at the first non-blank line
    that is not indented past ``metadata:``, and a full-line comment at column 0
    is exactly such a line, so the ``dcc-mcp:`` child below it was never found.
    The pre-#217 parser searched the whole body and accepted this file.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture with a column 0 comment inside metadata"\n'
        "metadata:\n"
        "# taxonomy lives below\n"
        "  dcc-mcp:\n"
        "    layer: domain\n"
        "    stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["layer"] == "domain"
    assert fields["stage"] == "authoring"


def test_dcc_mcp_key_may_carry_an_end_of_line_comment(tmp_path):
    """``dcc-mcp: # taxonomy`` counts as the ``dcc-mcp:`` child.

    Pre-existing limitation, recorded here rather than fixed in PR #217: that
    parser required a bare ``dcc-mcp:`` line and rejected this file outright,
    and the pre-#217 parser did the same for its own ``dcc-mcp:`` search. The
    expected behaviour is acceptance — dcc-mcp-core reads the mapping the same
    way with or without the comment -- and the comment-tolerant scanner now
    delivers it.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture with a commented dcc-mcp key"\n'
        "metadata:\n"
        "  dcc-mcp: # taxonomy\n"
        "    layer: domain\n"
        "    stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["layer"] == "domain"
    assert fields["stage"] == "authoring"


def test_layer_value_may_carry_an_end_of_line_comment(tmp_path):
    """``layer: domain # note`` reads as ``domain``, comment excluded.

    Pre-existing limitation, recorded here rather than fixed in PR #217: no
    parser stripped end-of-line comments from scalar lines, so the pre-#217
    parser dropped ``layer`` from this file and the taxonomy tests reported it
    missing. That failure direction is a false FAIL, never a false PASS, but the
    value is unambiguous in YAML, so the scanner now reads it.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture with a commented layer value"\n'
        "metadata:\n"
        "  dcc-mcp:\n"
        "    layer: domain # the layer\n"
        "    stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["layer"] == "domain"
    assert fields["stage"] == "authoring"


def test_comment_indented_shallower_than_the_block_is_skipped(tmp_path):
    """A comment indented shallower than its block must not truncate that block.

    Pre-existing limitation, recorded here rather than fixed in PR #217: the
    block run stopped at the first line not indented past ``dcc-mcp:``, so a
    comment at indent 2 inside a four-space block ended the run and dropped
    every scalar below it — ``stage`` here, while ``layer`` still parsed.
    Comments are not structure, so the run now continues past them.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture with a shallow comment inside the block"\n'
        "metadata:\n"
        "  dcc-mcp:\n"
        "    layer: domain\n"
        "  # stage follows\n"
        "    stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["layer"] == "domain"
    assert fields["stage"] == "authoring"


def test_a_commented_out_taxonomy_field_stays_missing(tmp_path):
    """Comment tolerance must never invent a field.

    The failure direction has to stay "false FAIL": a taxonomy that exists only
    inside a comment must keep failing the taxonomy assertions rather than
    silently satisfying them.
    """
    skill_md = _write_front_matter(
        tmp_path,
        "name: blender-comment-fixture\n"
        'description: "Fixture whose taxonomy is commented out"\n'
        "metadata:\n"
        "  dcc-mcp:\n"
        "    dcc: blender\n"
        "    # layer: thin-harness\n"
        "    # stage: authoring\n",
    )

    fields = _frontmatter_skill(skill_md)

    assert fields["dcc"] == "blender"
    assert "layer" not in fields
    assert "stage" not in fields


def test_skills_index_documents_stage_policy_and_task_chains():
    """The index should include the operational guidance requested by issue #28."""
    text = SKILLS_INDEX.read_text(encoding="utf-8")

    for heading in ("## Stage Map", "## Common Task Chains", "## Loading Guidance"):
        assert heading in text

    for required in (
        "Default-load policy",
        "Side-effect profile",
        "Discovery terms",
        "bootstrap",
        "scene",
        "authoring",
        "interchange",
        "pipeline",
        "diagnostics",
        "escape hatch",
    ):
        assert required in text


def test_skill_names_are_unique_and_match_directories():
    """Every bundled skill must declare a unique top-level name matching its folder."""
    seen = {}
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            errors.append("%s: missing SKILL.md" % skill_dir.name)
            continue
        name = _frontmatter_top_level_name(skill_md)
        if not name:
            errors.append("%s: missing top-level 'name'" % skill_dir.name)
            continue
        if name != skill_dir.name:
            errors.append("%s: name=%r does not match directory name" % (skill_dir.name, name))
        if name in seen:
            errors.append("%s: duplicate skill name %r (also in %s)" % (skill_dir.name, name, seen[name]))
        else:
            seen[name] = skill_dir.name

    assert not errors, "Skill name errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_every_skill_declares_canonical_domain_and_workflow_stage():
    """Every bundled skill must align ``domain``, ``stage``, and ``recall-context``."""
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        fields = _frontmatter_skill(skill_md)
        rc = _frontmatter_recall_context(skill_md)

        domain = fields.get("domain", "")
        if domain not in ALLOWED_DOMAINS:
            errors.append(
                "%s: domain=%r is not one of %s" % (skill_dir.name, domain, ", ".join(sorted(ALLOWED_DOMAINS)))
            )

        rc_domain = rc.get("domain", "")
        if rc_domain != domain:
            errors.append(
                "%s: recall-context.domain=%r does not match metadata.dcc-mcp.domain=%r"
                % (skill_dir.name, rc_domain, domain)
            )

        stage = fields.get("stage", "")
        workflow_stage = rc.get("workflow_stage", "")
        if workflow_stage not in ALLOWED_STAGES:
            errors.append(
                "%s: recall-context.workflow_stage=%r is not one of %s"
                % (skill_dir.name, workflow_stage, ", ".join(sorted(ALLOWED_STAGES)))
            )
        elif workflow_stage != stage:
            errors.append(
                "%s: recall-context.workflow_stage=%r does not match metadata.dcc-mcp.stage=%r"
                % (skill_dir.name, workflow_stage, stage)
            )

    assert not errors, "Skill domain/workflow_stage errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_every_skill_declares_unique_search_aliases():
    """Every bundled skill must declare non-empty, duplicate-free ``search-aliases``."""
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        aliases = _frontmatter_search_aliases(skill_md)
        if not aliases:
            errors.append("%s: missing or empty 'metadata.dcc-mcp.search-aliases'" % skill_dir.name)
            continue
        seen = set()
        for alias in aliases:
            key = alias.strip().lower()
            if key in seen:
                errors.append("%s: duplicate search-alias %r" % (skill_dir.name, alias))
            seen.add(key)

    assert not errors, "Skill search-aliases errors:\n" + "\n".join("  - %s" % error for error in errors)


def test_escape_hatch_skills_are_explicitly_marked():
    """Only designated escape-hatch skills may declare ``escape-hatch: true``."""
    errors = []
    for skill_dir in _bundled_skill_dirs():
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        fields = _frontmatter_skill(skill_md)
        marked = fields.get("escape-hatch", "").lower() == "true"
        expected = skill_dir.name in ESCAPE_HATCH_SKILLS
        if marked != expected:
            errors.append(
                "%s: escape-hatch=%r expected %s"
                % (skill_dir.name, fields.get("escape-hatch", ""), "true" if expected else "unset")
            )

    assert not errors, "Skill escape-hatch errors:\n" + "\n".join("  - %s" % error for error in errors)


def _markdown_section(text: str, heading: str) -> str:
    """Return the body of a level-2 markdown section up to the next ``## `` heading."""
    marker = "## %s" % heading
    start = text.find(marker)
    assert start >= 0, "Missing section %r in SKILLS_INDEX.md" % marker
    rest = text[start + len(marker) :]
    next_heading = rest.find("\n## ")
    return rest if next_heading < 0 else rest[:next_heading]


def test_skills_index_has_ten_domains_no_duplicates_and_escape_hatch_last():
    """``SKILLS_INDEX.md`` must use the 10-domain map, deduplicate rows, and match SKILL.md."""
    text = SKILLS_INDEX.read_text(encoding="utf-8")

    domain_section = _markdown_section(text, "Domain-first map")
    for label in CANONICAL_DOMAIN_LABELS:
        assert "| %s |" % label in domain_section, "Missing canonical domain row: %s" % label

    stage_section = _markdown_section(text, "Stage Map")
    stage_rows = re.findall(
        r"^\| `(?P<name>blender-[a-z0-9-]+)` \| `(?P<domain>[a-z-]+)` \| `(?P<stage>[a-z-]+)` \|",
        stage_section,
        re.MULTILINE,
    )
    row_names = [row[0] for row in stage_rows]
    assert len(row_names) == len(set(row_names)), "Duplicate rows in Stage Map: %r" % row_names
    actual = sorted(path.name for path in _bundled_skill_dirs())
    assert sorted(row_names) == actual
    assert row_names[-1] == "blender-scripting", "blender-scripting must be the last row in Stage Map"

    for name, domain, stage in stage_rows:
        fields = _frontmatter_skill(SKILLS_DIR / name / "SKILL.md")
        assert domain == fields.get("domain"), "%s: SKILLS_INDEX domain %r != SKILL.md %r" % (
            name,
            domain,
            fields.get("domain"),
        )
        assert stage == fields.get("stage"), "%s: SKILLS_INDEX stage %r != SKILL.md %r" % (
            name,
            stage,
            fields.get("stage"),
        )

    chains_section = _markdown_section(text, "Common Task Chains")
    for line in chains_section.splitlines():
        if not line.startswith("| ") or line.startswith("| Task |") or line.startswith("|---"):
            continue
        cells = line.split("|")
        if len(cells) < 3:
            continue
        chain_skills = re.findall(r"`(blender-[a-z0-9-]+)`", cells[2])
        assert len(chain_skills) == len(set(chain_skills)), "Duplicate skill in task chain: %s" % line
        if "blender-scripting" in chain_skills:
            assert chain_skills[-1] == "blender-scripting", "blender-scripting must be last in chain: %s" % line
