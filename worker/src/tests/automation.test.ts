import assert from 'node:assert/strict';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { test } from 'node:test';
import { Ajv } from 'ajv';
import type { Frame, Request, Response } from '../generated/protocol.js';

const schema = JSON.parse(readFileSync(new URL('../../../protocol/bridge.schema.json', import.meta.url), 'utf8')) as { $id: string };
const validator = new Ajv({ strict: false });
validator.addSchema(schema);
const validateFrame = validator.getSchema<Frame>(`${schema.$id}#/$defs/frame`)!;
const validateRequest = validator.getSchema<Request>(`${schema.$id}#/$defs/request`)!;

function launch<T>(file: string, environment: NodeJS.ProcessEnv) {
  const child = spawn(process.execPath, [new URL(file, import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')], { stdio: 'pipe', env: { ...process.env, ...environment } });
  const frames: T[] = [];
  const notifications = new Set<() => void>();
  let stderr = '';
  child.stderr.setEncoding('utf8').on('data', (value: string) => { stderr += value; });
  createInterface({ input: child.stdout }).on('line', (line) => {
    frames.push(JSON.parse(line) as T);
    for (const notify of notifications) notify();
  });
  return {
    child, frames,
    get stderr() { return stderr; },
    async wait(predicate: (frame: T) => boolean): Promise<T> {
      const found = frames.find(predicate);
      if (found) return found;
      return await new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          notifications.delete(check);
          reject(new Error(`等待协议结果超时: ${stderr}; ${JSON.stringify(frames.slice(-5))}`));
        }, 15000);
        const check = (): void => {
          const result = frames.find(predicate);
          if (!result) return;
          clearTimeout(timer);
          notifications.delete(check);
          resolve(result);
        };
        notifications.add(check);
      });
    }
  };
}

function request(child: ChildProcessWithoutNullStreams, action: Request['action'], id: string, payload: object, extra: object = {}): void {
  child.stdin.write(`${JSON.stringify({ version: 1, kind: 'request', request_id: id, action, payload, deadline_ms: Date.now() + 10000, ...extra })}\n`);
}

const response = (id: string) => (frame: Frame): frame is Response => frame.kind === 'response' && frame.request_id === id;

test('自动化协议拒绝分数方块坐标、重复作物、任意维护选项和缺失容器阈值上下文', () => {
  for (const [action, payload] of [
    ['redstone_inspect', { positions: [{ x: 1.5, y: 64, z: 0 }] }],
    ['farm_maintenance', { positions: [{ x: 0, y: 64, z: 0 }, { x: 0, y: 64, z: 0 }], replant: true }],
    ['farm_maintenance', { positions: [{ x: 0, y: 64, z: 0 }], replant: false }],
    ['automation_monitor', { checks: [{ position: { x: 0, y: 64, z: 0 }, block: 'chest' }], minimum_count: 3 }]
  ]) assert.equal(validateRequest({ version: 1, kind: 'request', request_id: 'invalid', action, payload, deadline_ms: Date.now() }), false);
});

