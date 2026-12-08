import { createInterface } from 'node:readline';
import { createRequire } from 'node:module';
import type { AddressInfo, Server as NetServer } from 'node:net';
import { createServer, type ServerClient } from 'minecraft-protocol';
import { Vec3 } from 'vec3';
import type { Block } from 'prismarine-block';

const require = createRequire(import.meta.url);
const loadData = require('minecraft-data') as (version: string) => {
  loginPacket: Record<string, unknown> & { worldState: Record<string, unknown> };
  blocksByName: Record<string, { defaultState: number }>;
  itemsByName: Record<string, { id: number }>;
  entitiesByName: Record<string, { id: number }>;
};
const loadChunk = require('prismarine-chunk') as (version: string) => new (options: { minY: number; worldHeight: number }) => {
  setBlockStateId(position: Vec3, stateId: number): void;
  dump(): Buffer;
};
const version = process.env.MAICRAFT_TEST_VERSION ?? '1.21.1';
const loginPassword = process.env.MAICRAFT_TEST_PASSWORD ?? '';
const data = loadData(version);
const Blocks = (require('prismarine-block') as (version: string) => typeof Block)(version);
const Chunk = loadChunk(version);
const column = new Chunk({ minY: -64, worldHeight: 384 });
for (let x = 0; x < 16; x += 1) {
  for (let z = 0; z < 16; z += 1) column.setBlockStateId(new Vec3(x, 63, z), data.blocksByName.stone.defaultState);
}
const server = createServer({
  host: '127.0.0.1', port: 0, version, 'online-mode': false, enforceSecureProfile: false, hideErrors: true,
  // 上游默认将 Error 当作踢出文本序列化；强杀测试客户端时直接关闭已失败的传输。
  errorHandler: (client) => { client.socket.destroy(); }
});
const clients = new Set<ServerClient>();
const writeOutput = (value: object): void => { process.stdout.write(`${JSON.stringify(value)}\n`); };
const systemChat = (client: ServerClient, text: string): void => {
  client.write('system_chat', {
    content: { type: 'compound', value: { text: { type: 'string', value: text } } },
    isActionBar: false
  });
};
const sendPosition = (client: ServerClient, teleportId: number, x = 8): void => {
  client.write('position', { x, y: 64, z: 8, dx: 0, dy: 0, dz: 0, yaw: 0, pitch: 0, flags: version === '26.3' ? {} : 0, teleportId });
};
const sendChunk = (client: ServerClient): void => {
  client.write('map_chunk', {
    x: 0, z: 0, heightmaps: version === '26.3' ? [] : { type: 'compound', value: {} },
    chunkData: column.dump(), blockEntities: [],
    skyLightMask: version === '26.3' ? Buffer.alloc(0) : [],
    blockLightMask: version === '26.3' ? Buffer.alloc(0) : [],
    emptySkyLightMask: version === '26.3' ? Buffer.alloc(0) : [],
    emptyBlockLightMask: version === '26.3' ? Buffer.alloc(0) : [],
    skyLight: [], blockLight: []
  });
};
let loginAttempts = 0;
let joinCount = 0;
let automationScenario = false;
let leverPowered = false;
let containerFull = false;
let containerDelayMs = 0;
const updateBlock = (position: Vec3, name: string, properties: Record<string, string | number> = {}): void => {
  const block = Object.keys(properties).length > 0 ? Blocks.fromProperties(name, properties, 0) : Blocks.fromStateId(data.blocksByName[name].defaultState, 0);
  column.setBlockStateId(position, block.stateId);
  for (const client of clients) client.write('block_change', { location: position, type: block.stateId });
};

