import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createInterface } from 'node:readline';
import { once } from 'node:events';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Ajv } from 'ajv';
import { createServer as createProxy } from 'node:http';
import { connect } from 'node:net';
import type { Duplex } from 'node:stream';
import type { BotSnapshot, Event, Frame, Request, Response } from '../generated/protocol.js';

const validator = new Ajv({ strict: false });
const schema = JSON.parse(readFileSync(new URL('../../../protocol/bridge.schema.json', import.meta.url), 'utf8')) as { $id: string };
validator.addSchema(schema);
const validateFrame = validator.getSchema<Frame>(`${schema.$id}#/$defs/frame`)!;
const validateSnapshot = validator.getSchema<BotSnapshot>(`${schema.$id}#/$defs/botSnapshot`)!;

function launch(file: string, config?: Record<string, unknown>, environment: NodeJS.ProcessEnv = {}, nodeArguments: string[] = []) {
  const child = spawn(process.execPath, [...nodeArguments, new URL(file, import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')], {
    env: { ...process.env, ...environment, MAICRAFT_WORKER_CONFIG: JSON.stringify(config) },
    stdio: 'pipe'
  });
  const frames: unknown[] = [];
  const notifications = new Set<() => void>();
  let stderr = '';
  child.stderr.setEncoding('utf8').on('data', (value: string) => { stderr += value; });
  createInterface({ input: child.stdout }).on('line', (line) => {
    frames.push(JSON.parse(line) as unknown);
    for (const notify of notifications) notify();
  });
  return {
    child,
    frames,
    get stderr() { return stderr; },
    wait: async <T>(predicate: (value: unknown) => value is T): Promise<T> => {
      const found = frames.find(predicate);
      if (found) return found;
      return await new Promise<T>((resolve, reject) => {
        const timer = setTimeout(() => {
          notifications.delete(check);
          reject(new Error(`等待子进程输出超时；stderr=${stderr}；frames=${JSON.stringify(frames)}`));
        }, 15000);
        const check = (): void => {
          const value = frames.find(predicate);
          if (!value) return;
          clearTimeout(timer);
          notifications.delete(check);
          resolve(value);
        };
        notifications.add(check);
      });
    }
  };
}

function config(port: number, version = '1.21.1', extra: Record<string, unknown> = {}) {
  return { host: '127.0.0.1', port, username: 'MaiCraftTest', auth: 'offline', version, edition: 'java', release: 'release', experimental: version === '26.3', profiles_folder: 'test-profiles', chat_cooldown_ms: 1000, ...extra };
}

function request(child: ChildProcessWithoutNullStreams, action: Request['action'], requestId: string, payload: object = {}, extra: object = {}): void {
  child.stdin.write(`${JSON.stringify({ version: 1, kind: 'request', request_id: requestId, action, payload, deadline_ms: Date.now() + 10000, ...extra })}\n`);
}

const isEvent = (name: Event['event']) => (value: unknown): value is Event => {
  if (!validateFrame(value)) return false;
  const frame = value as Frame;
  return frame.kind === 'event' && frame.event === name;
};
const isResponse = (id: string) => (value: unknown): value is Response => {
  if (!validateFrame(value)) return false;
  const frame = value as Frame;
  return frame.kind === 'response' && frame.request_id === id;
};
type ServerEvent = { event: string; attempts?: number; password_matches?: boolean; joins?: number; clients?: number; login_attempts?: number };
const isServerEvent = (name: string) => (value: unknown): value is ServerEvent => typeof value === 'object' && value !== null && 'event' in value && value.event === name;
const snapshotWhere = (predicate: (snapshot: BotSnapshot) => boolean) => (value: unknown): value is Extract<Event, { event: 'snapshot' }> =>
  isEvent('snapshot')(value) && value.event === 'snapshot' && predicate(value.payload.snapshot);

test('非实验26.3、未知版本和Microsoft不支持的配置在联网前拒绝', async () => {
  for (const extra of [
    { experimental: false }, { version: '26.2' },
    { auth: 'microsoft', proxy_url: 'http://127.0.0.1:1' },
    { auth: 'microsoft', login_password_env: 'MAICRAFT_TEST_LOGIN_PASSWORD' },
    { auth: 'microsoft', profiles_folder: 'relative-cache' }
  ]) {
    const worker = launch('../index.js', config(1, '26.3', extra));
    const closed = once(worker.child, 'exit');
    const error = await worker.wait(isEvent('error'));
    assert.equal(error.event, 'error');
    assert.equal(worker.frames.some(isEvent('ready')), false);
    assert.equal((await closed)[0], 1);
    assert.ok(worker.frames.every((frame) => validateFrame(frame)));
    assert.equal(worker.stderr, '');
  }
});

test('Microsoft缓存路径不可用时不回退、不请求授权', async (context) => {
  const directory = mkdtempSync(join(tmpdir(), 'maicraft-ms-cache-'));
  context.after(() => rmSync(directory, { recursive: true, force: true }));
  const cacheFile = join(directory, 'existing-file');
  writeFileSync(cacheFile, 'existing contents');
  const worker = launch('../index.js', config(1, '26.3', { auth: 'microsoft', profiles_folder: cacheFile }));
  const closed = once(worker.child, 'exit');
  const error = await worker.wait(isEvent('error'));
  assert.equal(error.event, 'error');
  if (error.event === 'error') assert.equal(error.payload.code, 'microsoft_cache_unavailable');
  assert.equal(worker.frames.some(isEvent('ready')), false);
  assert.equal(worker.frames.some(isEvent('microsoft_device_code')), false);
  assert.equal((await closed)[0], 1);
  assert.equal(readFileSync(cacheFile, 'utf8'), 'existing contents');
});

for (const scenario of ['shutdown', 'timeout', 'request-failure', 'invalid-code', 'denied']) test(`Microsoft设备授权${scenario}：仅提示安全字段、无提前上线或秘密输出`, async (context) => {
  const directory = mkdtempSync(join(tmpdir(), 'maicraft-ms-auth-'));
  context.after(() => rmSync(directory, { recursive: true, force: true }));
  const worker = launch('../index.js', config(1, '26.3', {
    auth: 'microsoft', profiles_folder: join(directory, 'profiles'),
    microsoft_timeout_ms: scenario === 'timeout' ? 1500 : 12000
  }), {
    MAICRAFT_TEST_MICROSOFT_FETCH: scenario,
    HTTPS_PROXY: 'http://unused.invalid:1', NODE_USE_ENV_PROXY: '1', DEBUG: '*'
  }, ['--import', new URL('./fixtures/microsoft-fetch.js', import.meta.url).href]);
  context.after(() => worker.child.kill());
  const closed = once(worker.child, 'exit');
  await worker.wait(isEvent('ready'));
  if (scenario === 'shutdown' || scenario === 'timeout') {
    const prompt = await worker.wait(isEvent('microsoft_device_code'));
    assert.equal(prompt.event, 'microsoft_device_code');
    if (prompt.event === 'microsoft_device_code') assert.deepEqual(prompt.payload, {
      verification_uri: 'https://www.microsoft.com/link', user_code: 'TEST-CODE', expires_in: 900
    });
    request(worker.child, 'health', 'microsoft-pending-health');
    const health = await worker.wait(isResponse('microsoft-pending-health'));
    assert.ok(health.ok);
    if (health.ok) {
      assert.equal(health.result.authenticated, false);
      assert.equal(health.result.connected, false);
    }
  }
  if (scenario === 'shutdown') {
    request(worker.child, 'shutdown', 'microsoft-stop');
    assert.ok((await worker.wait(isResponse('microsoft-stop'))).ok);
    assert.equal((await closed)[0], 0);
  }
  if (scenario !== 'shutdown') {
    const error = await worker.wait(isEvent('error'));
    assert.equal(error.event, 'error');
    if (error.event === 'error') {
      assert.equal(error.payload.code, scenario === 'timeout' ? 'microsoft_auth_timeout' : scenario === 'denied' ? 'microsoft_auth_rejected' : 'microsoft_auth_failed');
      assert.equal(error.payload.retryable, false);
    }
    assert.equal((await closed)[0], 1);
  }
  assert.equal(worker.frames.some(isEvent('spawn')), false);
  assert.equal(worker.frames.some((value) => isEvent('authentication')(value) && value.event === 'authentication' && value.payload.state === 'authenticated'), false);
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  assert.equal(JSON.stringify(worker.frames).includes('acceptance-secret-value'), false);
  assert.equal(worker.stderr, '');
});

for (const version of ['1.21.1', '26.3']) test(`真实协议服${version}：出生、聊天、deadline、取消、死亡重生、断线、关闭`, async (context) => {
  const server = launch('../scripts/test-server.js', undefined, { MAICRAFT_TEST_VERSION: version });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number; version: string } => typeof value === 'object' && value !== null && 'port' in value);
  assert.equal(listening.version, version);
  const worker = launch('../index.js', config(listening.port, version));
  context.after(() => { worker.child.kill(); });
  await worker.wait(isEvent('ready'));
  await worker.wait(isEvent('spawn'));
  const chat = await worker.wait(isEvent('chat'));
  assert.equal(chat.event, 'chat');
  if (chat.event !== 'chat') return;
  assert.equal(chat.payload.username, 'Tester');
  assert.equal(chat.payload.message, '你好，MaiCraft');
  request(worker.child, 'health', 'health');
  const health = await worker.wait(isResponse('health'));
  assert.ok(health.ok);
  if (health.ok) {
    assert.equal(health.result.connected, true);
    assert.equal(health.result.authenticated, true);
    assert.equal(health.result.version, version);
    assert.equal(health.result.protocol_version, version === '26.3' ? 777 : 767);
  }
  request(worker.child, 'observe', 'observe');
  assert.ok((await worker.wait(isResponse('observe'))).ok);
  request(worker.child, 'chat_action', 'first', { text: '真实出站聊天 https://example.com' });
  assert.ok((await worker.wait(isResponse('first'))).ok);
  const received = await server.wait((value): value is { event: string; message: string } => typeof value === 'object' && value !== null && 'event' in value && value.event === 'chat');
  assert.equal(received.message, '真实出站聊天 https://example.com');
  request(worker.child, 'chat_action', 'expired', { text: '过期不发送' }, { deadline_ms: Date.now() - 1 });
  const expired = await worker.wait(isResponse('expired'));
  assert.equal(expired.ok, false);
  if (!expired.ok) assert.equal(expired.error.code, 'deadline_exceeded');
  request(worker.child, 'chat_action', 'cancelled-chat', { text: '取消不发送' }, { cancellation_id: 'cancel-one' });
  request(worker.child, 'cancel', 'cancel', { cancellation_id: 'cancel-one' });
  const cancelled = await worker.wait(isResponse('cancel'));
  assert.ok(cancelled.ok);
  if (cancelled.ok) assert.equal(cancelled.result.cancelled, true);
  const cancelledChat = await worker.wait(isResponse('cancelled-chat'));
  assert.equal(cancelledChat.ok, false);
  if (!cancelledChat.ok) assert.equal(cancelledChat.error.code, 'cancelled');
  server.child.stdin.write('death\n');
  await worker.wait(isEvent('death'));
  server.child.stdin.write('respawn\n');
  await worker.wait(isEvent('respawn'));
  await new Promise((resolve) => setTimeout(resolve, 1200));
  assert.equal(server.frames.filter((frame) => typeof frame === 'object' && frame !== null && 'event' in frame && frame.event === 'chat').length, 1);
  const closed = once(worker.child, 'exit');
  server.child.stdin.write('disconnect\n');
  await worker.wait(isEvent('kicked'));
  await worker.wait(isEvent('disconnected'));
  assert.equal((await closed)[0], 0);
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  assert.equal(worker.stderr, '');
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  assert.equal((await serverClosed)[0], 0);
});

