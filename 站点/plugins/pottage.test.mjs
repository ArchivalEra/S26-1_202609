// pottage.test.mjs —— 第四消费路径 Pottage.py + Pottage.tar.zst 的极简同步与 <5MB 压缩自证。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { execFile } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import zlib from 'node:zlib';

const execFileAsync = promisify(execFile);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SITE_DIR = path.join(HERE, '..');
const DIST = path.join(SITE_DIR, 'dist');
const POTTAGE_SRC = path.join(SITE_DIR, 'Pottage.py');
const POTTAGE_DIST = path.join(DIST, 'machine', 'Pottage.py');
const POTTAGE_ARCHIVE = path.join(DIST, 'machine', 'Pottage.tar.zst');
const CARRIER = 'S26-1课程知识库Pottage载体';

function tarOct(n, len) {
  return n.toString(8).padStart(len - 1, '0') + '\0';
}

function makeTarHeader(nameBuf, size, typeChar) {
  const h = Buffer.alloc(512);
  nameBuf.copy(h, 0, 0, Math.min(100, nameBuf.length));
  h.write(tarOct(0o644, 8), 100);
  h.write(tarOct(0, 8), 108);
  h.write(tarOct(0, 8), 116);
  h.write(tarOct(size, 12), 124);
  h.write(tarOct(1767225600, 12), 136);
  h.fill(' ', 148, 156);
  h[156] = typeChar.charCodeAt(0);
  h.write('ustar\0' + '00', 257);
  let sum = 0;
  for (let i = 0; i < 512; i += 1) sum += h[i];
  h.write(tarOct(sum, 7) + ' ', 148);
  return h;
}

function buildTarZstBuffer(entries) {
  const chunks = [];
  for (const [name, content] of Object.entries(entries).sort(([a], [b]) => a.localeCompare(b))) {
    const data = Buffer.from(content, 'utf8');
    const nameBuf = Buffer.from(name, 'utf8');
    chunks.push(makeTarHeader(nameBuf, data.length, '0'), data);
    const rem = data.length % 512;
    if (rem) chunks.push(Buffer.alloc(512 - rem));
  }
  chunks.push(Buffer.alloc(1024));
  return zlib.zstdCompressSync(Buffer.concat(chunks), {
    params: { [zlib.constants.ZSTD_c_compressionLevel]: 19 },
  });
}

function makeFixture(baseUrl, rev) {
  const hash = rev === 1 ? 'aaaa1111bbbb2222' : 'cccc3333dddd4444';
  const pageLink = rev === 1
    ? `  旧课/\n    旧笔记  ${baseUrl}旧课/旧笔记.json\n`
    : `  新课/\n    新笔记  ${baseUrl}新课/新笔记.json\n`;
  const birthright = `<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="machine-hash" content="${hash}"><title>Birthright</title></head>
<body>
<p>符号 <a href="${baseUrl}symbols/index.json">${baseUrl}symbols/index.json</a></p>
<p>脚本 <a href="${baseUrl}Pottage.py">${baseUrl}Pottage.py</a> · <a href="${baseUrl}Pottage.tar.zst">${baseUrl}Pottage.tar.zst</a></p>
<pre>index  ${baseUrl}index.json
${pageLink}</pre>
</body>
</html>
`;
  const entries = {
    'symbols/index.json': JSON.stringify({
      packs: { 通用: { file: '通用.json', url: `${baseUrl}symbols/${encodeURIComponent('通用.json')}` } },
    }),
    'symbols/通用.json': JSON.stringify({ entries: [{ id: 'sym-U' }] }),
    'index.json': JSON.stringify({
      url: 'index.html', title: '首页', section: '', body: `首页第1段\n\n剩余见${baseUrl}index-piece-2.json`,
    }),
    'index-piece-2.json': JSON.stringify({ url: 'index.html', title: '首页', section: '', body: '首页第2段' }),
    'index/_index.json': JSON.stringify({
      url: 'index.html', title: '首页', sections: [{ id: 's1', heading: 'S1', chars: 3, file: 's1.json' }],
    }),
    'index/s1.json': JSON.stringify({ url: 'index.html', title: '首页', section: 'S1', body: '节内容' }),
  };
  if (rev === 1) {
    entries['旧课/旧笔记.json'] = JSON.stringify({ url: '旧课/旧笔记.html', title: '旧', section: '', body: 'v1' });
  } else {
    entries['新课/新笔记.json'] = JSON.stringify({ url: '新课/新笔记.html', title: '新', section: '', body: 'v2' });
  }
  return { birthright, archive: buildTarZstBuffer(entries) };
}

