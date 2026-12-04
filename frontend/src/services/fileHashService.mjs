import { sha256 } from '@noble/hashes/sha256';
import { bytesToHex } from '@noble/hashes/utils';

const PROGRESS_INTERVAL_BYTES = 16 * 1024 * 1024;

function abortError() {
  const error = new Error('File hashing was canceled.');
  error.name = 'AbortError';
  return error;
}

export async function hashSelectedFiles(inputFiles, onProgress = () => {}, signal) {
  const files = Array.from(inputFiles || []);
  const totalBytes = files.reduce((total, file) => total + file.size, 0);
  const results = [];
  let processedBytes = 0;
  let lastReportedBytes = 0;

  for (let index = 0; index < files.length; index += 1) {
    if (signal?.aborted) throw abortError();

    const file = files[index];
    if (typeof file.stream !== 'function') {
      throw new Error(`The browser cannot stream "${file.name}" for hashing.`);
    }

    const hasher = sha256.create();
    const reader = file.stream().getReader();

    try {
      while (true) {
        if (signal?.aborted) {
          await reader.cancel();
          throw abortError();
        }

        const { done, value } = await reader.read();
        if (done) break;

        hasher.update(value);
        processedBytes += value.byteLength;
        if (processedBytes - lastReportedBytes >= PROGRESS_INTERVAL_BYTES) {
          onProgress({
            processedFiles: index,
            totalFiles: files.length,
            processedBytes,
            totalBytes,
            currentFile: file.webkitRelativePath || file.name,
          });
          lastReportedBytes = processedBytes;
        }
      }
    } catch (error) {
      if (error?.name === 'AbortError') throw error;
      throw new Error(`Could not read "${file.name}" while hashing.`, { cause: error });
    } finally {
      reader.releaseLock();
    }

    if (signal?.aborted) throw abortError();

    results.push({
      path: file.webkitRelativePath || file.name,
      size: file.size,
      lastModified: file.lastModified,
      sha256: bytesToHex(hasher.digest()),
    });

    onProgress({
      processedFiles: index + 1,
      totalFiles: files.length,
      processedBytes,
      totalBytes,
      currentFile: '',
    });
    lastReportedBytes = processedBytes;
  }

  return results;
}
