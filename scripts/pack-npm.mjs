#!/usr/bin/env node
/**
 * @chanlun/engine 多平台 npm 产物打包脚本
 *
 * 目录约定（与 napi-rs 官方 `napi create-npm-dir` / `napi artifacts` 生成的结构一致）：
 *   packages/chanlun-node/               主包（@chanlun/engine：index.js 加载器 + index.d.ts，不含二进制）
 *   packages/chanlun-node/npm/<abi>/     平台子包（@chanlun/engine-<abi>：仅含 chanlun-node.<abi>.node）
 *
 * 流程：
 *   1. 读取 package.json 的 napi.triples.additional（6 个平台），缺省时补齐 npm/<abi>/package.json 骨架
 *   2. 从 artifacts 目录（--from-artifacts，CI 下载的各平台 .node）或包目录（本地 napi build --platform 产物）收集二进制
 *   3. 同步主包 optionalDependencies
 *   4. npm pack 各完整子包 + 主包 → dist/npm/*.tgz（缺失二进制的平台跳过并提示）
 *
 * 用法：
 *   node scripts/pack-npm.mjs [--from-artifacts <dir>] [--out <dir>]
 */
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const pkgDir = path.join(here, '..', 'packages', 'chanlun-node');
const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] ? args[i + 1] : dflt;
};
const fromArtifacts = opt('--from-artifacts', '');
const outDir = path.resolve(opt('--out', path.join(here, '..', 'dist', 'npm')));

const pkgPath = path.join(pkgDir, 'package.json');
const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'));
const napi = pkg.napi || {};
const binaryName = napi.name || 'index';
const triples = (napi.triples && napi.triples.additional) || [];

/** Rust target triple → napi-rs 的 platformArchABI 及 npm 子包 os/cpu/libc 字段 */
function parseTriple(t) {
  const m = t.match(/^(x86_64|aarch64|arm64)-(.+)$/);
  if (!m) throw new Error('无法解析 triple: ' + t);
  const arch = m[1] === 'x86_64' ? 'x64' : 'arm64';
  const rest = m[2];
  let platform, os, libc;
  if (rest === 'apple-darwin') {
    platform = 'darwin';
    os = ['darwin'];
  } else if (rest.startsWith('unknown-linux-')) {
    platform = 'linux';
    os = ['linux'];
    libc = rest.endsWith('musl') ? ['musl'] : ['glibc'];
  } else if (rest === 'pc-windows-msvc') {
    platform = 'win32';
    os = ['win32'];
  } else {
    throw new Error('暂不支持的 triple: ' + t);
  }
  const abi = platform === 'linux' ? (libc[0] === 'musl' ? 'musl' : 'gnu') : platform === 'win32' ? 'msvc' : '';
  const platformArchABI = abi ? `${platform}-${arch}-${abi}` : `${platform}-${arch}`;
  return { triple: t, platformArchABI, os, cpu: [arch], libc };
}

const platforms = triples.map(parseTriple);
console.log(`[pack-npm] ${pkg.name}@${pkg.version}，平台 ${platforms.length} 个：${platforms.map((p) => p.platformArchABI).join(', ')}`);

fs.mkdirSync(outDir, { recursive: true });
const artifactsIndex = new Map();
if (fromArtifacts) {
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.name.endsWith('.node')) artifactsIndex.set(e.name, p);
    }
  };
  if (fs.existsSync(fromArtifacts)) walk(fromArtifacts);
}

// 1) 子包骨架（等价于 napi create-npm-dir 的输出）
for (const p of platforms) {
  const dir = path.join(pkgDir, 'npm', p.platformArchABI);
  fs.mkdirSync(dir, { recursive: true });
  const binName = `${binaryName}.${p.platformArchABI}.node`;
  const subPkgPath = path.join(dir, 'package.json');
  if (!fs.existsSync(subPkgPath)) {
    const sub = {
      name: `${pkg.name}-${p.platformArchABI}`,
      version: pkg.version,
      os: p.os,
      cpu: p.cpu,
      ...(p.libc ? { libc: p.libc } : {}),
      main: binName,
      files: [binName],
      description: `${pkg.name} 的 ${p.triple} 平台原生二进制`,
      license: pkg.license,
      repository: pkg.repository,
      publishConfig: { access: 'public' },
    };
    fs.writeFileSync(subPkgPath, JSON.stringify(sub, null, 2) + '\n', 'utf8');
    fs.writeFileSync(path.join(dir, 'README.md'), `# \`${pkg.name}-${p.platformArchABI}\`\n\nThis is the **${p.triple}** binary for \`${pkg.name}\`\n`, 'utf8');
  } else {
    // 已有骨架（例如 napi create-npm-dir 生成）→ 版本与仓库信息对齐
    const sub = JSON.parse(fs.readFileSync(subPkgPath, 'utf8'));
    sub.name = `${pkg.name}-${p.platformArchABI}`;
    sub.version = pkg.version;
    sub.repository = sub.repository || pkg.repository;
    fs.writeFileSync(subPkgPath, JSON.stringify(sub, null, 2) + '\n', 'utf8');
  }
  // 2) 收集二进制
  const dst = path.join(dir, binName);
  const srcCandidates = [artifactsIndex.get(binName), path.join(pkgDir, binName)];
  const src = srcCandidates.find((x) => x && fs.existsSync(x));
  if (src && path.resolve(src) !== path.resolve(dst)) fs.copyFileSync(src, dst);
}

// 3) 同步 optionalDependencies
pkg.optionalDependencies = Object.fromEntries(platforms.map((p) => [`${pkg.name}-${p.platformArchABI}`, pkg.version]));
fs.writeFileSync(pkgPath, JSON.stringify(pkg, null, 2) + '\n', 'utf8');

// 4) 打包：完整子包 + 主包
const packed = [];
const skipped = [];
for (const p of platforms) {
  const dir = path.join(pkgDir, 'npm', p.platformArchABI);
  const binName = `${binaryName}.${p.platformArchABI}.node`;
  if (!fs.existsSync(path.join(dir, binName))) {
    skipped.push(p.platformArchABI);
    continue;
  }
  execFileSync('npm', ['pack', '--pack-destination', outDir, '--silent'], { cwd: dir, stdio: ['ignore', 'ignore', 'inherit'] });
  packed.push(`${pkg.name}-${p.platformArchABI}@${pkg.version}`);
}
execFileSync('npm', ['pack', '--pack-destination', outDir, '--silent'], { cwd: pkgDir, stdio: ['ignore', 'ignore', 'inherit'] });

console.log(`[pack-npm] 已打包主包 ${pkg.name}@${pkg.version} → ${outDir}`);
for (const n of packed) console.log(`  ✓ ${n}`);
if (skipped.length) console.log(`  - 缺二进制、未打包的平台：${skipped.join(', ')}（CI 矩阵构建后补齐）`);
console.log('[pack-npm] 发布（需 NPM_TOKEN）：' + [pkg.name, ...packed.map((s) => s.replace(/@[^@]+$/, ''))].join(' '));