function serveBirthright(state, res, birthright) {
  if (state.failBirthrightOnce > 0) {
    state.failBirthrightOnce -= 1;
    res.writeHead(502);
    res.end('temporary 502');
    return;
  }
  res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
  res.end(birthright);
}

function serveArchiveRange(state, req, res, archive) {
  const rangeHeader = req.headers.range || '';
  if (state.ranges && rangeHeader) state.ranges.push(rangeHeader);
  const match = /^bytes=(\d+)-$/.exec(rangeHeader);
  if (!match || state.supportRange === false) return false;
  const start = Number(match[1]);
  if (start >= archive.length) {
    res.writeHead(416, { 'Content-Range': `bytes */${archive.length}` });
    res.end();
    return true;
  }
  const slice = archive.subarray(start);
  res.writeHead(206, {
    'Content-Type': 'application/zstd',
    'Content-Length': String(slice.length),
    'Content-Range': `bytes ${start}-${archive.length - 1}/${archive.length}`,
    ETag: '"mock-etag-v1"',
  });
  res.end(slice);
  return true;
}

function serveArchive(state, req, res, archive) {
  if (state.failArchiveOnce > 0) {
    state.failArchiveOnce -= 1;
    res.writeHead(503);
    res.end('temporary 503');
    return;
  }
  if (serveArchiveRange(state, req, res, archive)) return;
  res.writeHead(200, {
    'Content-Type': 'application/zstd',
    'Content-Length': String(archive.length),
    ETag: '"mock-etag-v1"',
  });
  if (state.stallArchiveOnce > 0) {
    // 发半包后既不结束也不断开，模拟弱网链路停滞
    state.stallArchiveOnce -= 1;
    res.write(archive.subarray(0, Math.max(1, Math.floor(archive.length / 2))));
    return;
  }
  if (state.truncateArchiveOnce > 0) {
    state.truncateArchiveOnce -= 1;
    res.end(archive.subarray(0, Math.max(1, Math.floor(archive.length / 2))));
    return;
  }
  res.end(archive);
}

function startMockServer(state) {
  const server = http.createServer((req, res) => {
    const reqPath = decodeURIComponent(req.url.split('?')[0]);
    state.hits.push(reqPath);
    if (state.userAgents) state.userAgents.push(req.headers['user-agent'] || '');
    const fixedStatus = state.failStatus || (state.failMode ? 502 : 0);
    if (fixedStatus) {
      res.writeHead(fixedStatus);
      res.end('error');
      return;
    }
    const { birthright, archive } = makeFixture(state.baseUrl, state.rev);
    if (reqPath === '/machine/Birthright.html') return serveBirthright(state, res, birthright);
    if (reqPath === '/machine/Pottage.tar.zst') return serveArchive(state, req, res, archive);
    res.writeHead(404);
    res.end('not found');
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      state.baseUrl = `http://127.0.0.1:${addr.port}/machine/`;
      resolve(server);
    });
  });
}

async function runPottage(args, cwd) {
  const { stdout } = await execFileAsync('python3', [POTTAGE_DIST, ...args], {
    encoding: 'utf8',
    cwd,
  });
  return stdout;
}