for (const version of ['1.21.1', '26.3']) test(`状态快照${version}：移动、生命、实体、库存、方块与世代清理`, async (context) => {
  const server = launch('../scripts/test-server.js', undefined, { MAICRAFT_TEST_VERSION: version });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  const worker = launch('../index.js', config(listening.port, version));
  context.after(() => { worker.child.kill(); });
  const initial = await worker.wait(snapshotWhere((snapshot) => snapshot.connection.state === 'online' && snapshot.blocks.length === 27 && snapshot.health === 20));
  assert.equal(initial.payload.snapshot.snapshot_version, 1);
  assert.equal(initial.payload.snapshot.server.version, version);
  assert.equal(initial.payload.snapshot.server.port, listening.port);
  assert.equal(initial.payload.snapshot.player.username, 'MaiCraftTest');
  assert.deepEqual(initial.payload.snapshot.position, { x: 8, y: 64, z: 8 });
  assert.equal(initial.payload.snapshot.hunger, 20);
  assert.equal(initial.payload.snapshot.blocks.filter((block) => block.name === 'stone').length, 9);
  assert.equal(initial.payload.snapshot.task, null);
  assert.equal(initial.payload.snapshot.danger, null);
  const first = worker.frames.find(snapshotWhere(() => true));
  assert.ok(first);
  assert.equal(first.payload.changed.length, 13);

  server.child.stdin.write('move\n');
  const moved = await worker.wait(snapshotWhere((snapshot) => snapshot.position?.x === 9));
  assert.ok(moved.payload.changed.includes('position'));
  assert.ok(moved.payload.changed.includes('blocks'));
  server.child.stdin.write('hurt\n');
  const hurt = await worker.wait(snapshotWhere((snapshot) => snapshot.health === 12 && snapshot.hunger === 15));
  assert.ok(hurt.payload.changed.includes('health'));
  assert.ok(hurt.payload.changed.includes('hunger'));
  server.child.stdin.write('entity-spawn\n');
  const appeared = await worker.wait(snapshotWhere((snapshot) => snapshot.entities.some((entity) => entity.id === 100 && entity.position.x === 13)));
  assert.ok(appeared.payload.changed.includes('entities'));
  assert.equal(appeared.payload.snapshot.entities[0].name, 'zombie');
  assert.equal(appeared.payload.snapshot.entities[0].distance, 4);
  server.child.stdin.write('entity-move\n');
  const approached = await worker.wait(snapshotWhere((snapshot) => snapshot.entities.some((entity) => entity.id === 100 && entity.position.x === 11)));
  assert.equal(approached.payload.snapshot.entities[0].distance, 2);
  server.child.stdin.write('entity-remove\n');
  const removed = await worker.wait(snapshotWhere((snapshot) => snapshot.revision > approached.payload.snapshot.revision && snapshot.entities.length === 0));
  assert.ok(removed.payload.changed.includes('entities'));

  server.child.stdin.write('inventory\n');
  const stocked = await worker.wait(snapshotWhere((snapshot) => snapshot.inventory.items.some((item) => item.slot === 36 && item.name === 'stone' && item.count === 4)));
  assert.ok(stocked.payload.changed.includes('inventory'));
  assert.equal(stocked.payload.snapshot.inventory.empty_slots, 35);
  server.child.stdin.write('inventory-clear\n');
  const cleared = await worker.wait(snapshotWhere((snapshot) => snapshot.revision > stocked.payload.snapshot.revision && snapshot.inventory.items.length === 0));
  assert.equal(cleared.payload.snapshot.inventory.empty_slots, 36);
  server.child.stdin.write('block\n');
  const changedBlock = await worker.wait(snapshotWhere((snapshot) => snapshot.blocks.some((block) => block.name === 'gold_block')));
  assert.ok(changedBlock.payload.changed.includes('blocks'));
  assert.deepEqual(changedBlock.payload.snapshot.blocks.find((block) => block.name === 'gold_block')?.position, { x: 10, y: 64, z: 8 });
  request(worker.child, 'observe', 'full-observe');
  const observed = await worker.wait(isResponse('full-observe'));
  assert.ok(observed.ok);
  if (observed.ok) {
    assert.ok(validateSnapshot(observed.result));
    assert.equal(observed.result.health, 12);
    assert.equal(observed.result.revision, changedBlock.payload.snapshot.revision);
  }

  await new Promise((resolve) => setTimeout(resolve, 500));
  const quietCount = worker.frames.filter(isEvent('snapshot')).length;
  await new Promise((resolve) => setTimeout(resolve, 600));
  assert.equal(worker.frames.filter(isEvent('snapshot')).length, quietCount);
  server.child.stdin.write('chat\n');
  await worker.wait((value): value is Event => isEvent('chat')(value) && value.sequence > changedBlock.sequence);
  await new Promise((resolve) => setTimeout(resolve, 300));
  assert.equal(worker.frames.filter(isEvent('snapshot')).length, quietCount);

  const valid = changedBlock.payload.snapshot;
  for (const invalid of [
    { ...valid, snapshot_version: 0 },
    { ...valid, raw_bot: {} },
    { ...valid, position: { x: 'invalid', y: 64, z: 8 } },
    { ...valid, entities: Array.from({ length: 33 }, () => appeared.payload.snapshot.entities[0]) }
  ]) {
    assert.equal(validateFrame({ ...changedBlock, payload: { ...changedBlock.payload, snapshot: invalid } }), false);
  }
  assert.equal(validateFrame({ ...changedBlock, payload: { snapshot: valid, changed: ['captured_at'] } }), false);

  server.child.stdin.write('entity-spawn\ninventory\n');
  const beforeDeath = await worker.wait(snapshotWhere((snapshot) => snapshot.revision > valid.revision && snapshot.entities.length > 0 && snapshot.inventory.items.length > 0));
  server.child.stdin.write('death\n');
  const dead = await worker.wait(snapshotWhere((snapshot) => snapshot.connection.state === 'dead'));
  assert.ok(dead.payload.snapshot.revision > beforeDeath.payload.snapshot.revision);
  for (const field of ['position', 'velocity', 'health', 'hunger'] as const) assert.equal(dead.payload.snapshot[field], null);
  assert.deepEqual(dead.payload.snapshot.entities, []);
  assert.deepEqual(dead.payload.snapshot.inventory.items, []);
  assert.deepEqual(dead.payload.snapshot.blocks, []);
  server.child.stdin.write('respawn\n');
  const respawned = await worker.wait(snapshotWhere((snapshot) => snapshot.revision > dead.payload.snapshot.revision && snapshot.connection.state === 'online' && snapshot.health === 20));
  assert.deepEqual(respawned.payload.snapshot.position, { x: 8, y: 64, z: 8 });
  assert.deepEqual(respawned.payload.snapshot.entities, []);
  assert.deepEqual(respawned.payload.snapshot.inventory.items, []);
  assert.equal(respawned.payload.snapshot.blocks.some((block) => block.name === 'gold_block'), false);
  const closed = once(worker.child, 'exit');
  server.child.stdin.write('delayed-kick\n');
  const kicked = await worker.wait(isEvent('kicked'));
  const disconnected = await worker.wait(snapshotWhere((snapshot) => snapshot.connection.state === 'disconnected'));
  assert.ok(disconnected.sequence > kicked.sequence);
  assert.equal(disconnected.payload.snapshot.connection.authenticated, false);
  assert.equal(disconnected.payload.snapshot.position, null);
  assert.deepEqual(disconnected.payload.snapshot.entities, []);
  assert.deepEqual(disconnected.payload.snapshot.inventory.items, []);
  assert.deepEqual(disconnected.payload.snapshot.blocks, []);
  await closed;
  const ended = await worker.wait(isEvent('disconnected'));
  assert.ok(ended.timestamp - kicked.timestamp >= 500);
  assert.ok(disconnected.sequence < ended.sequence);
  assert.ok(worker.frames.filter(snapshotWhere(() => true)).filter((event) => event.sequence > kicked.sequence)
    .every((event) => event.payload.snapshot.connection.state === 'disconnected' && event.payload.snapshot.position === null));
  const events = worker.frames.filter((value): value is Event => validateFrame(value) && (value as Frame).kind === 'event');
  assert.deepEqual(events.map((event) => event.sequence), events.map((_, index) => index + 1));
  const snapshots = worker.frames.filter(snapshotWhere(() => true));
  assert.deepEqual(snapshots.map((event) => event.payload.snapshot.revision), snapshots.map((_, index) => index + 1));
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  assert.equal(worker.stderr, '');
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  await serverClosed;
});