server.once('listening', () => {
  const socket = (server as typeof server & { socketServer: NetServer }).socketServer;
  writeOutput({ port: (socket.address() as AddressInfo).port, version });
});
server.on('error', (error) => {
  process.stderr.write(`${error.message}\n`);
  process.exitCode = 1;
});
server.on('playerJoin', (client) => {
  joinCount += 1;
  clients.add(client);
  client.on('end', () => { clients.delete(client); });
  if (process.env.MAICRAFT_TEST_AUTOMATION === '1') {
    client.on('teleport_confirm', () => writeOutput({ event: 'teleport_confirm' }));
    client.once('position_look', () => writeOutput({ event: 'movement_ready' }));
  }
  client.write('login', { ...data.loginPacket, entityId: client.id, viewDistance: 2, simulationDistance: 2 });
  sendChunk(client);
  sendPosition(client, 1);
  client.write('update_health', { health: 20, food: 20, foodSaturation: 5 });
  systemChat(client, '<Tester> 你好，MaiCraft');
  let consumeTimer: NodeJS.Timeout | undefined;
  let foodScenario = false;
  client.on('use_item', () => {
    if (!foodScenario) return;
    writeOutput({ event: 'eat_started' });
    consumeTimer = setTimeout(() => {
      client.write('entity_status', { entityId: client.id, entityStatus: 9 });
      client.write('update_health', { health: 20, food: 20, foodSaturation: 5 });
      foodScenario = false;
      writeOutput({ event: 'eat_completed' });
    }, 1650);
  });
  client.on('block_dig', () => { clearTimeout(consumeTimer); });
  client.on('end', () => { clearTimeout(consumeTimer); });
  client.on('maicraft-food-scenario', () => { foodScenario = true; });
  client.on('chat_message', (packet: { message: string }) => writeOutput({ event: 'chat', message: packet.message }));
  client.on('block_place', (packet: { location: { x: number; y: number; z: number } }) => {
    writeOutput({ event: 'block_place' });
    if (!automationScenario) return;
    if (packet.location.x === 10 && packet.location.y === 64 && packet.location.z === 8) {
      leverPowered = !leverPowered;
      updateBlock(new Vec3(10, 64, 8), 'lever', { face: 'floor', facing: 'north', powered: String(leverPowered) });
      if (leverPowered) updateBlock(new Vec3(11, 64, 8), 'redstone_lamp', { lit: 'true' });
      if (!leverPowered) setTimeout(() => updateBlock(new Vec3(11, 64, 8), 'redstone_lamp', { lit: 'false' }), 200);
      writeOutput({ event: 'lever', powered: leverPowered });
    }
    if (packet.location.x === 9 && packet.location.y === 64 && packet.location.z === 7) {
      writeOutput({ event: 'container_open_requested' });
      const open = (): void => {
        client.write('open_window', { windowId: 1, inventoryType: 2, windowTitle: { type: 'compound', value: { text: { type: 'string', value: 'Automation chest' } } } });
        client.write('window_items', { windowId: 1, stateId: 1, items: Array.from({ length: 63 }, (_, slot) => slot < 27 && (slot === 0 || containerFull)
          ? { itemCount: containerFull ? 64 : 4, itemId: data.itemsByName.stone.id, addedComponentCount: 0, removedComponentCount: 0, components: [], removeComponents: [] }
          : { itemCount: 0 }), carriedItem: { itemCount: 0 } });
      };
      if (containerDelayMs === 0) open();
      if (containerDelayMs > 0) setTimeout(open, containerDelayMs);
    }
    if (packet.location.x === 7 && packet.location.y === 63 && packet.location.z === 9) {
      updateBlock(new Vec3(7, 63, 9), 'farmland');
      updateBlock(new Vec3(7, 64, 9), 'wheat', { age: 0 });
      writeOutput({ event: 'replant' });
    }
  });
  client.on('close_window', () => { if (automationScenario) writeOutput({ event: 'container_closed' }); });
  client.on('window_click', () => { if (automationScenario) writeOutput({ event: 'container_transfer' }); });
  client.on('block_dig', (packet: { status: number; location: { x: number; y: number; z: number } }) => {
    if (automationScenario && packet.status === (version === '26.3' ? 3 : 2) && packet.location.x === 7 && packet.location.y === 64 && packet.location.z === 9) {
      updateBlock(new Vec3(7, 64, 9), 'air');
      writeOutput({ event: 'harvest' });
    }
  });
  client.on('chat_command', (packet: { command: string }) => {
    if (!packet.command.startsWith('login ')) return;
    loginAttempts += 1;
    writeOutput({ event: 'login', attempts: loginAttempts, password_matches: packet.command === `login ${loginPassword}` });
  });
});

