import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import { copyFile, mkdir, mkdtemp, readFile, readdir, rename, rm, stat, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Transform, Writable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { createGunzip, createGzip } from 'node:zlib';
import { createRequire } from 'node:module';
import { Arch, build, Platform } from 'electron-builder';

const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('../', import.meta.url));
const pkg = JSON.parse(await readFile(path.join(root, 'package.json'), 'utf8'));
const target = process.argv.includes('--zip') ? 'zip' : 'dir';
const forceFull = process.argv.includes('--full');
const cache = path.join(root, '.cache');
await mkdir(cache, { recursive: true });

const releaseDir = path.join(root, 'release', `v${pkg.version}`);
const appOutDir = path.join(releaseDir, 'win-unpacked');
const exePath = path.join(appOutDir, `${pkg.build.productName}.exe`);
const resourcesDir = path.join(appOutDir, 'resources');
const asarPath = path.join(resourcesDir, 'app.asar');
const manifestPath = path.join(cache, `pack-manifest-v${pkg.version}.json`);

async function statOrNull(p) {
  try { return await stat(p); } catch { return null; }
}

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
  if (!await statOrNull(directory)) return paths;
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) paths.push(...await filesIn(file));
    if (entry.isFile()) paths.push(file);
  }
  return paths;
}

async function runtimeFilesIn(directory) {
  return (await filesIn(directory)).filter(file => {
    const relative = path.relative(directory, file);
    return !/\.md$/i.test(relative) && !relative.split(path.sep).includes('docs');
  });
}

async function stageFile(source, destination, summary) {
  await mkdir(path.dirname(destination), { recursive: true });
  if (!source.endsWith('.glb')) {
    await copyWithRetry(source, destination);
    return path.basename(destination);
  }

  const original = await stat(source);
  summary.models++;
  summary.sourceBytes += original.size;
  // Keep larger custom packs readable with the runtime's bounded decompressor.
  if (original.size > 256 * 1024 * 1024) {
    if (await statOrNull(destination + '.gz')) await unlink(destination + '.gz').catch(() => {});
    await copyWithRetry(source, destination);
    summary.packedBytes += original.size;
    return path.basename(destination);
  }
  const compressed = destination + '.gz';
  const tmpCompressed = compressed + '.tmp';
  const sourceHash = createHash('sha256');
  const hashInput = new Transform({ transform(chunk, _encoding, done) {
    sourceHash.update(chunk);
    done(null, chunk);
  }});
  await pipeline(createReadStream(source), hashInput, createGzip({ level: 3 }), createWriteStream(tmpCompressed));
  const packed = await stat(tmpCompressed);
  if (packed.size >= original.size) {
    await unlink(tmpCompressed).catch(() => {});
    if (await statOrNull(compressed)) await unlink(compressed).catch(() => {});
    await copyWithRetry(source, destination);
    summary.packedBytes += original.size;
    return path.basename(destination);
  }

  const unpackedHash = createHash('sha256');
  await pipeline(createReadStream(tmpCompressed), createGunzip(), new Writable({ write(chunk, _encoding, done) {
    unpackedHash.update(chunk);
    done();
  }}));
  if (sourceHash.digest('hex') !== unpackedHash.digest('hex')) {
    await unlink(tmpCompressed).catch(() => {});
    throw Error(`GLB round trip failed: ${source}`);
  }
  if (await statOrNull(destination)) await unlink(destination).catch(() => {});
  await rename(tmpCompressed, compressed);
  summary.packedBytes += packed.size;
  return path.basename(compressed);
}

async function computeAppFingerprint() {
  const distFiles = (await filesIn(path.join(root, 'dist'))).sort();
  const entries = [];
  for (const file of [...distFiles, path.join(root, 'package.json')]) {
    const s = await stat(file);
    entries.push(`${path.relative(root, file)}:${s.size}:${Math.trunc(s.mtimeMs)}`);
  }
  return createHash('sha256').update(entries.join('\n')).digest('hex');
}