for (const version of ['1.21.1', '26.3']) test(`受限行动${version}：默认门禁、动作锁、取消和本地危险抢占`, async (context) => {
  const server = launch('../scripts/test-server.js', undefined, { MAICRAFT_TEST_VERSION: version });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  const gated = launch('../index.js', config(listening.port, version));
  context.after(() => { gated.child.kill(); });
  await gated.wait(isEvent('spawn'));
  request(gated.child, 'navigate', 'gated', { target: { x: 9, y: 64, z: 8 } });
  const rejected = await gated.wait(isResponse('gated'));
  assert.equal(rejected.ok, false);
  if (!rejected.ok) assert.equal(rejected.error.code, 'capability_unavailable');
  const gatedClosed = once(gated.child, 'exit');
  request(gated.child, 'shutdown', 'gated-stop');
  await gatedClosed;
  const worker = launch('../index.js', config(listening.port, version, {
    actions_enabled: true,
    reactive: { enabled: true, sample_ms: 50, hostile_distance: 6, low_health: 8, low_hunger: 6, action_ms: 100, cooldown_ms: 200 }
  }));
  context.after(() => { worker.child.kill(); });
  const ready = await worker.wait(isEvent('ready'));
  assert.equal(ready.event, 'ready');
  if (ready.event === 'ready') assert.ok(ready.payload.capabilities.includes('navigate'));
  await worker.wait(snapshotWhere((snapshot) => snapshot.connection.state === 'online' && snapshot.position !== null));
  request(worker.child, 'inventory_action', 'select', { operation: 'select', slot: 2 });
  assert.ok((await worker.wait(isResponse('select'))).ok);
  server.child.stdin.write('inventory\n');
  await worker.wait(snapshotWhere((snapshot) => snapshot.inventory.items.some((item) => item.name === 'stone')));
  request(worker.child, 'inventory_action', 'select-stone', { operation: 'select', slot: 0 });
  assert.ok((await worker.wait(isResponse('select-stone'))).ok);
  request(worker.child, 'place', 'cancel-place', { position: { x: 10, y: 64, z: 8 }, item: 'stone' }, { cancellation_id: 'placement' });
  await worker.wait((value): value is Event => isEvent('task_progress')(value) && value.event === 'task_progress' && value.payload.task?.request_id === 'cancel-place');
  request(worker.child, 'cancel', 'cancel-placement', { cancellation_id: 'placement' });
  const cancelledPlacement = await worker.wait(isResponse('cancel-place'));
  assert.equal(cancelledPlacement.ok, false);
  if (!cancelledPlacement.ok) assert.equal(cancelledPlacement.error.code, 'cancelled');
  await new Promise((resolve) => setTimeout(resolve, 300));
  assert.equal(server.frames.filter(isServerEvent('block_place')).length, 0);
  request(worker.child, 'navigate', 'too-far', { target: { x: 500, y: 64, z: 8 }, max_distance: 32 });
  const far = await worker.wait(isResponse('too-far'));
  assert.equal(far.ok, false);
  if (!far.ok) assert.equal(far.error.code, 'distance_limit');
  request(worker.child, 'navigate', 'cancel-move', { target: { x: 14, y: 64, z: 8 }, range: 0 }, { cancellation_id: 'movement' });
  await worker.wait((value): value is Event => isEvent('task_progress')(value) && value.event === 'task_progress' && value.payload.task?.request_id === 'cancel-move');
  request(worker.child, 'navigate', 'busy', { target: { x: 12, y: 64, z: 8 } });
  const busy = await worker.wait(isResponse('busy'));
  assert.equal(busy.ok, false);
  if (!busy.ok) assert.equal(busy.error.code, 'action_busy');
  request(worker.child, 'cancel', 'cancel-movement', { cancellation_id: 'movement' });
  const cancelled = await worker.wait(isResponse('cancel-move'));
  assert.equal(cancelled.ok, false);
  if (!cancelled.ok) assert.equal(cancelled.error.code, 'cancelled');
  request(worker.child, 'navigate', 'unsafe-move', { target: { x: 14, y: 64, z: 8 }, range: 0 });
  await worker.wait((value): value is Event => isEvent('task_progress')(value) && value.event === 'task_progress' && value.payload.task?.request_id === 'unsafe-move');
  server.child.stdin.write('entity-spawn\n');
  const danger = await worker.wait((value): value is Extract<Event, { event: 'danger' }> => isEvent('danger')(value) && value.event === 'danger' && value.payload.danger?.reason === 'hostile');
  assert.equal(danger.payload.interrupted_request_id, 'unsafe-move');
  const interrupted = await worker.wait(isResponse('unsafe-move'));
  assert.equal(interrupted.ok, false);
  if (!interrupted.ok) assert.equal(interrupted.error.code, 'safety_interrupted');
  request(worker.child, 'inventory_action', 'unsafe-select', { operation: 'select', slot: 1 });
  const unsafe = await worker.wait(isResponse('unsafe-select'));
  assert.equal(unsafe.ok, false);
  if (!unsafe.ok) assert.equal(unsafe.error.code, 'safety_interrupted');
  await new Promise((resolve) => setTimeout(resolve, 400));
  assert.equal(worker.frames.filter((value) => isEvent('danger')(value) && value.event === 'danger' && value.payload.danger?.reason === 'hostile').length, 1, JSON.stringify(worker.frames.filter(isEvent('danger'))));
  server.child.stdin.write('entity-remove\n');
  await worker.wait((value): value is Event => isEvent('danger')(value) && value.event === 'danger' && value.payload.danger === null);
  request(worker.child, 'inventory_action', 'safe-select', { operation: 'select', slot: 1 });
  assert.ok((await worker.wait(isResponse('safe-select'))).ok);
  request(worker.child, 'inventory_action', 'food-select', { operation: 'select', slot: 0 });
  assert.ok((await worker.wait(isResponse('food-select'))).ok);
  server.child.stdin.write('hungry-food\n');
  const hunger = await worker.wait((value): value is Extract<Event, { event: 'danger' }> => isEvent('danger')(value) && value.event === 'danger' && value.payload.danger?.reason === 'low_hunger');
  assert.equal(hunger.payload.action, 'eat');
  await server.wait(isServerEvent('eat_started'));
  await server.wait(isServerEvent('eat_completed'));
  await worker.wait(snapshotWhere((snapshot) => snapshot.captured_at > hunger.timestamp && snapshot.hunger === 20 && snapshot.danger === null));
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  const closed = once(worker.child, 'exit');
  request(worker.child, 'shutdown', 'stop-actions');
  assert.equal((await closed)[0], 0);
  assert.equal(worker.stderr, '');
});

