import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { hashSelectedFiles } from '../src/services/fileHashService.mjs';

function createFile(name, content, webkitRelativePath = '') {
  const bytes = Buffer.from(content);
  return {
    name,
    size: bytes.length,
    lastModified: 1,
    webkitRelativePath,
    stream: () => new Blob([bytes]).stream(),
  };
}

test('hashes streamed file bytes and uses the selected folder-relative path', async () => {
  const content = Buffer.alloc(1024 * 1024 + 17, 0x61);
  const file = createFile('evidence.bin', content, 'USB/evidence.bin');
  const progress = [];

  const [result] = await hashSelectedFiles([file], (update) => progress.push(update));
  const expected = createHash('sha256').update(content).digest('hex');

  assert.equal(result.path, 'USB/evidence.bin');
  assert.equal(result.size, content.length);
  assert.equal(result.sha256, expected);
  assert.ok(progress.some((update) => update.processedBytes > 0));
});

test('returns no results for an empty selection', async () => {
  assert.deepEqual(await hashSelectedFiles([]), []);
});

test('stops before reading when canceled', async () => {
  const controller = new AbortController();
  controller.abort();

  await assert.rejects(
    hashSelectedFiles([createFile('evidence.bin', 'data')], undefined, controller.signal),
    { name: 'AbortError' },
  );
});
