import type { Bot } from 'mineflayer';
import type { BotSnapshot, SnapshotPayload, WorkerConfig } from './generated/protocol.js';

const STATE_EVENTS = ['move', 'forcedMove', 'health', 'entityMoved', 'blockUpdate', 'chunkColumnLoad', 'chunkColumnUnload', 'heldItemChanged'] as const;
const coordinates = (value: { x: number; y: number; z: number }) => ({ x: value.x, y: value.y, z: value.z });

export function createStateObserver(
  bot: Bot,
  config: WorkerConfig,
  connection: () => BotSnapshot['connection'],
  isSpawned: () => boolean,
  emit: (payload: SnapshotPayload) => void,
  control: () => Pick<BotSnapshot, 'task' | 'danger'> = () => ({ task: null, danger: null })
) {
  let snapshot: BotSnapshot | undefined;
  let scheduled = false;
  let stopped = false;
  let inventory: Bot['inventory'] | undefined;
  const visibleEntities = new Set<number>();

  const sample = (): BotSnapshot => {
    const position = isSpawned() ? bot.entity.position : null;
    const blocks: BotSnapshot['blocks'] = [];
    if (position) {
      for (let x = -1; x <= 1; x += 1) {
        for (let y = -1; y <= 1; y += 1) {
          for (let z = -1; z <= 1; z += 1) {
            const block = bot.blockAt(position.floored().offset(x, y, z));
            if (block) blocks.push({ position: coordinates(block.position), name: block.name, state_id: block.stateId });
          }
        }
      }
    }
    const data = {
      connection: connection(),
      server: { host: config.host, port: config.port, version: config.version },
      player: { username: bot.username ?? config.username, uuid: position ? bot.entity.uuid ?? null : null },
      dimension: position ? bot.game.dimension : 'unknown',
      position: position ? coordinates(position) : null,
      velocity: position ? coordinates(bot.entity.velocity) : null,
      health: position ? bot.health ?? null : null,
      hunger: position ? bot.food ?? null : null,
      entities: position ? Object.values(bot.entities)
        .filter((entity) => visibleEntities.has(entity.id) && entity.id !== bot.entity.id && entity.isValid)
        .map((entity) => ({ entity, distance: entity.position.distanceTo(position) }))
        .filter((entry) => entry.distance <= 32)
        .sort((left, right) => left.distance - right.distance || left.entity.id - right.entity.id)
        .slice(0, 32)
        .map((entry) => ({
          id: entry.entity.id,
          name: entry.entity.name ?? 'unknown',
          type: entry.entity.type ?? 'other',
          username: entry.entity.username ?? null,
          position: coordinates(entry.entity.position),
          velocity: coordinates(entry.entity.velocity),
          distance: entry.distance
        })) : [],
      inventory: position ? {
        items: bot.inventory.slots.flatMap((item, slot) => item ? [{ slot, name: item.name, count: item.count }] : []),
        empty_slots: bot.inventory.emptySlotCount(),
        selected_slot: bot.quickBarSlot
      } : { items: [], empty_slots: 0, selected_slot: null },
      blocks,
      ...control()
    };
    const changed = (Object.keys(data) as (keyof typeof data)[])
      .filter((key) => JSON.stringify(snapshot?.[key]) !== JSON.stringify(data[key]));
    snapshot = {
      ...data, snapshot_version: 1,
      revision: (snapshot?.revision ?? 0) + Number(changed.length > 0), captured_at: Date.now()
    };
    if (changed.length) emit({ snapshot, changed });
    return snapshot;
  };

  const refresh = (): void => {
    if (scheduled || stopped) return;
    scheduled = true;
    queueMicrotask(() => {
      scheduled = false;
      if (!stopped) sample();
    });
  };
  const onInjected = (): void => {
    inventory = bot.inventory;
    inventory.on('updateSlot', refresh);
  };
  const onEntitySpawn = (entity: Bot['entity']): void => {
    visibleEntities.add(entity.id);
    refresh();
  };
  const onEntityGone = (entity: Bot['entity']): void => {
    visibleEntities.delete(entity.id);
    refresh();
  };
  // Mineflayer retains its entity map across respawn; old-world entities are no longer visible.
  const onRespawn = (): void => { visibleEntities.clear(); };
  bot.once('inject_allowed', onInjected);
  bot.on('entitySpawn', onEntitySpawn);
  bot.on('entityGone', onEntityGone);
  bot.on('respawn', onRespawn);
  for (const event of STATE_EVENTS) bot.on(event, refresh);
  const timer = setInterval(refresh, 250);
  refresh();
  return {
    sample,
    refresh,
    stop: (): void => {
      stopped = true;
      clearInterval(timer);
      bot.off('inject_allowed', onInjected);
      bot.off('entitySpawn', onEntitySpawn);
      bot.off('entityGone', onEntityGone);
      bot.off('respawn', onRespawn);
      inventory?.off('updateSlot', refresh);
      for (const event of STATE_EVENTS) bot.off(event, refresh);
    }
  };
}
