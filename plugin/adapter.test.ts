import assert from "node:assert/strict";
import { test } from "node:test";
import { mkdtemp, mkdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import type { BbPluginApi } from "@get-bb/plugin-sdk";
import plugin from "./server.js";
import { MiniCappBridge } from "./mcp-client.js";
import sources from "./runtime.json";

test("plugin registers operation cards and routes to the chat execution host", async () => {
  const tools: any[] = [];
  let dispatched: any;
  const fake = {
    agents: { registerTool: (tool: any) => tools.push(tool) },
    hosts: { experimental_client: () => ({ call: async (...args: any[]) => { dispatched = args; return { content: [] }; } }) },
    sdk: { threads: { get: async () => ({ environmentId: "env" }) }, environments: { get: async () => ({ hostId: "host-1" }) } },
  } as unknown as BbPluginApi;
  plugin(fake);
  assert.equal(tools.length, 14);
  assert.ok(tools.some(t => t.name === "mini_capp__card_export_pdf"));
  assert.ok(tools.some(t => t.name === "mini_capp__operation_preview"));
  const signal = new AbortController().signal;
  await tools.find(t => t.name === "mini_capp__template_get").execute({}, { threadId: "chat", signal });
  assert.equal(dispatched[2].hostId, "host-1");
  assert.equal(dispatched[2].signal, signal);
  assert.deepEqual(dispatched[1], { name: "template_get", arguments: {} });
});

test("packaged runtime starts through the actual Node MCP bridge", { timeout: 120000 }, async () => {
  const root = await mkdtemp(join(tmpdir(), "mini-capp-adapter-"));
  for (const [path, content] of Object.entries(sources)) {
    const target = join(root, "runtime", path);
    await mkdir(dirname(target), { recursive: true });
    await writeFile(target, content);
  }
  const bridge = new MiniCappBridge(join(root, "runtime"), join(root, "workspace"));
  try {
    const result = await bridge.call("workspace_initialize", {}, new AbortController().signal);
    assert.notEqual(result.isError, true);
    assert.match(JSON.parse(result.content[0].text).revision, /^[0-9a-f]{40}$/);
    const template = await bridge.call("template_get", {}, new AbortController().signal);
    assert.equal(JSON.parse(template.content[0].text).source, "builtin");
    const head = JSON.parse(result.content[0].text).revision;
    const args = { path: "processes/p.json", operation_id: "015" };
    const write = await bridge.call("change_apply", { expected_revision: head, label: "Build card", changes: [
      { op: "put", path: args.path, record: { id: "P", name: "Part", blank: "bar", material: "steel",
        part_revision: "A", drawing_source: "fixture", passport_revision: head, operations: [{ id: "015", name: "Turning" }] } },
      { op: "put", path: "operations/o.json", record: { id: "OK", process_id: "P", operation_id: "015",
        profile: "universal_cutting", setups: [{ id: "I", description: "Chuck", transitions: [
          { id: "1", kind: "cutting", text: "Face the blank" }] }] } },
    ] }, new AbortController().signal);
    assert.notEqual(write.isError, true);
    const card = await bridge.call("operation_preview", args, new AbortController().signal);
    assert.match(JSON.parse(card.content[0].text).html, /Face the blank/);
  } finally { await bridge.close(); }
});
