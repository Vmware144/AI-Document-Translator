import re
from typing import TypedDict


class DocumentBlock(TypedDict, total=False):
    type: str
    text: str
    rows: list[list[str]]


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_table_separator(line: str, column_count: int) -> bool:
    cells = _table_cells(line)
    return len(cells) == column_count and all(
        re.fullmatch(r":?-{3,}:?", cell) for cell in cells
    )


def parse_markdown_blocks(markdown_text: str) -> list[DocumentBlock]:
    """Parse the Markdown structures emitted by Docling without a full Markdown engine."""
    lines = markdown_text.splitlines()
    blocks: list[DocumentBlock] = []
    index = 0

    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue

        heading = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        bullet = re.match(r"^[-*+]\s+(.+)$", stripped)
        numbered = re.match(r"^\d+[.)]\s+(.+)$", stripped)

        if heading:
            blocks.append(
                {"type": f"heading{len(heading.group(1))}", "text": heading.group(2)}
            )
            index += 1
            continue
        if bullet:
            blocks.append({"type": "bullet", "text": bullet.group(1)})
            index += 1
            continue
        if numbered:
            blocks.append({"type": "numbered", "text": numbered.group(1)})
            index += 1
            continue

        if "|" in stripped and index + 1 < len(lines):
            header = _table_cells(stripped)
            if header and _is_table_separator(lines[index + 1], len(header)):
                rows = [header]
                table_index = index + 2
                while table_index < len(lines) and lines[table_index].strip():
                    row = _table_cells(lines[table_index])
                    if len(row) != len(header):
                        break
                    rows.append(row)
                    table_index += 1
                blocks.append({"type": "table", "rows": rows})
                index = table_index
                continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines) and lines[index].strip():
            next_line = lines[index].strip()
            if re.match(r"^(#{1,3})\s+|^[-*+]\s+|^\d+[.)]\s+", next_line):
                break
            if "|" in next_line and index + 1 < len(lines):
                possible_header = _table_cells(next_line)
                if possible_header and _is_table_separator(
                    lines[index + 1], len(possible_header)
                ):
                    break
            paragraph_lines.append(next_line)
            index += 1
        blocks.append({"type": "paragraph", "text": "\n".join(paragraph_lines)})

    return blocks


def blocks_to_markdown(blocks: list[DocumentBlock]) -> str:
    """Rebuild editable Markdown while retaining each translated block type."""
    rendered: list[tuple[str, str]] = []
    number = 1
    previous_type = ""

    for block in blocks:
        block_type = block.get("type", "paragraph")
        if block_type.startswith("heading"):
            level = int(block_type[-1])
            rendered.append((block_type, f"{'#' * level} {block.get('text', '')}"))
        elif block_type == "bullet":
            rendered.append((block_type, f"- {block.get('text', '')}"))
        elif block_type == "numbered":
            if previous_type != "numbered":
                number = 1
            rendered.append((block_type, f"{number}. {block.get('text', '')}"))
            number += 1
        elif block_type == "table":
            rows = block.get("rows", [])
            if not rows:
                continue
            table_lines = [
                "| " + " | ".join(rows[0]) + " |",
                "| " + " | ".join("---" for _ in rows[0]) + " |",
                *("| " + " | ".join(row) + " |" for row in rows[1:]),
            ]
            rendered.append((block_type, "\n".join(table_lines)))
        else:
            rendered.append((block_type, block.get("text", "")))
        previous_type = block_type

    output = ""
    previous_rendered_type = ""
    for block_type, part in rendered:
        if not part.strip():
            continue
        separator = "\n" if block_type == previous_rendered_type and block_type in {
            "bullet",
            "numbered",
        } else "\n\n"
        output = f"{output}{separator if output else ''}{part}"
        previous_rendered_type = block_type
    return output
