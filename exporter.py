import re
from io import BytesIO

from docx import Document


def _is_table_separator(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def create_editable_docx(markdown_text: str, target_language: str) -> bytes:
    """Convert common Markdown blocks to a simple, fully editable DOCX."""
    document = Document()
    document.add_heading("Translated Document", level=0)
    document.add_paragraph(f"Target language: {target_language}")

    lines = markdown_text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        heading = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        bullet = re.match(r"^[-*+]\s+(.+)$", stripped)
        numbered = re.match(r"^\d+[.)]\s+(.+)$", stripped)

        if heading:
            document.add_heading(heading.group(2), level=min(len(heading.group(1)), 9))
            index += 1
        elif bullet:
            document.add_paragraph(bullet.group(1), style="List Bullet")
            index += 1
        elif numbered:
            document.add_paragraph(numbered.group(1), style="List Number")
            index += 1
        elif "|" in stripped and index + 1 < len(lines):
            header_cells = _table_cells(stripped)
            separator_cells = _table_cells(lines[index + 1])
            if len(header_cells) == len(separator_cells) and _is_table_separator(separator_cells):
                rows = [header_cells]
                index += 2
                while index < len(lines) and "|" in lines[index] and lines[index].strip():
                    cells = _table_cells(lines[index])
                    if len(cells) != len(header_cells):
                        break
                    rows.append(cells)
                    index += 1
                table = document.add_table(rows=len(rows), cols=len(header_cells))
                table.style = "Table Grid"
                for row_index, row in enumerate(rows):
                    for column_index, value in enumerate(row):
                        table.cell(row_index, column_index).text = value
            else:
                document.add_paragraph(stripped)
                index += 1
        else:
            paragraph_lines = [stripped]
            index += 1
            while index < len(lines) and lines[index].strip():
                next_line = lines[index].strip()
                if re.match(r"^(#{1,6})\s+|^[-*+]\s+|^\d+[.)]\s+", next_line):
                    break
                paragraph_lines.append(next_line)
                index += 1
            document.add_paragraph("\n".join(paragraph_lines))

    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output.getvalue()
