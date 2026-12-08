// pottage.test.mjs —— 第四消费路径 Pottage.py 的构建产物与端到端拉取/更新自证。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SITE_DIR = path.join(HERE, '..');
const DIST = path.join(SITE_DIR, 'dist');
const POTTAGE_SRC = path.join(SITE_DIR, 'Pottage.py');
const POTTAGE_DIST = path.join(DIST, 'machine', 'Pottage.py');

function makeFixtureFiles(baseUrl, rev) {
  const hash = rev === 1 ? 'aaaa1111bbbb2222' : 'cccc3333dddd4444';
  const pageLink = rev === 1
    ? `  旧课/\n    旧笔记  ${baseUrl}旧课/旧笔记.json\n`
    : `  新课/\n    新笔记  ${baseUrl}新课/新笔记.json\n`;
  const birthright = `<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="machine-hash" content="${hash}"><title>Birthright</title></head>
<body>
<p>符号 <a href="${baseUrl}symbols/index.json">${baseUrl}symbols/index.json</a></p>
<p>脚本 <a href="${baseUrl}Pottage.py">${baseUrl}Pottage.py</a></p>
<pre>index  ${baseUrl}index.json
${pageLink}</pre>
</body>
</html>
`;
  const files = {
    '/machine/Birthright.html': birthright,
    '/machine/symbols/index.json': JSON.stringify({
      packs: { 通用: { file: '通用.json', url: `${baseUrl}symbols/${encodeURIComponent('通用.json')}` } },
    }),
    '/machine/symbols/通用.json': JSON.stringify({ entries: [{ id: 'sym-U' }] }),
    '/machine/index.json': JSON.stringify({
      url: 'index.html', title: '首页', section: '', body: `首页第1段\n\n剩余见${baseUrl}index-piece-2.json`,
    }),
    '/machine/index-piece-2.json': JSON.stringify({ url: 'index.html', title: '首页', section: '', body: '首页第2段' }),
    '/machine/index/_index.json': JSON.stringify({
      url: 'index.html', title: '首页', sections: [{ id: 's1', heading: 'S1', chars: 3, file: 's1.json' }],
    }),
    '/machine/index/s1.json': JSON.stringify({ url: 'index.html', title: '首页', section: 'S1', body: '节内容' }),
  };
  if (rev === 1) {
    files['/machine/旧课/旧笔记.json'] = JSON.stringify({ url: '旧课/旧笔记.html', title: '旧', section: '', body: 'v1' });
  } else {
    files['/machine/新课/新笔记.json'] = JSON.stringify({ url: '新课/新笔记.html', title: '新', section: '', body: 'v2' });
  }
  return files;
}

function startMockServer(state) {
  const server = http.createServer((req, res) => {
    const reqPath = decodeURIComponent(req.url.split('?')[0]);
    state.hits.push(reqPath);
    const files = makeFixtureFiles(state.baseUrl, state.rev);
    if (!(reqPath in files)) {
      res.writeHead(404);
      res.end('not found');
      return;
    }
    const etag = state.sendEtag ? `"etag-v${state.rev}"` : null;
    if (etag && reqPath === '/machine/Birthright.html' && req.headers['if-none-match'] === etag) {
      res.writeHead(304, { ETag: etag });
      res.end();
      return;
    }
    const headers = { 'Content-Type': reqPath.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/json' };
    if (etag) headers.ETag = etag;
    res.writeHead(200, headers);
    res.end(files[reqPath]);
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      state.baseUrl = `http://127.0.0.1:${addr.port}/machine/`;
      resolve(server);
    });
  });
}

const execFileAsync = promisify(execFile);

async function runPottage(args) {
  const { stdout } = await execFileAsync('python3', [POTTAGE_DIST, ...args], { encoding: 'utf8' });
  return stdout;
}

