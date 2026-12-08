import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import assert from 'node:assert/strict';

test('强杀客户端后真实协议服仍可重连且quit直接退出', { timeout: 15000 }, async (context) => {
  const server = spawn(process.execPath, [fileURLToPath(new URL('../scripts/test-server.js', import.meta.url))], { stdio: 'pipe' });
  context.after(() => { server.kill(); });
  let stderr = '';
  server.stderr.setEncoding('utf8').on('data', (value: string) => { stderr += value; });
  const serverLines = createInterface({ input: server.stdout });
  const [line] = await once(serverLines, 'line');
  const listening = JSON.parse(line as string) as { port: number };
  for (const signal of ['SIGKILL', 'SIGTERM'] as const) {
    const worker = spawn(process.execPath, [fileURLToPath(new URL('../index.js', import.meta.url))], {
      env: { ...process.env, MAICRAFT_WORKER_CONFIG: JSON.stringify({ host: '127.0.0.1', port: listening.port, username: 'MaiCraftTest', auth: 'offline', version: '1.21.1', edition: 'java', release: 'release', experimental: false, profiles_folder: 'test-profiles', chat_cooldown_ms: 1000 }) },
      stdio: 'pipe'
    });
    context.after(() => { worker.kill(); });
    const workerLines = createInterface({ input: worker.stdout });
    for await (const output of workerLines) {
      const frame = JSON.parse(output) as { event?: string };
      if (frame.event !== 'spawn') continue;
      const closed = once(worker, 'exit');
      worker.kill(signal);
      await closed;
      break;
    }
  }
  const closed = once(server, 'exit');
  server.stdin.write('quit\n');
  assert.equal((await closed)[0], 0);
  assert.equal(stderr, '');
});
