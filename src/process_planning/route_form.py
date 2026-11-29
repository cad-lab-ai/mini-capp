"""Render route data using either paginated sheets or an existing single-table template."""
from html import escape
from itertools import zip_longest
from string import Template
from unicodedata import east_asian_width

from .operation_form import field_table, lines
from .templating import SHEET_END, SHEET_START


def cells(operation):
    return (operation.number or operation.id, operation.name, ", ".join(operation.resource_ids),
            "\n".join(operation.setups + operation.transitions), "\n".join(operation.control),
            "" if operation.time_minutes is None else str(operation.time_minutes))


def row(values):
    return "<tr class='operation'>" + "".join(f"<td>{escape(value)}</td>" for value in values) + "</tr>"


BLANK = "<tr class='blank'>" + "<td>&nbsp;</td>" * 6 + "</tr>"


def wrapped_cell(value, width):
    if any(east_asian_width(char) in ("W", "F") for char in value):
        width //= 2
    return list(lines(value, width))


def sheet_rows(plan, overflow):
    rows = []
    for index, (label, value) in enumerate(overflow, 1):
        rows.extend(f"<tr><td colspan='6'>{escape(line)}</td></tr>"
                    for line in wrapped_cell(f"[{index}] {label}: {value}", 114))
    for op in plan.operations:
        fields = [wrapped_cell(value, width) for value, width in zip(cells(op), (9, 22, 20, 36, 23, 8))]
        for index, values in enumerate(zip_longest(*fields, fillvalue="")):
            starts_sheet = len(rows) >= 13 and (len(rows) - 13) % 18 == 0
            if starts_sheet and index and not values[0]:
                # Keep a continued operation identifiable on a separately printed sheet.
                values = (fields[0][0], *values[1:])
            rows.append(row(values))
    return rows


def route_document(plan, revision, html):
    overflow = []
    title = field_table([
        [("Обозначение детали", plan.part_designation or plan.id, 3), ("Обозначение ТП", plan.id, 3),
         ("Редакция КД", plan.part_revision, 2)],
        [("Разработал", "", 1), ("Проверил", "", 1), ("Деталь", plan.name, 4),
         ("Вид документа", "Маршрутная карта", 2)]], overflow)
    stock = field_table([[("Материал", plan.material, 1), ("Заготовка", plan.blank, 1)]], overflow)
    fields = {"name": escape(plan.name), "designation": escape(plan.id), "material": escape(plan.material),
              "blank": escape(plan.blank), "revision": revision, "passport_revision": plan.passport_revision,
              "title_block": title, "stock_fields": stock, "page": "1", "pages": "1", "rows": ""}
    if SHEET_START not in html:
        rows = [row(cells(op)) for op in plan.operations]
        rows += [BLANK] * max(0, 7 - len(rows))
        return {"html": Template(html).substitute(fields, rows="".join(rows))}
    before, rest = html.split(SHEET_START, 1)
    sheet, after = rest.split(SHEET_END, 1)
    rows = sheet_rows(plan, overflow)
    count = 1 + (max(0, len(rows) - 13) + 17) // 18
    fields["pages"] = str(count)
    sections = []
    start = 0
    for index in range(count):
        capacity = 13 if index == 0 else 18
        page_rows = rows[start:start + capacity]
        page_rows += [BLANK] * (capacity - len(page_rows))
        sections.append(Template(sheet).substitute(fields, page=str(index + 1), rows="".join(page_rows),
                                                   stock_fields=stock if index == 0 else ""))
        start += capacity
    return {"html": Template(before).substitute(fields) + "".join(sections) + Template(after).substitute(fields),
            "pages": count}
