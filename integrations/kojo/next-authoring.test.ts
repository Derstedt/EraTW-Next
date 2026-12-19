// Original interoperability tests. Composed into the pinned GPL editor checkout;
// no upstream implementation is copied into EraTW-Next.
import { readFileSync, mkdtempSync, copyFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import { beforeAll, afterAll, describe, it, expect } from 'vitest';
import type { Parser } from 'web-tree-sitter';
import { createParser, parseStructureText } from '../src/index';

const own = process.env.ERATW_NEXT_ROOT;
if (!own) throw new Error('ERATW_NEXT_ROOT must point to the reviewed EraTW-Next checkout.');
const workspace = mkdtempSync(join(tmpdir(), 'eratw-kojo-'));
const source = join(workspace, 'MAIN.ERB');
copyFileSync(join(own, 'integrations/gemuera/fixture/ERB/MAIN.ERB'), source);
let parser: Parser;

beforeAll(async () => {
  parser = await createParser(resolve('packages/erb-syntax-tree/tree-sitter-erb.wasm'));
}, 180_000);
afterAll(() => { parser?.delete(); rmSync(workspace, { recursive: true, force: true }); });

function author(request: object, write = false) {
  const args = ['-m', 'tools.authoring', '--workspace', workspace];
  if (write) args.push('--allow-write');
  const result = spawnSync(process.env.PYTHON_BIN ?? 'python', args, {
    cwd: own, input: JSON.stringify(request), encoding: 'utf8', timeout: 30_000,
    env: { ...process.env, PYTHONUTF8: '1' },
  });
  if (result.error) throw result.error;
  expect(result.status, result.stderr + result.stdout).toBe(0);
  const response = JSON.parse(result.stdout);
  expect(response.ok).toBe(true);
  return response.result;
}

function checkStructure(text: string): void {
  const tree = parseStructureText(parser, text.replace(/^\uFEFF/, ''));
  try {
    expect(tree.rootNode.hasError, tree.rootNode.toString()).toBe(false);
  } finally { tree.delete(); }
}

describe('EraTW-Next authoring ↔ real kojo structure parser', () => {
  it('parses the actual native execution fixture, not a substitute DSL', () => {
    const document = author({ operation: 'read', path: 'MAIN.ERB' });
    expect(document.text).toContain('CALLFORM NEXT_BRANCH_{10}');
    expect(document.text).toContain('SAVEDATA');
    checkStructure(document.text);
  });

  it('edits through JSON, re-parses in kojo, and restores exactly', () => {
    const original = readFileSync(source);
    const document = author({ operation: 'read', path: 'MAIN.ERB' });
    const old = 'NEXT_READY';
    const start = original.indexOf(Buffer.from(old));
    expect(start).toBeGreaterThanOrEqual(0);
    const edits = [{ start, end: start + old.length, expected: old,
      replacement: 'NEXT_READY_AUTHOR_早安🙂' }];
    const proposal = author({ operation: 'propose', path: 'MAIN.ERB',
      expected_revision: document.revision, edits });
    const applied = author({ operation: 'apply', path: 'MAIN.ERB',
      expected_revision: document.revision, edits }, true);
    expect(applied.revision).toBe(proposal.revision);
    const changed = author({ operation: 'read', path: 'MAIN.ERB' });
    expect(changed.text).toContain('NEXT_READY_AUTHOR_早安🙂');
    checkStructure(changed.text);
    author({ operation: 'restore', path: 'MAIN.ERB',
      expected_revision: applied.revision, backup_revision: document.revision }, true);
    expect(readFileSync(source).equals(original)).toBe(true);
  });

  it('does not silently accept a missing structural terminator', () => {
    const tree = parseStructureText(parser, '@BROKEN\nIF FLAG:0\nPRINTL hello\n');
    try { expect(tree.rootNode.hasError).toBe(true); }
    finally { tree.delete(); }
  });
});
// A successful CST parse is not semantic validation; the native workflow executes ERB separately.
