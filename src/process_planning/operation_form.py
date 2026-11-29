"""Printable text profile based on GOST 3.1404-86, forms 3 and 2a."""
from html import escape
from importlib.resources import files
from string import Template
from textwrap import wrap

from .templating import print_style

PROFILE_VERSION = "universal-cutting-3-2a/1"
PARAMETERS = (("position", "ПИ"), ("diameter_or_width_mm", "D или B, мм"),
              ("travel_mm", "L, мм"), ("depth_mm", "t, мм"), ("passes", "i"),
              ("feed_mm_rev", "S, мм/об"), ("spindle_rpm", "n, об/мин"), ("speed_m_min", "v, м/мин"))
TOOL_ROLES = {"fixture": "Приспособление", "auxiliary": "Вспомогательный инструмент",
              "cutting": "Режущий инструмент", "measurement": "Средство измерения"}


def value_text(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return str(value).removesuffix(".0").replace(".", ",")
    return str(value)


def norm(time):
    return value_text(time.minutes) if time and time.status == "norm" else ""


def resource_label(rid, resources):
    record = resources.get(rid)
    return f"{rid} {record['name']}" if record else rid


def lines(text, width):
    for paragraph in text.splitlines() or [""]:
        yield from wrap(paragraph, width=width, break_on_hyphens=False) or [""]


def text_rows(mark, text, primary=None, auxiliary=None):
    wrapped = list(lines(text, 86))
    for index, line in enumerate(wrapped):
        cells = f"<td colspan='7'>{escape(line)}</td>"
        for label, time in (("То", primary), ("Тв", auxiliary)):
            minutes = norm(time) if index == len(wrapped) - 1 else ""
            value = f"{label} {minutes}" if minutes else ""
            cells += f"<td class='time'>{escape(value)}</td>"
        yield mark, cells


def step_rows(step, resources):
    yield from text_rows("О", f"{step.id}. {step.text}", step.primary_time, step.auxiliary_time)
    for label, value in (("Требование", step.requirement), ("Контроль", step.control)):
        if value:
            yield from text_rows("О", f"{label}: {value}")
    for role, label in TOOL_ROLES.items():
        tools = [resource_label(tool.resource_id, resources) for tool in step.tools if tool.role == role]
        if tools:
            yield from text_rows("Т", f"{label}: " + ", ".join(tools))
    if step.conditions:
        # Even a long position identifier must fit the physical parameter cell.
        columns = [list(lines(value_text(getattr(step.conditions, key)), 11)) for key, _ in PARAMETERS]
        for i in range(max(map(len, columns))):
            yield "Р", "<td></td>" + "".join(f"<td class='parameter'>{escape(col[i]) if i < len(col) else ''}</td>" for col in columns)


def operation_rows(detail, resources):
    for setup in detail.setups:
        yield from text_rows("О", f"Установ {setup.id}. {setup.description}")
        for label, value in (("Базы", setup.datums), ("Опоры", setup.supports),
                             ("Закрепление", setup.clamping), ("КЭ", setup.sketch_reference)):
            if value:
                yield from text_rows("О", f"{label}: {value}")
        for rid in setup.fixture_ids:
            yield from text_rows("Т", "Приспособление: " + resource_label(rid, resources))
        for step in setup.transitions:
            yield from step_rows(step, resources)


def field_table(rows, overflow):
    html = []
    for row in rows:
        cells = []
        total = sum(span for _, _, span in row)
        for label, value, span in row:
            text = value_text(value)
            # Reserve numbered continuation lines for values wider than a header cell.
            if len(text) > 240 * span // total or len(text.splitlines()) > 1:
                overflow.append((label, text))
                text = f"[{len(overflow)}]"
            cells.append(f"<td style='width:{100 * span / total:.3f}%'><small>{escape(label)}</small>{escape(text)}</td>")
        html.append("<table class='fields'><tr>" + "".join(cells) + "</tr></table>")
    return "".join(html)


def render_form(plan, op, detail, resources, revision):
    number = op.number or op.id
    overflow = []
    title = field_table([
        [("Организация", detail.organization, 2), ("Обозначение детали", plan.part_designation or plan.id, 2),
         ("Обозначение ОК", detail.designation or detail.id, 2), ("Опер.", number, 1)],
        [("Разработал", detail.developer, 1), ("Проверил", detail.reviewer, 1),
         ("Деталь", plan.name, 2), ("Редакция КД", plan.part_revision, 1),
         ("Цех / участок / РМ", " / ".join([detail.workshop, detail.section, detail.workplace]), 2)]], overflow)
    equipment = [resource_label(rid, resources) for rid in op.resource_ids if resources.get(rid, {}).get("kind") == "equipment"]
    metadata = field_table([
        [("Наименование операции", op.name, 78), ("Материал", plan.material, 65), ("Твёрдость", detail.hardness, 28.6),
         ("ЕВ", "кг" if detail.unit_mass_kg or detail.blank_mass_kg else "", 10.4),
         ("МД", detail.unit_mass_kg, 18.2), ("Профиль и размеры", plan.blank, 54.6),
         ("МЗ", detail.blank_mass_kg, 18.2), ("КОИД", detail.simultaneous_parts, 13)],
        [("Оборудование, устройство ЧПУ", ", ".join(equipment), 78), ("Обозначение программы", detail.program, 65),
         ("То, мин", norm(detail.primary_time), 18.2), ("Тв, мин", norm(detail.auxiliary_time), 20.8),
         ("Тпз, мин", norm(detail.setup_time), 18.2), ("Тшт, мин", norm(detail.piece_time), 20.8),
         ("СОЖ", detail.coolant, 65)]], overflow)
    rows = []
    for index, (label, value) in enumerate(overflow, 1):
        rows.extend(text_rows("", f"[{index}] {label}: {value}"))
    rows.extend(operation_rows(detail, resources))
    widths = (13, 109.2, 18.2, 28.6, 23.4, 13, 15.6, 26, 18.2, 20.8)
    columns = "<colgroup>" + "".join(f"<col style='width:{w}mm'>" for w in widths) + "</colgroup>"
    headings = "<tr><th>Р</th><th>Особые указания</th>" + "".join(f"<th>{label}</th>" for _, label in PARAMETERS) + "</tr>"
    pages = []
    offset = 0
    while not pages or offset < len(rows):
        first = not pages
        count = 13 if first else 18
        form = "3" if first else "2а"
        body = []
        for i in range(count):
            mark, cells = rows[offset + i] if offset + i < len(rows) else ("", "<td colspan='9'></td>")
            body.append(f"<tr><td class='mark'>{mark}{i + 1:02}</td>{cells}</tr>")
        pages.append((form, "<div class='title-block'>" + title + "</div>" + (metadata if first else "") +
                      "<table class='lines'>" + columns +
                      headings + "".join(body) + "</table>"))
        offset += count
    sheets = []
    for index, (form, body) in enumerate(pages, 1):
        sheets.append(f"<section class='sheet'><header><b>ОПЕРАЦИОННАЯ КАРТА · Проект</b>"
                      f"<span>ГОСТ 3.1404-86 · Форма {form} САПР</span></header>{body}"
                      f"<footer><b>ОК</b><span>Лист {index} из {len(pages)}</span></footer></section>")
    template = Template(files("process_planning").joinpath("templates/operation.html").read_text(encoding="utf-8"))
    html = template.substitute(title=escape(f"ОК {number} — {plan.name}"), revision=revision,
                               passport=plan.passport_revision, pages="".join(sheets), print_style=print_style())
    return {"media_type": "text/html", "html": html, "pages": len(sheets), "profile_version": PROFILE_VERSION}
