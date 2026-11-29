from process_planning.models import ProcessPlan
from process_planning.route_form import route_document
from process_planning.templating import builtin_template, check_template
from test_store import plan


def test_builtin_route_continuations_and_custom_branding():
    rev = "a" * 40
    record = plan(rev)
    record["operations"][0].update(transitions=["<операция>" + str(i) for i in range(40)])
    template = builtin_template().replace("МАРШРУТНАЯ КАРТА", "ТЕСТОВАЯ МК")
    check_template(template)
    result = route_document(ProcessPlan.model_validate(record), rev, template)
    assert result["pages"] == 3
    html = result["html"]
    assert html.count("ТЕСТОВАЯ МК") == 3 and "Лист 3 из 3" in html
    assert html.count("Оборудование и оснастка") == 3
    assert "&lt;операция&gt;39" in html and "<операция>" not in html
    assert html.count("<!doctype html>") == 1 and html.count("</body>") == 1
    assert "8.5mm" in html and "297mm" in html
    assert html.count("<td>010</td>") == 3
