import assert from 'node:assert/strict';
import { mkdtemp, rmdir, unlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { checkModelFile, readModelFile } from '../src/model-file';

test('reads identical GLB bytes from existing packs and from compressed releases', async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'ba-model-test-'));
  const file = path.join(directory, 'model.glb');
  const glb = Buffer.alloc(24);
  glb.write('glTF');
  glb.writeUInt32LE(2, 4);
  glb.writeUInt32LE(glb.length, 8);
  glb.writeUInt32LE(4, 12);
  glb.write('JSON{}  ', 16);

  try {
    await writeFile(file, glb);
    await writeFile(file + '.gz', gzipSync(glb));
    checkModelFile(file);
    assert.deepEqual(Buffer.from(await readModelFile(file)), glb);
    await unlink(file);
    checkModelFile(file);
    assert.deepEqual(Buffer.from(await readModelFile(file)), glb);

    const corrupt = gzipSync(glb);
    corrupt[corrupt.length - 8] ^= 1; // Damage the stored CRC, preserving the size and header.
    await writeFile(file + '.gz', corrupt);
    await assert.rejects(readModelFile(file), /压缩 GLB/);

    await writeFile(file, Buffer.from('bad GLB'));
    assert.throws(() => checkModelFile(file), /GLB 文件损坏/);
    await assert.rejects(readModelFile(file), /GLB 文件损坏/);
  } finally {
    await Promise.allSettled([unlink(file), unlink(file + '.gz')]);
    await rmdir(directory);
  }
});
