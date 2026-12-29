"""Rebuild table rows from PyMuPDF word positions."""


def _reconstruct_tables_from_words(
    words: list[tuple],
    *,
    y_tolerance: float = 4.0,
    min_cols: int = 4,
    min_rows: int = 2,
) -> list[list[list[str]]]:
    """Reconstruct table-like rows using PyMuPDF word bounding-box coordinates."""
    if not words:
        return []

    # Group words into horizontal lines by y0 coordinate
    sorted_words = sorted(words, key=lambda w: (round(w[1] / y_tolerance), w[0]))
    lines: list[list[tuple]] = []
    for w in sorted_words:
        if not lines or abs(w[1] - lines[-1][0][1]) > y_tolerance:
            lines.append([w])
        else:
            lines[-1].append(w)

    # Split each line into cells separated by horizontal gaps > 12pt
    candidate_rows: list[list[str]] = []
    for line in lines:
        line_sorted = sorted(line, key=lambda w: w[0])
        cells: list[str] = []
        current_tokens: list[str] = [line_sorted[0][4]]
        prev_x1 = line_sorted[0][2]
        for w in line_sorted[1:]:
            gap = w[0] - prev_x1
            if gap > 12.0:
                cells.append(" ".join(current_tokens).strip())
                current_tokens = [w[4]]
            else:
                current_tokens.append(w[4])
            prev_x1 = w[2]
        cells.append(" ".join(current_tokens).strip())
        if len(cells) >= min_cols:
            candidate_rows.append(cells)

    if len(candidate_rows) < min_rows:
        return []
    return [candidate_rows]