test('dist/machine/Pottage.tar.zst 体积 < 5MB 且与 Pottage.py / Birthright.html 同步发布', () => {
  assert.ok(existsSync(POTTAGE_SRC), '站点/Pottage.py 不存在');
  assert.ok(existsSync(POTTAGE_DIST), 'dist/machine/Pottage.py 不存在——先跑 node build.mjs');
  assert.ok(existsSync(POTTAGE_ARCHIVE), 'dist/machine/Pottage.tar.zst 不存在——先跑 node build.mjs');
  const size = statSync(POTTAGE_ARCHIVE).size;
  assert.ok(size < 5 * 1024 * 1024, `Pottage.tar.zst 体积 ${size} 超过 5MB 上限`);
  assert.equal(readFileSync(POTTAGE_DIST, 'utf8'), readFileSync(POTTAGE_SRC, 'utf8'));
  const html = readFileSync(path.join(DIST, 'machine', 'Birthright.html'), 'utf8');
  assert.match(html, /<meta name="machine-hash" content="[0-9a-f]{16}">/);
  assert.ok(html.includes('https://isui.ren/repo/S26-1_202609/machine/Pottage.py'));
  assert.ok(html.includes('https://isui.ren/repo/S26-1_202609/machine/Pottage.tar.zst'));
});

test('Pottage.py 每次必抓 Birthright：先缓存识别码再比对，变化才删子目录重解 tar.zst', async () => {
  const state = { rev: 1, failMode: false, hits: [], baseUrl: '' };
  const server = await startMockServer(state);
  const workspace = mkdtempSync(path.join(os.tmpdir(), 'pottage-zst-'));
  const carrier = path.join(workspace, CARRIER);
  try {
    const birthrightUrl = `${state.baseUrl}Birthright.html`;
    await runPottage(['-u', birthrightUrl], workspace);

    assert.deepEqual(state.hits, ['/machine/Birthright.html', '/machine/Pottage.tar.zst']);
    assert.ok(!existsSync(path.join(workspace, '.etag')), '不应生成任何 .etag 文件');
    assert.ok(existsSync(path.join(workspace, 'Birthright.html')), '同级必须有 Birthright.html');
    assert.ok(existsSync(path.join(carrier, '旧课/旧笔记.json')));
    assert.ok(existsSync(path.join(carrier, 'symbols/通用.json')));
    assert.ok(existsSync(path.join(carrier, 'index/s1.json')));
    const localBirthright = readFileSync(path.join(workspace, 'Birthright.html'), 'utf8');
    assert.ok(localBirthright.includes(`${CARRIER}/旧课/旧笔记.json`));
    assert.ok(localBirthright.includes(`${CARRIER}/symbols/index.json`));
    const piece1 = JSON.parse(readFileSync(path.join(carrier, 'index.json'), 'utf8'));
    assert.ok(piece1.body.endsWith('剩余见index-piece-2.json'));

    state.hits.length = 0;
    const marker = path.join(carrier, 'keep-check.txt');
    writeFileSync(marker, 'unchanged', 'utf8');
    const skipOut = await runPottage(['-u', birthrightUrl], workspace);
    assert.match(skipOut, /识别码未变/);
    assert.deepEqual(state.hits, ['/machine/Birthright.html']);
    assert.ok(existsSync(marker), '识别码未变时不应删子目录');

    state.rev = 2;
    state.hits.length = 0;
    const updOut = await runPottage(['-u', birthrightUrl], workspace);
    assert.match(updOut, /完成/);
    assert.deepEqual(state.hits, ['/machine/Birthright.html', '/machine/Pottage.tar.zst']);
    assert.ok(!existsSync(marker), '更新后旧子目录残留文件必须被删掉');
    assert.ok(!existsSync(path.join(carrier, '旧课/旧笔记.json')), '下线旧页面不能残留');
    assert.ok(existsSync(path.join(carrier, '新课/新笔记.json')), '新页面必须解压到位');
  } finally {
    server.close();
    rmSync(workspace, { recursive: true, force: true });
  }
});