async function updateAppAsarAndIntegrity() {
  const asar = require('@electron/asar');
  const resedit = require('resedit');
  const appStage = await mkdtemp(path.join(cache, 'pack-asar-'));
  try {
    const distFiles = await filesIn(path.join(root, 'dist'));
    for (const file of distFiles) {
      const dest = path.join(appStage, path.relative(root, file));
      await mkdir(path.dirname(dest), { recursive: true });
      await copyWithRetry(file, dest);
    }
    await copyWithRetry(path.join(root, 'package.json'), path.join(appStage, 'package.json'));

    const tmpAsar = asarPath + '.tmp';
    await asar.createPackage(appStage, tmpAsar);
    for (let attempt = 0; ; attempt++) {
      try { await rename(tmpAsar, asarPath); break; }
      catch (err) {
        if (!['EBUSY', 'EPERM'].includes(err.code) || attempt >= 5) throw err;
        await delay(80 * (attempt + 1));
      }
    }

    const { headerString } = asar.getRawHeader(asarPath);
    const hash = createHash('sha256').update(headerString).digest('hex');
    const exeBuf = await readFile(exePath);
    const executable = resedit.NtExecutable.from(exeBuf);
    const resource = resedit.NtExecutableResource.from(executable);
    const versionInfo = resedit.Resource.VersionInfo.fromEntries(resource.entries);
    if (versionInfo.length !== 1) throw new Error(`Failed to parse version info in ${exePath}`);
    const languages = versionInfo[0].getAllLanguagesForStringValues();
    if (languages.length !== 1) throw new Error(`Failed to locate languages in ${exePath}`);
    resource.entries = resource.entries.filter(
      entry => !(String(entry.type).toUpperCase() === 'INTEGRITY' && String(entry.id).toUpperCase() === 'ELECTRONASAR'),
    );
    resource.entries.push({
      type: 'INTEGRITY',
      id: 'ELECTRONASAR',
      bin: Buffer.from(JSON.stringify([{ file: 'resources\\app.asar', alg: 'SHA256', value: hash }])),
      lang: languages[0].lang,
      codepage: languages[0].codepage,
    });
    resource.outputResource(executable);
    const tmpExe = exePath + '.tmp';
    await writeFile(tmpExe, Buffer.from(executable.generate()));
    for (let attempt = 0; ; attempt++) {
      try { await rename(tmpExe, exePath); break; }
      catch (err) {
        if (!['EBUSY', 'EPERM'].includes(err.code) || attempt >= 5) throw err;
        await delay(80 * (attempt + 1));
      }
    }
  } finally {
    await rm(appStage, { recursive: true, force: true });
  }
}

async function syncBucketIncremental(bucketName, compressGlb, prevEntries) {
  const srcRoot = path.join(root, bucketName);
  const dstRoot = path.join(resourcesDir, bucketName);
  await mkdir(dstRoot, { recursive: true });
  const srcFiles = await runtimeFilesIn(srcRoot);
  const nextEntries = {};
  const expectedOutRels = new Set();
  const toUpdate = [];
  const stats = { updated: 0, skipped: 0, removed: 0 };

  for (const srcFile of srcFiles) {
    const rel = path.relative(srcRoot, srcFile);
    const srcStat = await stat(srcFile);
    const mtime = Math.trunc(srcStat.mtimeMs);
    const prev = prevEntries?.[rel];
    const destBase = path.join(dstRoot, rel);

    let upToDateOutRel = null;
    if (prev && prev.size === srcStat.size && prev.mtimeMs === mtime && prev.outRel) {
      if (await statOrNull(path.join(dstRoot, prev.outRel))) {
        upToDateOutRel = prev.outRel;
      }
    } else if (!prev) {
      // First incremental bootstrap: trust existing packaged output if target exists and is at least as new as source.
      if (compressGlb && srcFile.endsWith('.glb')) {
        const gzStat = await statOrNull(destBase + '.gz');
        if (gzStat && gzStat.size > 0 && gzStat.mtimeMs + 1000 >= srcStat.mtimeMs) {
          upToDateOutRel = rel + '.gz';
        } else {
          const rawStat = await statOrNull(destBase);
          if (rawStat && rawStat.size === srcStat.size && rawStat.mtimeMs + 1000 >= srcStat.mtimeMs) {
            upToDateOutRel = rel;
          }
        }
      } else {
        const rawStat = await statOrNull(destBase);
        if (rawStat && rawStat.size === srcStat.size && rawStat.mtimeMs + 1000 >= srcStat.mtimeMs) {
          upToDateOutRel = rel;
        }
      }
    }

    if (upToDateOutRel) {
      stats.skipped++;
      expectedOutRels.add(upToDateOutRel);
      nextEntries[rel] = { size: srcStat.size, mtimeMs: mtime, outRel: upToDateOutRel };
    } else {
      toUpdate.push({ srcFile, rel, srcStat, mtime, destBase });
    }
  }

  const glbSummary = { models: 0, sourceBytes: 0, packedBytes: 0 };
  let cursor = 0;
  const concurrency = compressGlb ? 6 : 8;
  const workers = Array.from({ length: Math.min(concurrency, Math.max(1, toUpdate.length)) }, async () => {
    while (cursor < toUpdate.length) {
      const job = toUpdate[cursor++];
      await mkdir(path.dirname(job.destBase), { recursive: true });
      let outRel;
      if (compressGlb && job.srcFile.endsWith('.glb')) {
        const outBaseName = await stageFile(job.srcFile, job.destBase, glbSummary);
        outRel = path.join(path.dirname(job.rel), outBaseName);
        if (outRel.startsWith('.' + path.sep)) outRel = outRel.slice(2);
      } else {
        await copyWithRetry(job.srcFile, job.destBase);
        outRel = job.rel;
      }
      stats.updated++;
      expectedOutRels.add(outRel);
      nextEntries[job.rel] = { size: job.srcStat.size, mtimeMs: job.mtime, outRel };
    }
  });
  const res = await Promise.allSettled(workers);
  for (const r of res) if (r.status === 'rejected') throw r.reason;

  // Prune any stale files in packaged resources that no longer exist in workspace
  for (const existing of await filesIn(dstRoot)) {
    const outRel = path.relative(dstRoot, existing);
    if (!expectedOutRels.has(outRel)) {
      await unlink(existing).catch(() => {});
      stats.removed++;
    }
  }

  return { stats, entries: nextEntries, glbSummary };
}