for (const version of ['1.21.1', '26.3']) test(`容器取消真实协议${version}：激活前取消及迟到窗口清理后worker继续服务`, async (context) => {
  const server = launch<Record<string, unknown>>('../scripts/test-server.js', { MAICRAFT_TEST_VERSION: version, MAICRAFT_TEST_AUTOMATION: '1' });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((frame) => typeof frame.port === 'number');
  const worker = launch<Frame>('../index.js', { MAICRAFT_WORKER_CONFIG: JSON.stringify({
    host: '127.0.0.1', port: listening.port, username: 'ContainerTest', auth: 'offline', version,
    edition: 'java', release: 'release', experimental: version === '26.3', profiles_folder: 'test-profiles',
    chat_cooldown_ms: 0, actions_enabled: true,
    reactive: { enabled: false, sample_ms: 100, hostile_distance: 5, low_health: 8, low_hunger: 6, action_ms: 750, cooldown_ms: 2000 }
  }) });
  context.after(() => { worker.child.kill(); });
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'spawn');
  await server.wait((frame) => frame.event === 'movement_ready');
  server.child.stdin.write('automation-fixture\n');
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'snapshot' && frame.payload.snapshot.blocks.some((block) => block.name === 'chest'));
  const container = { x: 9, y: 64, z: 7 };
  request(worker.child, 'interact', 'before-activation', { position: container, operation: 'open' }, { cancellation_id: 'cancel-before' });
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'task_progress' && frame.payload.task?.request_id === 'before-activation');
  request(worker.child, 'cancel', 'cancel-before', { cancellation_id: 'cancel-before' });
  const cancelledBefore = await worker.wait(response('before-activation')) as Response;
  assert.equal(cancelledBefore.ok, false);
  if (!cancelledBefore.ok) assert.equal(cancelledBefore.error.code, 'cancelled');
  await new Promise((resolve) => setTimeout(resolve, 400));
  assert.equal(server.frames.some((frame) => frame.event === 'container_open_requested'), false);
  request(worker.child, 'health', 'survived-before', {});
  assert.ok((await worker.wait(response('survived-before')) as Response).ok);
  request(worker.child, 'inventory_action', 'drained-before', { operation: 'select', slot: 1 });
  const drainedBefore = await worker.wait(response('drained-before')) as Response;
  assert.ok(drainedBefore.ok, JSON.stringify(drainedBefore));
  server.child.stdin.write('container-delay\n');
  await server.wait((frame) => frame.event === 'container_delay');
  request(worker.child, 'automation_monitor', 'after-activation', { checks: [{ position: container, block: 'chest' }], container }, { cancellation_id: 'cancel-after' });
  await server.wait((frame) => frame.event === 'container_open_requested');
  request(worker.child, 'cancel', 'cancel-after', { cancellation_id: 'cancel-after' });
  const cancelledAfter = await worker.wait(response('after-activation')) as Response;
  assert.equal(cancelledAfter.ok, false);
  if (!cancelledAfter.ok) assert.equal(cancelledAfter.error.code, 'cancelled');
  request(worker.child, 'inventory_action', 'pending', { operation: 'select', slot: 1 });
  const pending = await worker.wait(response('pending')) as Response;
  assert.equal(pending.ok, false);
  if (!pending.ok) assert.equal(pending.error.code, 'window_pending');
  await server.wait((frame) => frame.event === 'container_closed');
  request(worker.child, 'inventory_action', 'drained', { operation: 'select', slot: 1 });
  assert.ok((await worker.wait(response('drained')) as Response).ok);
  request(worker.child, 'interact', 'normal-open', { position: container, operation: 'open' });
  const opened = await worker.wait(response('normal-open')) as Response;
  assert.ok(opened.ok, JSON.stringify(opened));
  if (opened.ok) {
    assert.equal(opened.result.window_id, 1);
    assert.deepEqual(opened.result.items, [{ slot: 0, name: 'stone', count: 4 }]);
  }
  request(worker.child, 'interact', 'normal-close', { position: container, operation: 'close' });
  assert.ok((await worker.wait(response('normal-close')) as Response).ok);
  await server.wait(() => server.frames.filter((frame) => frame.event === 'container_closed').length === 2);
  assert.equal(server.frames.filter((frame) => frame.event === 'container_open_requested').length, 2);
  request(worker.child, 'health', 'survived-after', {});
  const survivedAfter = await worker.wait(response('survived-after')) as Response;
  assert.ok(survivedAfter.ok);
  if (survivedAfter.ok) assert.equal(survivedAfter.result.connected, true);
  assert.equal(worker.stderr, '');
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  const closed = once(worker.child, 'exit');
  request(worker.child, 'shutdown', 'stop', {});
  assert.equal((await closed)[0], 0);
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  assert.equal((await serverClosed)[0], 0);
});

