#!/usr/bin/env node
// Minimal formatter for this no-build project: trailing whitespace, tabs, CRLF and final newline.
// `node scripts/format.js` checks (exit 1 on problems); `--write` fixes in place.
// A full formatter (e.g. Prettier) was not adopted because it would rewrite every file's line layout.
'use strict';
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
const write = process.argv.includes('--write');
const EXT = new Set(['.js', '.ts', '.css', '.html', '.swift', '.md', '.json', '.sh', '.plist']);
const SKIP = new Set(['node_modules', 'build', 'fixtures']);

function* walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (SKIP.has(e.name) || e.name.startsWith('.')) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* walk(p);
    else if (EXT.has(path.extname(e.name)) && e.name !== 'package-lock.json') yield p;
  }
}

let problems = 0;
for (const file of walk(root)) {
  const src = fs.readFileSync(file, 'utf8');
  let out = src.replace(/\r\n/g, '\n').replace(/\t/g, '  ').replace(/[ \t]+$/gm, '');
  if (!out.endsWith('\n')) out += '\n';
  out = out.replace(/\n+$/, '\n');
  if (out !== src) {
    problems++;
    if (write) fs.writeFileSync(file, out);
    console.log(`${write ? 'fixed' : 'needs formatting'}: ${path.relative(root, file)}`);
  }
}
if (!write && problems) { console.error(`${problems} file(s) need formatting — run npm run format`); process.exit(1); }
console.log(write ? `format: ${problems} file(s) fixed` : 'format: ok');
