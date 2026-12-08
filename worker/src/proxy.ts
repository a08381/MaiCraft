import { request } from 'node:http';
import type { Socket } from 'node:net';
import type { Client } from 'minecraft-protocol';

export function createProxyConnection(proxyUrl: string, host: string, port: number, timeoutMs: number) {
  const proxy = new URL(proxyUrl);
  const destination = `${host.includes(':') ? `[${host}]` : host}:${port}`;
  let tunnel: Socket | undefined;
  let pending: ReturnType<typeof request> | undefined;
  let stopped = false;
  return {
    connect(client: Client): void {
      pending = request({
        hostname: proxy.hostname,
        port: proxy.port || 80,
        method: 'CONNECT',
        path: destination,
        headers: { Host: destination }
      });
      const fail = (message: string): void => {
        if (stopped) return;
        stopped = true;
        pending?.destroy();
        tunnel?.destroy();
        client.emit('error', new Error(message));
        client.emit('end', 'proxy_connection_failed');
      };
      const timer = setTimeout(() => fail('HTTP CONNECT 超时'), timeoutMs);
      pending.once('error', () => {
        clearTimeout(timer);
        fail('HTTP CONNECT 连接失败');
      });
      pending.once('connect', (response, socket, head) => {
        clearTimeout(timer);
        if (stopped) {
          socket.destroy();
          return;
        }
        if (response.statusCode !== 200) {
          socket.destroy();
          fail(`HTTP CONNECT 被拒绝: ${response.statusCode}`);
          return;
        }
        tunnel = socket;
        socket.setTimeout(0);
        if (head.length) socket.unshift(head);
        client.setSocket(socket);
        client.emit('connect');
      });
      pending.once('close', () => clearTimeout(timer));
      pending.end();
    },
    stop(): void {
      stopped = true;
      pending?.destroy();
      tunnel?.destroy();
    }
  };
}