for (const denied of [false, true]) test(`真实HTTP CONNECT代理：${denied ? '拒绝不直连' : '隧道转发'}`, async (context) => {
  const server = launch('../scripts/test-server.js');
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  const proxy = createProxy();
  const sockets = new Set<Duplex>();
  const targets: string[] = [];
  proxy.on('connect', (incoming, socket, head) => {
    targets.push(incoming.url!);
    sockets.add(socket);
    socket.on('error', () => { socket.destroy(); });
    socket.on('close', () => { sockets.delete(socket); });
    if (denied) {
      socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');
      return;
    }
    const upstream = connect(listening.port, '127.0.0.1', () => {
      socket.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (head.length) upstream.write(head);
      upstream.pipe(socket);
      socket.pipe(upstream);
    });
    sockets.add(upstream);
    upstream.on('error', () => { socket.destroy(); });
    upstream.on('close', () => { sockets.delete(upstream); socket.destroy(); });
    socket.on('close', () => { upstream.destroy(); });
  });
  proxy.listen(0, '127.0.0.1');
  await once(proxy, 'listening');
  context.after(async () => {
    for (const socket of sockets) socket.destroy();
    await new Promise<void>((resolve) => { proxy.close(() => resolve()); });
  });
  const address = proxy.address();
  assert.ok(address && typeof address !== 'string');
  const worker = launch('../index.js', config(listening.port, '1.21.1', { proxy_url: `http://127.0.0.1:${address.port}` }));
  context.after(() => { worker.child.kill(); });
  if (denied) {
    const error = await worker.wait(isEvent('error'));
    assert.equal(error.event, 'error');
    if (error.event === 'error') assert.equal(error.payload.retryable, false);
    assert.equal(worker.frames.some(isEvent('spawn')), false);
    server.child.stdin.write('status\n');
    const status = await server.wait(isServerEvent('status'));
    assert.equal(status.joins, 0);
    assert.equal(status.clients, 0);
  }
  if (!denied) {
    await worker.wait(isEvent('spawn'));
    request(worker.child, 'health', 'proxy-health');
    const health = await worker.wait(isResponse('proxy-health'));
    assert.ok(health.ok);
    if (health.ok) assert.equal(health.result.connected, true);
    const closed = once(worker.child, 'exit');
    request(worker.child, 'shutdown', 'proxy-stop');
    await worker.wait(isResponse('proxy-stop'));
    await closed;
  }
  assert.deepEqual(targets, [`127.0.0.1:${listening.port}`]);
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  await serverClosed;
});

