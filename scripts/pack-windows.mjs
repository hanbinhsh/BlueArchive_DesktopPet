import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import { copyFile, mkdir, mkdtemp, readFile, readdir, rm, stat, unlink } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Transform, Writable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { createGunzip, createGzip } from 'node:zlib';
import { Arch, build, Platform } from 'electron-builder';

const root = fileURLToPath(new URL('../', import.meta.url));
const pkg = JSON.parse(await readFile(path.join(root, 'package.json'), 'utf8'));
const target = process.argv.includes('--zip') ? 'zip' : 'dir';
const cache = path.join(root, '.cache');
await mkdir(cache, { recursive: true });
const stage = await mkdtemp(path.join(cache, 'pack-assets-'));

async function copyWithRetry(source, destination) {
  for (let attempt = 0; ; attempt++) {
    try { await copyFile(source, destination); return; }
    catch (error) {
      if (!['EBUSY', 'EPERM'].includes(error.code) || attempt >= 4) throw error;
      await delay(50 * (attempt + 1));
    }
  }
}

async function filesIn(directory) {
  const paths = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) paths.push(...await filesIn(file));
    if (entry.isFile()) paths.push(file);
  }
  return paths;
}

async function stageFile(source, destination, summary) {
  await mkdir(path.dirname(destination), { recursive: true });
  if (!source.endsWith('.glb')) {
    await copyWithRetry(source, destination);
    return;
  }

  const original = await stat(source);
  summary.models++;
  summary.sourceBytes += original.size;
  // Keep larger custom packs readable with the runtime's bounded decompressor.
  if (original.size > 256 * 1024 * 1024) {
    await copyWithRetry(source, destination);
    summary.packedBytes += original.size;
    return;
  }
  const compressed = destination + '.gz';
  const sourceHash = createHash('sha256');
  const hashInput = new Transform({ transform(chunk, _encoding, done) {
    sourceHash.update(chunk);
    done(null, chunk);
  }});
  await pipeline(createReadStream(source), hashInput, createGzip({ level: 3 }), createWriteStream(compressed));
  const packed = await stat(compressed);
  if (packed.size >= original.size) {
    await unlink(compressed);
    await copyWithRetry(source, destination);
    summary.packedBytes += original.size;
    return;
  }

  const unpackedHash = createHash('sha256');
  await pipeline(createReadStream(compressed), createGunzip(), new Writable({ write(chunk, _encoding, done) {
    unpackedHash.update(chunk);
    done();
  }}));
  if (sourceHash.digest('hex') !== unpackedHash.digest('hex')) throw Error(`GLB round trip failed: ${source}`);
  summary.packedBytes += packed.size;
}

try {
  const config = { ...pkg.build, directories: { ...pkg.build.directories, output: `release/v${pkg.version}` } };
  // npm ci has already installed the matching Windows runtime. Reusing it
  // avoids a second download and also allows an offline build on Windows x64.
  if (process.platform === 'win32' && process.arch === 'x64') {
    const electron = path.join(root, 'node_modules', 'electron', 'dist');
    if (await stat(path.join(electron, 'electron.exe')).then(() => true, () => false)) config.electronDist = electron;
  }
  const summary = { models: 0, sourceBytes: 0, packedBytes: 0 };
  const jobs = [];
  config.extraResources = [...pkg.build.extraResources];
  for (const name of ['characters', 'furniture']) {
    const source = path.join(root, name);
    const destination = path.join(stage, name);
    for (const file of await filesIn(source)) jobs.push([file, path.join(destination, path.relative(source, file))]);
    config.extraResources.push({ from: destination, to: name });
  }
  let nextJob = 0;
  const workers = Array.from({ length: 6 }, async () => {
    while (nextJob < jobs.length) {
      const [source, destination] = jobs[nextJob++];
      await stageFile(source, destination, summary);
    }
  });
  const results = await Promise.allSettled(workers);
  for (const result of results) if (result.status === 'rejected') throw result.reason;
  console.log('Verified local GLB compression:', JSON.stringify(summary));

  // Copy the many small audio files with bounded concurrency and retry brief
  // Windows file locks before electron-builder finalizes the release.
  config.afterPack = async ({ appOutDir }) => {
    for (const name of ['characters', 'furniture']) {
      const staged = path.join(stage, name);
      const output = path.join(appOutDir, 'resources', name);
      const expected = new Set((await filesIn(staged)).map(file => path.relative(staged, file)));
      const actual = await filesIn(output);
      if (actual.length !== expected.size || actual.some(file => !expected.has(path.relative(output, file)))) {
        throw Error(`Packaged ${name} differs from verified staged resources`);
      }
    }
    const source = path.join(root, 'audio');
    const destination = path.join(appOutDir, 'resources', 'audio');
    const files = await filesIn(source);
    for (let i = 0; i < files.length; i += 8) {
      await Promise.all(files.slice(i, i + 8).map(async file => {
        const target = path.join(destination, path.relative(source, file));
        await mkdir(path.dirname(target), { recursive: true });
        await copyWithRetry(file, target);
      }));
    }
  };
  await build({ projectDir: root, targets: Platform.WINDOWS.createTarget(target, Arch.x64), config, publish: 'never' });
} finally {
  if (path.dirname(stage) === cache && path.basename(stage).startsWith('pack-assets-')) {
    await rm(stage, { recursive: true, force: true });
  }
}
