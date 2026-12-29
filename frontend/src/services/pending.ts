// One unfinished report per person, kept on this device. The form saves here only
// after the service has said that the report is not private.
const prefix = "civic-draft:";
const lifetime = 7 * 24 * 60 * 60 * 1000;

export type Send = { path: string; body: unknown; key?: string };
export type Fields = {
  text: string;
  asset: string;
  category: string;
  taluka: string;
  affected: string;
  landmark: string;
  point: [number, number] | null;
};
export type Saved = Fields & { send?: Send };

function read(name: string): Saved | undefined {
  const { saved, ...rest } = JSON.parse(localStorage.getItem(name) || "{}");
  const age = Date.now() - saved;
  const words = ["text", "asset", "category", "taluka", "affected", "landmark"];
  const valid =
    age >= 0 &&
    age < lifetime &&
    words.every((word) => typeof rest[word] === "string") &&
    (rest.point === null ||
      (rest.point?.length === 2 && rest.point.every(Number.isFinite))) &&
    (!rest.send || typeof rest.send.path === "string");
  return valid ? rest : undefined;
}

export function forget(uid: string) {
  try {
    localStorage.removeItem(prefix + uid);
  } catch {
    // Storage is blocked, so nothing was kept.
  }
}

export function load(uid: string) {
  try {
    return read(prefix + uid);
  } catch {
    forget(uid);
  }
}

export function save(uid: string, report: Saved) {
  try {
    localStorage.setItem(
      prefix + uid,
      JSON.stringify({ ...report, saved: Date.now() }),
    );
    return true;
  } catch {
    // Storage is full or blocked. Never leave an older request behind.
    forget(uid);
    return false;
  }
}

// Remove old or damaged drafts of everyone who used this device.
try {
  for (const name of Object.keys(localStorage))
    if (name.startsWith(prefix)) {
      const uid = name.slice(prefix.length);
      if (!load(uid)) forget(uid);
    }
} catch {
  // Storage is blocked.
}