test('系统提示单次登录：spawn不提前上线、忽略玩家提示、成功后放行且密码脱敏', async (context) => {
  const password = 'test-only-success-password';
  const server = launch('../scripts/test-server.js', undefined, { MAICRAFT_TEST_PASSWORD: password });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  const worker = launch('../index.js', config(listening.port, '1.21.1', {
    login_password_env: 'MAICRAFT_TEST_LOGIN_PASSWORD', login_timeout_ms: 10000
  }), { MAICRAFT_TEST_LOGIN_PASSWORD: password });
  context.after(() => { worker.child.kill(); });
  await worker.wait(isEvent('spawn'));
  request(worker.child, 'health', 'before-auth');
  const before = await worker.wait(isResponse('before-auth'));
  assert.ok(before.ok);
  if (before.ok) {
    assert.equal(before.result.connected, false);
    assert.equal(before.result.authenticated, false);
  }
  assert.equal(worker.frames.some(isEvent('chat')), false);
  request(worker.child, 'chat_action', 'unauthenticated-chat', { text: '不得在认证前发送' });
  assert.equal((await worker.wait(isResponse('unauthenticated-chat'))).ok, false);
  server.child.stdin.write('player-login-prompt\n');
  await new Promise((resolve) => setTimeout(resolve, 100));
  server.child.stdin.write('status\n');
  assert.equal((await server.wait(isServerEvent('status'))).login_attempts, 0);
  server.child.stdin.write('login-prompt\nlogin-prompt\n');
  const submitted = await server.wait(isServerEvent('login'));
  assert.equal(submitted.attempts, 1);
  assert.equal(submitted.password_matches, true);
  await new Promise((resolve) => setTimeout(resolve, 100));
  assert.equal(server.frames.filter(isServerEvent('login')).length, 1);
  server.child.stdin.write('login-success-native\n');
  await worker.wait((value): value is Event => isEvent('authentication')(value) && value.event === 'authentication' && value.payload.state === 'authenticated');
  request(worker.child, 'health', 'after-auth');
  const after = await worker.wait(isResponse('after-auth'));
  assert.ok(after.ok);
  if (after.ok) {
    assert.equal(after.result.connected, true);
    assert.equal(after.result.authenticated, true);
  }
  server.child.stdin.write('chat\n');
  await worker.wait(isEvent('chat'));
  const closed = once(worker.child, 'exit');
  server.child.stdin.write('secret-kick\n');
  await worker.wait(isEvent('kicked'));
  await closed;
  assert.equal(JSON.stringify(worker.frames).includes(password), false);
  assert.equal(worker.stderr.includes(password), false);
});

