import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import "../client/crypto.js";
const { decrypt, encrypt, generateSharedKey, importSharedKey } = globalThis.E2E;

const samples = 300;
const warmups = 30;
const plaintext = "a".repeat(128);
const sharedKey = generateSharedKey();
const senderKey = await importSharedKey(sharedKey);
const receiverKey = await importSharedKey(sharedKey);
const timings = { unencrypted: [], encrypted: [] };

// A loopback relay forwards the same JSON for both modes without holding a key.
const server = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) {
        chunks.push(chunk);
    }
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(Buffer.concat(chunks));
});
server.listen(0, "127.0.0.1");
await once(server, "listening");
const url = `http://127.0.0.1:${server.address().port}/`;

async function measure(mode, index) {
    const message = { id: `${mode}-${index}`, from: "alice", to: "bob", time: 1234567890 };
    const start = performance.now();
    message.text = mode === "encrypted" ? await encrypt(plaintext, senderKey, message) : plaintext;
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(message),
    });
    const received = await response.json();
    const delivered = mode === "encrypted"
        ? await decrypt(received.text, receiverKey, received)
        : received.text;
    const elapsed = performance.now() - start;
    assert.equal(delivered, plaintext);
    if (index >= warmups) {
        timings[mode].push(elapsed);
    }
}

try {
    for (let index = 0; index < warmups + samples; index += 1) {
        // Alternate which mode runs first to reduce order effects.
        const modes = index % 2 === 0
            ? ["unencrypted", "encrypted"]
            : ["encrypted", "unencrypted"];
        for (const mode of modes) {
            await measure(mode, index);
        }
    }
} finally {
    server.close();
}

const results = Object.fromEntries(Object.entries(timings).map(([mode, values]) => {
    const sorted = values.toSorted((left, right) => left - right);
    const mean = sorted.reduce((sum, value) => sum + value, 0) / sorted.length;
    const middle = sorted.length / 2;
    return [mode, {
        samples: sorted.length,
        "mean (ms)": mean.toFixed(3),
        "median (ms)": ((sorted[middle - 1] + sorted[middle]) / 2).toFixed(3),
        "p95 (ms)": sorted[Math.ceil(0.95 * sorted.length) - 1].toFixed(3),
    }];
}));
console.table(results);