const input = createInterface({ input: process.stdin });
let closing = false;
const quit = (): void => {
  if (closing) return;
  closing = true;
  server.close();
  input.close();
  process.stdin.destroy();
};
input.on('line', (command) => {
  if (command === 'automation-fixture') {
    automationScenario = true;
    leverPowered = false;
    updateBlock(new Vec3(10, 64, 8), 'lever', { face: 'floor', facing: 'north', powered: 'false' });
    updateBlock(new Vec3(11, 64, 8), 'redstone_lamp', { lit: 'false' });
    updateBlock(new Vec3(9, 64, 7), 'chest');
    updateBlock(new Vec3(7, 63, 9), 'farmland');
    updateBlock(new Vec3(7, 64, 9), 'wheat', { age: 7 });
    writeOutput({ event: 'automation_fixture' });
    return;
  }
  if (command === 'container-full') {
    containerFull = true;
    writeOutput({ event: 'container_full' });
    return;
  }
  if (command === 'container-delay') {
    containerDelayMs = 500;
    writeOutput({ event: 'container_delay' });
    return;
  }
  if (command === 'seeds') {
    const item = { itemCount: 4, itemId: data.itemsByName.wheat_seeds.id, addedComponentCount: 0, removedComponentCount: 0, components: [], removeComponents: [] };
    for (const client of clients) {
      if (version === '26.3') client.write('set_player_inventory', { slotId: 0, contents: item });
      if (version !== '26.3') client.write('set_slot', { windowId: 0, stateId: 4, slot: 36, item });
    }
    return;
  }
  if (command === 'status') {
    writeOutput({ event: 'status', joins: joinCount, clients: clients.size, login_attempts: loginAttempts });
    return;
  }
  if (command === 'chat') {
    for (const client of clients) systemChat(client, '<Tester> 你好，MaiCraft');
    return;
  }
  if (command === 'move') {
    for (const client of clients) sendPosition(client, 3, 9);
    return;
  }
  if (command === 'hurt') {
    for (const client of clients) client.write('update_health', { health: 12, food: 15, foodSaturation: 2 });
    return;
  }
  if (command === 'entity-spawn') {
    for (const client of clients) client.write('spawn_entity', {
      entityId: 100, objectUUID: '00000000-0000-4000-8000-000000000100',
      type: data.entitiesByName.zombie.id, x: 13, y: 64, z: 8,
      velocity: { x: 0, y: 0, z: 0 }, pitch: 0, yaw: 0, headPitch: 0, objectData: 0
    });
    return;
  }
  if (command === 'entity-move') {
    for (const client of clients) client.write('rel_entity_move', {
      entityId: 100,
      ...(version === '26.3'
        ? { move: { onGround: true, steps: [{ dX: -8192, dY: 0, dZ: 0, ticks: 0 }] } }
        : { dX: -8192, dY: 0, dZ: 0, onGround: true })
    });
    return;
  }
  if (command === 'entity-remove') {
    for (const client of clients) client.write('entity_destroy', { entityIds: [100] });
    return;
  }
  if (command === 'inventory' || command === 'inventory-clear' || command === 'hungry-food') {
    const item = command === 'inventory-clear' ? { itemCount: 0 } : {
      itemCount: 4, itemId: data.itemsByName[command === 'hungry-food' ? 'apple' : 'stone'].id,
      addedComponentCount: 0, removedComponentCount: 0, components: [], removeComponents: []
    };
    for (const client of clients) {
      if (version === '26.3') client.write('set_player_inventory', { slotId: 0, contents: item });
      if (version !== '26.3') client.write('set_slot', { windowId: 0, stateId: 1, slot: 36, item });
      if (command === 'hungry-food') {
        client.emit('maicraft-food-scenario');
        client.write('update_health', { health: 20, food: 4, foodSaturation: 0 });
      }
    }
    return;
  }
  if (command === 'block') {
    for (const client of clients) client.write('block_change', {
      location: { x: 10, y: 64, z: 8 }, type: data.blocksByName.gold_block.defaultState
    });
    return;
  }
  if (command === 'login-prompt') {
    for (const client of clients) systemChat(client, 'Your account already exists! Use /login <password>');
    return;
  }
  if (command === 'player-login-prompt') {
    for (const client of clients) systemChat(client, '<Tester> Your account already exists! Use /login <password>');
    return;
  }
  if (command === 'login-success' || command === 'login-success-native') {
    for (const client of clients) systemChat(client, command === 'login-success-native' ? 'Logged in successfully!' : 'Connecting to game server...');
    return;
  }
  if (command === 'login-failure') {
    for (const client of clients) systemChat(client, 'Wrong password!');
    return;
  }
  if (command === 'secret-kick') {
    for (const client of clients) client.end(`Test echoed ${loginPassword}`);
    return;
  }
  if (command === 'disconnect') {
    for (const client of clients) client.end('测试服主动断开');
    return;
  }
  if (command === 'delayed-kick') {
    for (const client of clients) {
      client.write('kick_disconnect', { reason: { type: 'compound', value: { text: { type: 'string', value: '测试服延迟断开' } } } });
      setTimeout(() => { client.socket.end(); }, 600);
    }
    return;
  }
  if (command === 'death') {
    for (const client of clients) client.write('update_health', { health: 0, food: 20, foodSaturation: 5 });
    return;
  }
  if (command === 'respawn') {
    for (const client of clients) {
      client.write('respawn', { worldState: data.loginPacket.worldState, copyMetadata: 0 });
      client.write('entity_destroy', { entityIds: [100] });
      if (version === '26.3') client.write('set_player_inventory', { slotId: 0, contents: { itemCount: 0 } });
      if (version !== '26.3') client.write('set_slot', { windowId: 0, stateId: 2, slot: 36, item: { itemCount: 0 } });
      sendChunk(client);
      sendPosition(client, 2);
      client.write('update_health', { health: 20, food: 20, foodSaturation: 5 });
    }
    return;
  }
  if (command === 'quit') quit();
});
input.on('close', quit);
process.once('SIGTERM', quit);
process.once('SIGINT', quit);
