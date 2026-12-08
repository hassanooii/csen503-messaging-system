/* Mamdouh: AES-GCM chat encryption. Conversation keys stay on the devices. */
globalThis.E2E = (() => {
  const encoder = new TextEncoder();
  const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  const version = "v1";

  function webCrypto() {
    if (!globalThis.crypto?.subtle) throw new Error("Open chat over HTTPS to use encryption.");
    return globalThis.crypto;
  }

  function toBase64(bytes) {
    let binary = "";
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary);
  }

  function fromBase64(value) {
    return Uint8Array.from(atob(value), character => character.charCodeAt(0));
  }

  function algorithm(iv, message) {
    // Authenticate the message metadata along with the text.
    const additionalData = encoder.encode(JSON.stringify([
      version, message.id, message.from, message.to, message.time
    ]));
    return { name: "AES-GCM", iv, additionalData, tagLength: 128 };
  }

  function generateSharedKey() {
    return toBase64(webCrypto().getRandomValues(new Uint8Array(32)));
  }

  async function importSharedKey(value) {
    const bytes = fromBase64(value.trim());
    if (bytes.length !== 32) throw new Error("Enter the 32-byte shared chat key.");
    return webCrypto().subtle.importKey("raw", bytes, "AES-GCM", false, ["encrypt", "decrypt"]);
  }

  async function encrypt(plaintext, key, message) {
    const api = webCrypto();
    const iv = api.getRandomValues(new Uint8Array(12));
    const ciphertext = await api.subtle.encrypt(algorithm(iv, message), key, encoder.encode(plaintext));
    return [version, toBase64(iv), toBase64(new Uint8Array(ciphertext))].join(".");
  }

  async function decrypt(envelope, key, message) {
    const parts = envelope.split(".");
    if (parts.length !== 3 || parts[0] !== version) throw new Error("Invalid encrypted message.");
    const iv = fromBase64(parts[1]);
    const ciphertext = fromBase64(parts[2]);
    if (iv.length !== 12 || ciphertext.length < 16) throw new Error("Invalid encrypted message.");
    const plaintext = await webCrypto().subtle.decrypt(algorithm(iv, message), key, ciphertext);
    return decoder.decode(plaintext);
  }

  return { generateSharedKey, importSharedKey, encrypt, decrypt };
})();