for (const version of ['1.21.1', '26.3']) test(`自动化真实协议${version}：信号状态、幂等操作、验证暂停和作物预检补种`, async (context) => {
  const server = launch<Record<string, unknown>>('../scripts/test-server.js', { MAICRAFT_TEST_VERSION: version, MAICRAFT_TEST_AUTOMATION: '1' });
  context.after(() => { server.child.kill(); });
  const listening = await server.wait((frame) => typeof frame.port === 'number');
  const worker = launch<Frame>('../index.js', { MAICRAFT_WORKER_CONFIG: JSON.stringify({
    host: '127.0.0.1', port: listening.port, username: 'AutomationTest', auth: 'offline', version,
    edition: 'java', release: 'release', experimental: version === '26.3', profiles_folder: 'test-profiles',
    chat_cooldown_ms: 0, actions_enabled: true,
    reactive: { enabled: false, sample_ms: 100, hostile_distance: 5, low_health: 8, low_hunger: 6, action_ms: 750, cooldown_ms: 2000 }
  }) });
  context.after(() => { worker.child.kill(); });
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'spawn');
  await server.wait((frame) => frame.event === 'movement_ready');
  server.child.stdin.write('automation-fixture\n');
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'snapshot' && frame.payload.snapshot.blocks.some((block) => block.name === 'wheat'));
  const run = async (action: Request['action'], id: string, payload: object): Promise<Response> => {
    request(worker.child, action, id, payload);
    return await worker.wait(response(id)) as Response;
  };
  const lever = { x: 10, y: 64, z: 8 };
  const lamp = { x: 11, y: 64, z: 8 };
  const crop = { x: 7, y: 64, z: 9 };
  const inspected = await run('redstone_inspect', 'inspect', { positions: [lever, lamp] });
  assert.ok(inspected.ok);
  if (inspected.ok) assert.deepEqual(inspected.result.components, [
    { position: lever, name: 'lever', properties: { face: 'floor', facing: 'north', powered: false } },
    { position: lamp, name: 'redstone_lamp', properties: { lit: false } }
  ]);
  const unsupported = await run('redstone_operate', 'unsupported', { position: { x: 8, y: 63, z: 8 }, powered: true });
  assert.equal(unsupported.ok, false);
  if (!unsupported.ok) assert.equal(unsupported.error.code, 'unsupported_component');
  const outOfReach = await run('redstone_inspect', 'distant', { positions: [{ x: 100, y: 64, z: 8 }] });
  assert.equal(outOfReach.ok, false);
  if (!outOfReach.ok) assert.equal(outOfReach.error.code, 'out_of_reach');
  const operated = await run('redstone_operate', 'on', { position: lever, powered: true });
  assert.ok(operated.ok, JSON.stringify({ operated, server: server.frames, stderr: server.stderr }));
  if (operated.ok) assert.equal(operated.result.activated, true);
  const idempotent = await run('redstone_operate', 'on-again', { position: lever, powered: true });
  assert.ok(idempotent.ok);
  if (idempotent.ok) assert.equal(idempotent.result.activated, false);
  assert.equal(server.frames.filter((frame) => frame.event === 'lever').length, 1);
  const ready = await run('automation_monitor', 'monitor', { checks: [{ position: lamp, block: 'redstone_lamp', properties: { lit: true } }] });
  assert.ok(ready.ok);
  if (ready.ok) assert.equal(ready.result.ready, true);
  const mismatch = await run('automation_monitor', 'mismatch', { checks: [{ position: lamp, block: 'redstone_lamp', properties: { lit: false } }], verify_timeout_ms: 100 });
  assert.ok(mismatch.ok);
  if (mismatch.ok) {
    assert.equal(mismatch.result.ready, false);
    assert.deepEqual(mismatch.result.issues, [{ code: 'component_mismatch', position: lamp, expected: 'redstone_lamp' }]);
  }
  assert.ok((await run('redstone_operate', 'off', { position: lever, powered: false })).ok);
  const settled = await run('automation_monitor', 'settle', { checks: [{ position: lamp, block: 'redstone_lamp', properties: { lit: false } }] });
  assert.ok(settled.ok);
  if (settled.ok) assert.equal(settled.result.ready, true);
  const container = { x: 9, y: 64, z: 7 };
  const checkContainer = { checks: [{ position: container, block: 'chest' }], container, item: 'stone' };
  const stocked = await run('automation_monitor', 'stocked', { ...checkContainer, minimum_count: 4, maximum_count: 4 });
  assert.ok(stocked.ok, JSON.stringify(stocked));
  if (stocked.ok) {
    assert.equal(stocked.result.ready, true);
    assert.deepEqual(stocked.result.container, { position: container, name: 'chest', items: [{ slot: 0, name: 'stone', count: 4 }], count: 4, empty_slots: 26, full: false });
  }
  const underflow = await run('automation_monitor', 'underflow', { ...checkContainer, minimum_count: 5 });
  assert.ok(underflow.ok);
  if (underflow.ok) assert.deepEqual(underflow.result.issues, [{ code: 'container_underflow', position: container, expected: 'chest' }]);
  const overflow = await run('automation_monitor', 'overflow', { ...checkContainer, maximum_count: 3 });
  assert.ok(overflow.ok);
  if (overflow.ok) assert.deepEqual(overflow.result.issues, [{ code: 'container_overflow', position: container, expected: 'chest' }]);
  server.child.stdin.write('container-full\n');
  await server.wait((frame) => frame.event === 'container_full');
  const full = await run('automation_monitor', 'full', checkContainer);
  assert.ok(full.ok);
  if (full.ok) assert.deepEqual(full.result.issues, [{ code: 'container_full', position: container, expected: 'chest' }]);
  assert.equal(server.frames.filter((frame) => frame.event === 'container_closed').length, 4);
  assert.equal(server.frames.some((frame) => frame.event === 'container_transfer'), false);
  const preflight = await run('farm_maintenance', 'preflight', { positions: [crop, lever], replant: true });
  assert.equal(preflight.ok, false);
  if (!preflight.ok) assert.equal(preflight.error.code, 'unsupported_crop');
  const missingSeeds = await run('farm_maintenance', 'missing-seeds', { positions: [crop], replant: true });
  assert.equal(missingSeeds.ok, false);
  if (!missingSeeds.ok) assert.equal(missingSeeds.error.code, 'missing_material');
  assert.equal(server.frames.some((frame) => frame.event === 'harvest'), false);
  server.child.stdin.write('seeds\n');
  await worker.wait((frame) => frame.kind === 'event' && frame.event === 'snapshot' && frame.payload.snapshot.inventory.items.some((item) => item.name === 'wheat_seeds'));
  const maintained = await run('farm_maintenance', 'harvest', { positions: [crop], replant: true });
  assert.ok(maintained.ok, JSON.stringify(maintained));
  if (maintained.ok) assert.deepEqual(maintained.result, { inspected: 1, harvested: 1, replanted: 1, immature: 0 });
  assert.equal(server.frames.filter((frame) => frame.event === 'harvest').length, 1);
  assert.equal(server.frames.filter((frame) => frame.event === 'replant').length, 1);
  const immature = await run('farm_maintenance', 'immature', { positions: [crop], replant: true });
  assert.ok(immature.ok);
  if (immature.ok) assert.deepEqual(immature.result, { inspected: 1, harvested: 0, replanted: 0, immature: 1 });
  assert.ok(worker.frames.every((frame) => validateFrame(frame)));
  const closed = once(worker.child, 'exit');
  await run('shutdown', 'stop', {});
  assert.equal((await closed)[0], 0);
  assert.equal(worker.stderr, '');
  const serverClosed = once(server.child, 'exit');
  server.child.stdin.write('quit\n');
  assert.equal((await serverClosed)[0], 0);
});