test('Pottage.py 在网络异常或非 200 时报错 fetch failed 且退出非零', async () => {
  const state = { rev: 1, failMode: true, hits: [], baseUrl: '' };
  const server = await startMockServer(state);
  const workspace = mkdtempSync(path.join(os.tmpdir(), 'pottage-err-'));
  try {
    await assert.rejects(
      runPottage(['-u', `${state.baseUrl}Birthright.html`, '--retries', '3'], workspace),
      (err) => err.code === 1 && /fetch failed/.test(err.stderr) && /已连续失败 3 次/.test(err.stderr),
    );
    assert.equal(state.hits.length, 3, '502 应按 --retries 3 连续尝试 3 次');

    state.hits.length = 0;
    state.failMode = false;
    state.failStatus = 404;
    await assert.rejects(
      runPottage(['-u', `${state.baseUrl}Birthright.html`], workspace),
      (err) => err.code === 1 && /HTTP 404/.test(err.stderr),
    );
    assert.equal(state.hits.length, 1, '404 非临时错误不应重试');
  } finally {
    server.close();
    rmSync(workspace, { recursive: true, force: true });
  }
});

test('Pottage.py 发送 User-Agent 并在 Birthright/大包临时失败或截断时自动重试成功', async () => {
  const state = {
    rev: 1,
    failMode: false,
    failBirthrightOnce: 1,
    failArchiveOnce: 1,
    truncateArchiveOnce: 1,
    hits: [],
    userAgents: [],
    ranges: [],
    baseUrl: '',
  };
  const server = await startMockServer(state);
  const workspace = mkdtempSync(path.join(os.tmpdir(), 'pottage-retry-'));
  const carrier = path.join(workspace, CARRIER);
  try {
    const birthrightUrl = `${state.baseUrl}Birthright.html`;
    const out = await runPottage(['-u', birthrightUrl, '--retries', '4'], workspace);
    assert.match(out, /第 2\/4 次重试/);
    assert.match(out, /断点续传/);
    assert.match(out, /完成/);
    assert.deepEqual(state.hits, [
      '/machine/Birthright.html',
      '/machine/Birthright.html',
      '/machine/Pottage.tar.zst',
      '/machine/Pottage.tar.zst',
      '/machine/Pottage.tar.zst',
    ]);
    assert.equal(state.ranges.length, 1, '半包截断后应带 Range 头断点续传');
    assert.match(state.ranges[0], /^bytes=\d+-$/);
    assert.ok(state.userAgents.length === 5);
    for (const ua of state.userAgents) {
      assert.ok(ua.startsWith('Mozilla/5.0'), `默认 User-Agent 异常: ${ua}`);
      assert.ok(!/Python-urllib/i.test(ua), `不应发送 Python-urllib UA: ${ua}`);
    }
    assert.ok(existsSync(path.join(carrier, '旧课/旧笔记.json')));

    state.hits.length = 0;
    state.userAgents.length = 0;
    await runPottage(['-u', birthrightUrl, '--user-agent', 'CustomAgent/2.0'], workspace);
    assert.deepEqual(state.userAgents, ['CustomAgent/2.0']);
  } finally {
    server.close();
    rmSync(workspace, { recursive: true, force: true });
  }
});

test('Pottage.py 链路停滞超过 --timeout 即断开重连，并用 Range 从断点续传', async () => {
  const state = { rev: 1, failMode: false, stallArchiveOnce: 1, hits: [], ranges: [], baseUrl: '' };
  const server = await startMockServer(state);
  const workspace = mkdtempSync(path.join(os.tmpdir(), 'pottage-stall-'));
  try {
    const t0 = Date.now();
    const out = await runPottage(['-u', `${state.baseUrl}Birthright.html`, '--timeout', '1', '--retries', '1'], workspace);
    const elapsed = Date.now() - t0;
    assert.match(out, /停滞超时，立即从断点续传/);
    assert.match(out, /完成/);
    assert.ok(elapsed < 8000, `停滞后应约 1s 内重连，实际耗时 ${elapsed}ms`);
    assert.deepEqual(state.hits, ['/machine/Birthright.html', '/machine/Pottage.tar.zst', '/machine/Pottage.tar.zst']);
    assert.equal(state.ranges.length, 1, '停滞重连必须带 Range 续传而非从头下载');
    assert.ok(existsSync(path.join(workspace, CARRIER, '旧课/旧笔记.json')));
  } finally {
    server.closeAllConnections();
    server.close();
    rmSync(workspace, { recursive: true, force: true });
  }
});
