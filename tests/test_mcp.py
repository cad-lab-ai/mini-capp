import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_real_stdio_roundtrip(tmp_path):
    workspace = tmp_path / "workspace"

    async def run():
        env = dict(os.environ, MINI_CAPP_WORKSPACE=str(workspace))
        params = StdioServerParameters(command=sys.executable, args=["-m", "process_planning.server"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = {t.name: t for t in (await client.list_tools()).tools}
                assert len(tools) == 14
                assert not tools["card_export_pdf"].annotations.destructiveHint
                assert tools["operation_preview"].annotations.readOnlyHint
                assert tools["template_get"].annotations.readOnlyHint
                assert tools["template_edit"].annotations.destructiveHint
                assert tools["inspect"].annotations.readOnlyHint
                assert tools["change_apply"].annotations.destructiveHint
                assert not workspace.exists()
                result = await client.call_tool("catalog_list", {})
                assert result.isError
                assert "workspace not initialized" in result.content[0].text
                assert list(workspace.iterdir()) == []
                result = await client.call_tool("workspace_initialize", {})
                assert not result.isError
                revision = json.loads(result.content[0].text)["revision"]
                assert (workspace / ".git").is_dir()
                assert (workspace / "factory" / "equipment").is_dir()
                result = await client.call_tool("workspace_initialize", {})
                assert json.loads(result.content[0].text)["revision"] == revision
                result = await client.call_tool("change_apply", {"expected_revision": revision, "label": "Add section over MCP", "changes": [{"op": "mkdir", "path": "factory/equipment/turning"}]})
                assert not result.isError
                result = await client.call_tool("catalog_list", {"path": "factory/equipment"})
                assert json.loads(result.content[0].text)["entries"] == [{"path": "factory/equipment/turning", "type": "directory"}]
                result = await client.call_tool("change_apply", {"expected_revision": revision, "label": "Stale edit", "changes": [{"op": "mkdir", "path": "factory/equipment/milling"}]})
                assert result.isError
                assert "revision_conflict" in result.content[0].text
                result = await client.call_tool("template_get", {})
                original = json.loads(result.content[0].text)
                result = await client.call_tool("template_edit", {"expected_revision": original["revision"], "html": "<h1>My factory</h1><table>$rows</table>", "label": "Customize over MCP"})
                assert not result.isError
                result = await client.call_tool("template_get", {})
                assert json.loads(result.content[0].text)["html"].startswith("<h1>My factory")
                result = await client.call_tool("template_edit", {"expected_revision": original["revision"], "html": "$rows"})
                assert result.isError
                assert "revision_conflict" in result.content[0].text
                head = original["revision"]
                result = await client.call_tool("workspace_initialize", {})
                current = json.loads(result.content[0].text)["revision"]
                plan = {"id": "P", "name": "Part", "blank": "bar", "material": "steel", "drawing_source": "fixture",
                        "part_revision": "A", "passport_revision": head, "operations": [{"id": "015", "name": "Turning"}]}
                detail = {"id": "OK", "process_id": "P", "operation_id": "015", "profile": "universal_cutting",
                          "setups": [{"id": "I", "description": "Chuck", "transitions": [
                              {"id": "1", "text": "Face the blank", "kind": "cutting"}]}]}
                result = await client.call_tool("change_apply", {"expected_revision": current, "label": "Add operation",
                    "changes": [{"op": "put", "path": "processes/p.json", "record": plan},
                                {"op": "put", "path": "operations/o.json", "record": detail}]})
                assert not result.isError
                result = await client.call_tool("operation_preview", {"path": "processes/p.json", "operation_id": "015"})
                card = json.loads(result.content[0].text)
                assert "Face the blank" in card["html"] and card["pages"] == 1
                assert card["validation"]["passport_revision"] == head
                for extra in ({}, {"operation_id": "015"}):
                    result = await client.call_tool("card_export_pdf", {"path": "processes/p.json", **extra})
                    if result.isError:
                        assert "pdf_browser_missing" in result.content[0].text
                    else:
                        from pathlib import Path
                        exported = json.loads(result.content[0].text)
                        pdf = Path(exported["path"])
                        assert exported["pages"] == 1 and pdf.read_bytes().startswith(b"%PDF-")
                        pdf.unlink()
                        pdf.parent.rmdir()
    async def bounded():
        await asyncio.wait_for(run(), timeout=120)
    asyncio.run(bounded())