async function currentElectronVersion() {
  try {
    const ep = JSON.parse(await readFile(path.join(root, 'node_modules', 'electron', 'package.json'), 'utf8'));
    return ep.version || '';
  } catch {
    return '';
  }
}

async function canRunIncremental() {
  if (target !== 'dir' || forceFull) return false;
  if (!await statOrNull(exePath) || !await statOrNull(asarPath)) return false;
  if (!await statOrNull(path.join(resourcesDir, 'characters')) || !await statOrNull(path.join(resourcesDir, 'furniture'))) return false;
  const prevManifest = await readFile(manifestPath, 'utf8').then(JSON.parse, () => null);
  const elVer = await currentElectronVersion();
  if (prevManifest && prevManifest.electronVersion && elVer && prevManifest.electronVersion !== elVer) return false;
  return true;
}

async function runIncremental() {
  const t0 = Date.now();
  const prevManifest = await readFile(manifestPath, 'utf8').then(JSON.parse, () => ({}));
  const appFingerprint = await computeAppFingerprint();
  const asarStat = await statOrNull(asarPath);
  let appChanged = prevManifest.appFingerprint !== appFingerprint;
  if (!prevManifest.appFingerprint && asarStat) {
    // Check if any dist/ file or package.json is newer than existing app.asar
    const distFiles = [...await filesIn(path.join(root, 'dist')), path.join(root, 'package.json')];
    appChanged = false;
    for (const f of distFiles) {
      if ((await stat(f)).mtimeMs > asarStat.mtimeMs) { appChanged = true; break; }
    }
  }
  if (appChanged) {
    await updateAppAsarAndIntegrity();
  }

  // Sync extra native helper binary if changed
  let nativeUpdated = false;
  for (const extra of pkg.build.extraResources || []) {
    const src = path.join(root, extra.from);
    const dst = path.join(resourcesDir, extra.to);
    const sStat = await statOrNull(src);
    if (!sStat) continue;
    const dStat = await statOrNull(dst);
    if (!dStat || dStat.size !== sStat.size || sStat.mtimeMs > dStat.mtimeMs + 1000) {
      await mkdir(path.dirname(dst), { recursive: true });
      await copyWithRetry(src, dst);
      nativeUpdated = true;
    }
  }

  const chars = await syncBucketIncremental('characters', true, prevManifest.resources?.characters);
  const furn = await syncBucketIncremental('furniture', true, prevManifest.resources?.furniture);
  const audio = await syncBucketIncremental('audio', false, prevManifest.resources?.audio);

  const nextManifest = {
    version: pkg.version,
    electronVersion: await currentElectronVersion(),
    appFingerprint,
    resources: {
      characters: chars.entries,
      furniture: furn.entries,
      audio: audio.entries,
    },
  };
  await writeFile(manifestPath, JSON.stringify(nextManifest));
  console.log('Incremental pack complete:', JSON.stringify({
    elapsedMs: Date.now() - t0,
    appAsar: appChanged ? 'updated' : 'skipped',
    native: nativeUpdated ? 'updated' : 'skipped',
    characters: chars.stats,
    furniture: furn.stats,
    audio: audio.stats,
    exe: exePath,
  }));
}

