/* PLACEHOLDER written by Hassan so the UI works today.
 * MAMDOUH replaces this file. Keep the same interface:
 *   E2E.encrypt(plainText, peer) -> Promise<string>   (ciphertext, safe to put in JSON)
 *   E2E.decrypt(cipherText, peer) -> Promise<string>  (plain text)
 * (Named E2E, not "crypto", because window.crypto already exists in browsers.) */
const E2E = {
  async encrypt(plain, peer) { return plain; },   // pass-through for now
  async decrypt(cipher, peer) { return cipher; }
};