for (const failure of ['timeout', 'wrong-password']) test(`服务器登录${failure}不重试、不上线`, async (context) => {
  const password = 'test-only-failing-password';
  const server = launch('../scripts/test-server.js', undefined, { MAICRAFT_TEST_PASSWORD: password });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  const worker = launch('../index.js', config(listening.port, '1.21.1', {
    login_password_env: 'MAICRAFT_TEST_LOGIN_PASSWORD', login_timeout_ms: failure === 'timeout' ? 2000 : 10000
  }), { MAICRAFT_TEST_LOGIN_PASSWORD: password });
  context.after(() => { worker.child.kill(); });
  await worker.wait(isEvent('spawn'));
  server.child.stdin.write('login-prompt\nlogin-prompt\n');
  const submitted = await server.wait(isServerEvent('login'));
  assert.equal(submitted.attempts, 1);
  if (failure === 'wrong-password') server.child.stdin.write('login-failure\n');
  const error = await worker.wait(isEvent('error'));
  assert.equal(error.event, 'error');
  if (error.event === 'error') assert.equal(error.payload.retryable, false);
  assert.equal(worker.frames.some((value) => isEvent('state_changed')(value) && value.event === 'state_changed' && value.payload.state === 'online'), false);
  assert.equal(server.frames.filter(isServerEvent('login')).length, 1);
  assert.equal(JSON.stringify(worker.frames).includes(password), false);
  assert.equal(worker.stderr.includes(password), false);
});

test('IPC版本、畸形JSON、超大帧触发error并退出', async (context) => {
  const server = launch('../scripts/test-server.js');
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((value): value is { port: number } => typeof value === 'object' && value !== null && 'port' in value);
  for (const line of ['{"version":2,"kind":"request"}', '{', 'x'.repeat(65537)]) {
    const worker = launch('../index.js', config(listening.port));
    context.after(() => { worker.child.kill(); });
    await worker.wait(isEvent('ready'));
    const closed = once(worker.child, 'exit');
    worker.child.stdin.write(`${line}\n`);
    await worker.wait(isEvent('error'));
    assert.equal((await closed)[0], 1);
    assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  }
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  assert.equal((await serverClosed)[0], 0);
});