async function runFull() {
  const stage = await mkdtemp(path.join(cache, 'pack-assets-'));
  try {
    const config = { ...pkg.build, directories: { ...pkg.build.directories, output: `release/v${pkg.version}` } };
    if (process.platform === 'win32' && process.arch === 'x64') {
      const electron = path.join(root, 'node_modules', 'electron', 'dist');
      if (await statOrNull(path.join(electron, 'electron.exe'))) config.electronDist = electron;
    }
    const summary = { models: 0, sourceBytes: 0, packedBytes: 0 };
    const jobs = [];
    const manifestResources = { characters: {}, furniture: {}, audio: {} };
    config.extraResources = [...pkg.build.extraResources];
    for (const name of ['characters', 'furniture']) {
      const source = path.join(root, name);
      const destination = path.join(stage, name);
      for (const file of await runtimeFilesIn(source)) jobs.push([name, source, file, path.join(destination, path.relative(source, file))]);
      config.extraResources.push({ from: destination, to: name });
    }
    let nextJob = 0;
    const workers = Array.from({ length: 6 }, async () => {
      while (nextJob < jobs.length) {
        const [bucket, srcRoot, source, destination] = jobs[nextJob++];
        const sStat = await stat(source);
        const rel = path.relative(srcRoot, source);
        const outBase = await stageFile(source, destination, summary);
        let outRel = path.join(path.dirname(rel), outBase);
        if (outRel.startsWith('.' + path.sep)) outRel = outRel.slice(2);
        manifestResources[bucket][rel] = { size: sStat.size, mtimeMs: Math.trunc(sStat.mtimeMs), outRel };
      }
    });
    const results = await Promise.allSettled(workers);
    for (const result of results) if (result.status === 'rejected') throw result.reason;
    console.log('Verified local GLB compression:', JSON.stringify(summary));

    config.afterPack = async ({ appOutDir: packedOut }) => {
      for (const name of ['characters', 'furniture']) {
        const staged = path.join(stage, name);
        const output = path.join(packedOut, 'resources', name);
        const expected = new Set((await filesIn(staged)).map(file => path.relative(staged, file)));
        const actual = await filesIn(output);
        if (actual.length !== expected.size || actual.some(file => !expected.has(path.relative(output, file)))) {
          throw Error(`Packaged ${name} differs from verified staged resources`);
        }
      }
      const source = path.join(root, 'audio');
      const destination = path.join(packedOut, 'resources', 'audio');
      const files = await runtimeFilesIn(source);
      for (let i = 0; i < files.length; i += 8) {
        await Promise.all(files.slice(i, i + 8).map(async file => {
          const rel = path.relative(source, file);
          const sStat = await stat(file);
          const outFile = path.join(destination, rel);
          await mkdir(path.dirname(outFile), { recursive: true });
          await copyWithRetry(file, outFile);
          manifestResources.audio[rel] = { size: sStat.size, mtimeMs: Math.trunc(sStat.mtimeMs), outRel: rel };
        }));
      }
    };
    await build({ projectDir: root, targets: Platform.WINDOWS.createTarget(target, Arch.x64), config, publish: 'never' });
    if (target === 'dir') {
      await writeFile(manifestPath, JSON.stringify({
        version: pkg.version,
        electronVersion: await currentElectronVersion(),
        appFingerprint: await computeAppFingerprint(),
        resources: manifestResources,
      }));
    }
  } finally {
    if (path.dirname(stage) === cache && path.basename(stage).startsWith('pack-assets-')) {
      await rm(stage, { recursive: true, force: true });
    }
  }
}

if (await canRunIncremental()) {
  await runIncremental();
} else {
  await runFull();
}
