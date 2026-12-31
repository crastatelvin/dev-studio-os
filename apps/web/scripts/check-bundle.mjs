/** Bundle budget gate (D-3.3): the cockpit's JS+CSS must stay under 250 KB gzipped. */
import { gzipSync } from "node:zlib";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const LIMIT = 250 * 1024;
const dist = new URL("../dist", import.meta.url).pathname;

function walk(dir) {
  let total = 0;
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) total += walk(full);
    else if (/\.(js|css)$/.test(entry)) total += gzipSync(readFileSync(full)).length;
  }
  return total;
}

const gzipped = walk(dist);
if (gzipped > LIMIT) {
  console.error(`bundle budget exceeded: ${gzipped} bytes gzipped > ${LIMIT}`);
  process.exit(1);
}
console.log(`bundle ok: ${gzipped} bytes gzipped (limit ${LIMIT})`);
