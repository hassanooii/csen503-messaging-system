import assert from "node:assert/strict";
import test from "node:test";
import "../client/crypto.js";

const { generateSharedKey, importSharedKey, encrypt, decrypt } = globalThis.E2E;

test("two devices with the same key can read the same authenticated message", async () => {
  const message = { id: "msg-1", from: "alice", to: "bob", time: 1234567890 };
  const shared = generateSharedKey();
  const sendingKey = await importSharedKey(shared);
  const receivingKey = await importSharedKey(shared);
  const wrongKey = await importSharedKey(generateSharedKey());
  const text = "مرحبا Bob 👋 \"quotes\" \\ slash\nnext line\ttab";
  const encrypted = await encrypt(text, sendingKey, message);
  assert.match(encrypted, /^v1\./);
  assert.equal(await decrypt(encrypted, receivingKey, message), text);
  assert.notEqual(await encrypt(text, sendingKey, message), encrypted);
  await assert.rejects(decrypt(encrypted, wrongKey, message));
  await assert.rejects(decrypt(encrypted, receivingKey, { ...message, id: "other" }));
  const [version, nonce, ciphertext] = encrypted.split(".");
  const changed = [version, nonce, (ciphertext[0] === "A" ? "B" : "A") + ciphertext.slice(1)].join(".");
  await assert.rejects(decrypt(changed, receivingKey, message));
});
