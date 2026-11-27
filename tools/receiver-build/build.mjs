import {build} from 'esbuild';
import {readFile, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {dirname, resolve} from 'node:path';
import {createHash} from 'node:crypto';

const here = dirname(fileURLToPath(import.meta.url));
const target = resolve(here, '../../listening/static/receiver-sdk.js');
// This product advertises lossless FLAC/PCM only. Do not distribute unused
// Opus codec/WASM binaries or resolve anything from a CDN at runtime.
await build({entryPoints: [resolve(here, 'sdk.js')], outfile: target, bundle: true,
  format: 'esm', platform: 'browser', target: 'es2022', minify: true,
  legalComments: 'none', plugins: [{name: 'no-opus-runtime', setup(builder) {
    builder.onResolve({filter: /^opus-encdec\//}, () => ({path: 'unused-opus', namespace: 'excluded'}));
    builder.onLoad({filter: /.*/, namespace: 'excluded'}, () => ({contents:
      'throw new Error("This receiver supports FLAC and PCM, not Opus."); export default null;', loader: 'js'}));
  }}]});
const entries = [
  ['@sendspin/sendspin-js', 'LICENSE'], ['@noble/ciphers', 'LICENSE'],
  ['@noble/curves', 'LICENSE'], ['@noble/hashes', 'LICENSE']
];
let notices = 'Pinned receiver SDK build. Rebuild: cd tools/receiver-build && npm ci && npm run build\n'
  + 'Opus codec modules are excluded; no codec WASM is distributed in this bundle.\n';
for (const [name, license] of entries) {
  const root = resolve(here, 'node_modules', name);
  const metadata = JSON.parse(await readFile(resolve(root, 'package.json'), 'utf8'));
  notices += `\n===== ${name} ${metadata.version} (${metadata.license}) =====\n`;
  notices += await readFile(resolve(root, license), 'utf8');
}
await writeFile(target.replace(/\.js$/, '.LICENSES.txt'), notices);
const bytes = await readFile(target);
await writeFile(resolve(here, 'bundle.json'), JSON.stringify({sdk: '6.0.0',
  sha256: createHash('sha256').update(bytes).digest('hex'), bytes: bytes.length,
  codecs: ['flac', 'pcm'], opus_binaries: false}, null, 2) + '\n');
