// Pre-compress the built frontend (Brotli + gzip) so the server never compresses on the fly.
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { brotliCompressSync, gzipSync, constants } from 'node:zlib';

const root = process.argv[2] || 'build';
const exts = /\.(js|css|html|json|svg|webmanifest|txt)$/;
let before = 0,
	after = 0;
function walk(dir) {
	for (const name of readdirSync(dir)) {
		const p = join(dir, name);
		if (statSync(p).isDirectory()) walk(p);
		else if (exts.test(name)) {
			const buf = readFileSync(p);
			if (buf.length < 1024) continue;
			const br = brotliCompressSync(buf, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } });
			writeFileSync(p + '.br', br);
			writeFileSync(p + '.gz', gzipSync(buf, { level: 9 }));
			before += buf.length;
			after += br.length;
		}
	}
}
walk(root);
console.log(`precompressed ${(before / 1024).toFixed(0)} KiB -> ${(after / 1024).toFixed(0)} KiB (brotli)`);
