import { closeSync, fstatSync, openSync, readSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { promisify } from 'node:util';
import { gunzip } from 'node:zlib';

const decompress = promisify(gunzip);
const maxModelBytes = 256 * 1024 * 1024;
const missing = (error: unknown) => (error as NodeJS.ErrnoException)?.code === 'ENOENT';

function validHeader(header: Buffer, length: number) {
  return length >= 20 && header.length >= 12 && header.toString('ascii', 0, 4) === 'glTF' &&
    header.readUInt32LE(4) === 2 && header.readUInt32LE(8) === length;
}

// Check the selected file without reading a whole scene during character
// selection. Full gzip integrity and GLB length are checked on the asset call.
export function checkModelFile(file: string) {
  let fd: number;
  let compressed = false;
  try { fd = openSync(file, 'r'); }
  catch (error) {
    if (!missing(error)) throw error;
    fd = openSync(file + '.gz', 'r');
    compressed = true;
  }
  try {
    const size = fstatSync(fd).size;
    const header = Buffer.alloc(12);
    if (readSync(fd, header, 0, header.length, 0) !== header.length) throw Error('GLB 文件损坏');
    if (!compressed) {
      if (!validHeader(header, size)) throw Error('GLB 文件损坏');
      return;
    }
    if (size < 20 || header[0] !== 0x1f || header[1] !== 0x8b || header[2] !== 8) throw Error('压缩 GLB 文件损坏');
    if (readSync(fd, header, 0, 4, size - 4) !== 4) throw Error('压缩 GLB 文件损坏');
    const unpacked = header.readUInt32LE(0);
    if (unpacked < 20 || unpacked > maxModelBytes) throw Error('压缩 GLB 大小无效');
  } finally { closeSync(fd); }
}

export async function readModelFile(file: string): Promise<ArrayBuffer> {
  let bytes: Buffer;
  try { bytes = await readFile(file); }
  catch (error) {
    if (!missing(error)) throw error;
    const compressed = await readFile(file + '.gz');
    try { bytes = await decompress(compressed, { maxOutputLength: maxModelBytes }); }
    catch { throw Error('压缩 GLB 无法解压或校验未通过'); }
  }
  if (!validHeader(bytes, bytes.length)) throw Error('GLB 文件损坏');
  const { buffer, byteOffset, byteLength } = bytes;
  if (buffer instanceof ArrayBuffer && byteOffset === 0 && byteLength === buffer.byteLength) return buffer;
  return buffer.slice(byteOffset, byteOffset + byteLength) as ArrayBuffer;
}
