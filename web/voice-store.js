// Device-local voice reference. No raw samples, exports or pairing credentials.
window.VoiceStore = (() => {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  async function access(mode, action) {
    if (!local) throw new Error("Voice storage requires the local recorder.");
    const db = await new Promise((resolve, reject) => {
      const open = indexedDB.open("wingman-voice", 1);
      open.onupgradeneeded = () => open.result.createObjectStore("profiles");
      open.onsuccess = () => resolve(open.result);
      open.onerror = () => reject(open.error);
    });
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction("profiles", mode);
        const op = action(tx.objectStore("profiles"));
        tx.oncomplete = () => resolve(op.result);
        tx.onabort = () => reject(tx.error);
      });
    } finally {
      db.close();
    }
  }
  async function save(profile) {
    if (!profile || profile.length > 5500 || !atob(profile).length) throw new Error("Invalid voice profile.");
    const key = await crypto.subtle.generateKey({name:"AES-GCM", length:256}, false, ["encrypt", "decrypt"]);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt({name:"AES-GCM", iv}, key, new TextEncoder().encode(profile));
    await access("readwrite", store => store.put({key, iv, data}, "owner"));
  }
  async function load() {
    const row = await access("readonly", store => store.get("owner"));
    if (!row) return "";
    const plain = await crypto.subtle.decrypt({name:"AES-GCM", iv:row.iv}, row.key, row.data);
    return new TextDecoder().decode(plain);
  }
  const clear = () => access("readwrite", store => store.delete("owner"));
  return {local, save, load, clear};
})();
