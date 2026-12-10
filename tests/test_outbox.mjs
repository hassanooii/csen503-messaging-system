import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

test("disconnect retains queued IDs, rejection is visible, and only receipts remove entries", async () => {
  const dom = { addEventListener() {} };
  const storage = new Map();
  const context = vm.createContext({
    document: { getElementById: () => dom, addEventListener() {} },
    window: { addEventListener() {} },
    localStorage: {
      setItem: (name, value) => storage.set(name, value),
      removeItem: name => storage.delete(name),
    },
    setTimeout: () => 1,
    clearTimeout() {},
  });
  vm.runInContext(readFileSync(new URL("../client/app.js", import.meta.url), "utf8"), context);
  await vm.runInContext(`
    (async () => {
      me = "alice";
      renderLog = () => {};
      toast = () => {};
      for (const id of ["first", "second"]) {
        const msg = {id, from: me, to: "bob", text: "v1.ciphertext"};
        const item = {pending: true};
        outbox.push({msg, item});
        writeOutboxEntry(msg, false);
      }
      transport = {send: async () => { throw new Error("offline"); }};
      await flushOutbox();
      offlineIds = outbox.map(entry => entry.msg.id).join(",");
      transport = {send: async msg => {
        if (msg.id === "first") throw new SendRejected("rejected");
        return true;
      }};
      await flushOutbox();
      failed = outbox.length === 2 && outbox[0].item.failed && !outbox[0].item.pending;
      retained = JSON.parse(localStorageValue()).msg.id;
      outbox[0].item.failed = false;
      outbox[0].item.pending = true;
      transport = {send: async msg => { delivered.push(msg.id); return true; }};
      await flushOutbox();
    })()
  `, Object.assign(context, {
    offlineIds: "", failed: false, retained: "", delivered: [],
    localStorageValue: () => storage.get("chat-outbox:alice:first"),
  }));
  assert.equal(context.offlineIds, "first,second");
  assert.equal(context.failed, true);
  assert.equal(context.retained, "first");
  assert.deepEqual(context.delivered, ["first", "second"]);
  assert.equal(storage.has("chat-outbox:alice:second"), false);
  assert.equal(storage.has("chat-outbox:alice:first"), false);
});
