"""Static HTML templates; all substitutions except generated rows are escaped."""
from pathlib import Path
from string import Template

FIELDS = ("name", "designation", "material", "blank", "rows", "revision", "passport_revision",
          "title_block", "stock_fields", "page", "pages")
SHEET_START = "<!-- sheet -->"
SHEET_END = "<!-- /sheet -->"
TEMPLATES = Path(__file__).with_name("templates")


def print_style() -> str:
    return (TEMPLATES / "print.css").read_text(encoding="utf-8")


def builtin_template() -> str:
    return (TEMPLATES / "route.html").read_text(encoding="utf-8").replace("$print_style", print_style())


def check_template(html: str) -> None:
    if not html.strip() or len(html.encode("utf-8")) > 64_000:
        raise ValueError("template must contain 1..64000 UTF-8 bytes")
    template = Template(html)
    if not template.is_valid():
        raise ValueError("invalid placeholder syntax; use $name or ${name}, and $$ for a literal dollar")
    unknown = set(template.get_identifiers()) - set(FIELDS)
    if unknown:
        raise ValueError(f"unknown placeholders: {', '.join(sorted(unknown))}; allowed: {', '.join(FIELDS)}")
    if SHEET_START in html or SHEET_END in html:
        _, start, rest = html.partition(SHEET_START)
        sheet, end, _ = rest.partition(SHEET_END)
        if not start or not end or html.count(start) != 1 or html.count(end) != 1 or "rows" not in Template(sheet).get_identifiers():
            raise ValueError("use one sheet block containing $rows")
    if "rows" not in template.get_identifiers():
        raise ValueError("template must include $rows to display the route operations")