test('dist/machine/Pottage.py 存在并与 Birthright.html 识别码并列发布', () => {
  assert.ok(existsSync(POTTAGE_SRC), '站点/Pottage.py 不存在');
  assert.ok(existsSync(POTTAGE_DIST), 'dist/machine/Pottage.py 不存在——先跑 node build.mjs');
  assert.equal(readFileSync(POTTAGE_DIST, 'utf8'), readFileSync(POTTAGE_SRC, 'utf8'));
  const html = readFileSync(path.join(DIST, 'machine', 'Birthright.html'), 'utf8');
  assert.match(html, /<meta name="machine-hash" content="[0-9a-f]{16}">/);
  assert.ok(html.includes('https://isui.ren/repo/S26-1_202609/machine/Pottage.py'));
});

test('Pottage.py 锚定 Birthright ETag：未变不拉，已变整目录删旧重拉且仅抓 /machine/', async () => {
  const state = { rev: 1, sendEtag: true, hits: [], baseUrl: '' };
  const server = await startMockServer(state);
  const tmp = mkdtempSync(path.join(os.tmpdir(), 'pottage-test-'));
  const outDir = path.join(tmp, 'bowl');
  try {
    const birthrightUrl = `${state.baseUrl}Birthright.html`;
    await runPottage(['-d', outDir, '-u', birthrightUrl]);

    assert.ok(state.hits.every((p) => p.startsWith('/machine/')), `越界抓取了非 /machine/ 路径：${state.hits.join(', ')}`);
    assert.ok(existsSync(path.join(outDir, '旧课/旧笔记.json')));
    assert.ok(existsSync(path.join(outDir, 'symbols/通用.json')));
    assert.ok(existsSync(path.join(outDir, 'index/s1.json')));
    const localBirthright = readFileSync(path.join(outDir, 'Birthright.html'), 'utf8');
    assert.ok(localBirthright.includes('旧课/旧笔记.json'));
    assert.ok(localBirthright.includes(`${state.baseUrl}Pottage.py`));
    const piece1 = JSON.parse(readFileSync(path.join(outDir, 'index.json'), 'utf8'));
    assert.ok(piece1.body.endsWith('剩余见index-piece-2.json'));

    state.hits.length = 0;
    const marker = path.join(outDir, 'keep-check.txt');
    writeFileSync(marker, 'unchanged', 'utf8');
    const skipOut = await runPottage(['update', '-d', outDir, '-u', birthrightUrl]);
    assert.match(skipOut, /跳过拉取/);
    assert.deepEqual(state.hits, ['/machine/Birthright.html']);
    assert.ok(existsSync(marker), 'ETag 未变时不应删除目录');

    state.rev = 2;
    state.hits.length = 0;
    const updOut = await runPottage(['update', '-d', outDir, '-u', birthrightUrl]);
    assert.match(updOut, /已删旧重拉/);
    assert.ok(!existsSync(marker), '更新后旧目录残留文件必须被彻底删除');
    assert.ok(!existsSync(path.join(outDir, '旧课/旧笔记.json')), '下线旧页面不能残留');
    assert.ok(existsSync(path.join(outDir, '新课/新笔记.json')), '新页面必须到位');
  } finally {
    server.close();
    rmSync(tmp, { recursive: true, force: true });
  }
});

test('Pottage.py 在无 ETag 响应头时回退使用 Birthright 头部识别码判定更新', async () => {
  const state = { rev: 1, sendEtag: false, hits: [], baseUrl: '' };
  const server = await startMockServer(state);
  const tmp = mkdtempSync(path.join(os.tmpdir(), 'pottage-noetag-'));
  const outDir = path.join(tmp, 'bowl');
  try {
    const birthrightUrl = `${state.baseUrl}Birthright.html`;
    await runPottage(['-d', outDir, '-u', birthrightUrl]);
    state.hits.length = 0;
    const skipOut = await runPottage(['update', '-d', outDir, '-u', birthrightUrl]);
    assert.match(skipOut, /跳过拉取/);
    assert.deepEqual(state.hits, ['/machine/Birthright.html']);

    state.rev = 2;
    const updOut = await runPottage(['update', '-d', outDir, '-u', birthrightUrl]);
    assert.match(updOut, /已删旧重拉/);
    assert.ok(!existsSync(path.join(outDir, '旧课/旧笔记.json')));
    assert.ok(existsSync(path.join(outDir, '新课/新笔记.json')));
  } finally {
    server.close();
    rmSync(tmp, { recursive: true, force: true });
  }
});
