import { setTimeout as delay } from 'node:timers/promises';
import { AsyncLocalStorage } from 'node:async_hooks';
import type { Bot } from 'mineflayer';
import type { Block } from 'prismarine-block';
import type { Window } from 'prismarine-windows';
import pathfinding from 'mineflayer-pathfinder';
import { Vec3 } from 'vec3';
import type { Request, TaskSummary, Vector3, PlacePayload } from './generated/protocol.js';

const { Movements, goals } = pathfinding;

export const ACTIONS = ['navigate', 'interact', 'mine', 'place', 'inventory_action', 'craft_process', 'combat', 'collect_and_deliver', 'build_structure', 'redstone_inspect', 'redstone_operate', 'automation_monitor', 'farm_maintenance'] as const;
export type ActionRequest = Extract<Request, { action: typeof ACTIONS[number] }>;

export class ActionError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

export function createActionController(
  bot: Bot,
  emit: (task: TaskSummary | null) => void,
  changed: () => void
) {
  let active: { request: ActionRequest; controller: AbortController; task: TaskSummary } | undefined;
  let pendingWindow: { signal: AbortSignal; submitted: boolean } | undefined;
  const visibleEntities = new Set<number>();
  bot.on('entitySpawn', (entity) => { visibleEntities.add(entity.id); });
  bot.on('entityGone', (entity) => { visibleEntities.delete(entity.id); });
  bot.on('respawn', () => visibleEntities.clear());
  const actionScope = new AsyncLocalStorage<AbortSignal>();
  const writePacket = bot._client.write.bind(bot._client);
  const mutatingPackets = new Set(['window_click', 'block_place', 'block_dig', 'use_item', 'held_item_slot', 'use_entity', 'arm_animation']);
  // Mineflayer's compound actions retain private click/placement continuations after cancellation.
  bot._client.write = (name, params) => {
    const signal = actionScope.getStore();
    if (mutatingPackets.has(name)) signal?.throwIfAborted();
    if (name === 'block_place' && pendingWindow && pendingWindow.signal === signal) pendingWindow.submitted = true;
    return writePacket(name, params);
  };
  const movements = new Movements(bot);
  movements.canDig = false;
  movements.allow1by1towers = false;
  movements.allowParkour = false;
  movements.allowSprinting = false;
  movements.maxDropDown = 1;
  bot.pathfinder.setMovements(movements);

  const stopMotion = (): void => {
    bot.pathfinder.setGoal(null);
    bot.clearControlStates();
    bot.stopDigging();
    bot.deactivateItem();
  };

  const interrupt = (code: string, message: string): string | null => {
    if (!active) { stopMotion(); return null; }
    const id = active.request.request_id;
    active.task.status = 'interrupted';
    emit(active.task);
    active.controller.abort(new ActionError(code, message));
    stopMotion();
    return id;
  };

  const run = async (request: ActionRequest): Promise<Record<string, unknown>> => {
    if (active) throw new ActionError('action_busy', '已有行动占用移动/背包/交互锁');
    if (pendingWindow) throw new ActionError('window_pending', '上次容器打开结果尚未确认，请等待服务端窗口或重新连接');
    const controller = new AbortController();
    const signal = controller.signal;
    const task: TaskSummary = { request_id: request.request_id, action: request.action, status: 'running', started_at: Date.now() };
    active = { request, controller, task };
    emit(task);
    changed();
    const timer = setTimeout(() => interrupt('deadline_exceeded', '行动已超过截止时间'), Math.max(0, request.deadline_ms - Date.now()));
    const cancelled = new Promise<never>((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), { once: true }));
    const wait = async <T>(operation: Promise<T>): Promise<T> => {
      const result = await Promise.race([operation, cancelled]);
      signal.throwIfAborted();
      return result;
    };
    const vector = (position: Vector3): Vec3 => new Vec3(position.x, position.y, position.z);
    const blockAt = (position: Vector3) => {
      const target = vector(position).floored();
      if (target.distanceTo(bot.entity.position) > 4.5) throw new ActionError('out_of_reach', '目标超出4.5格交互范围');
      const block = bot.blockAt(target);
      if (!block) throw new ActionError('chunk_unavailable', '目标区块未加载');
      return block;
    };
    const inspect = (position: Vector3) => {
      const target = vector(position);
      if (target.distanceTo(bot.entity.position) > 16) throw new ActionError('out_of_reach', '观察目标超出16格范围');
      const block = bot.blockAt(target);
      if (!block) throw new ActionError('chunk_unavailable', '目标区块未加载');
      return { position, name: block.name, properties: block.getProperties() };
    };
    const itemNamed = (name: string, count = 1) => {
      const item = bot.inventory.items().find((candidate) => candidate.name === name && candidate.count >= count);
      if (!item) throw new ActionError('missing_material', `缺少物品: ${name} × ${count}`);
      return item;
    };
    const openWindow = (target: Block): Promise<Window> => {
      if (bot.currentWindow) throw new ActionError('window_busy', '已有打开的容器，请先关闭');
      return new Promise((resolve, reject) => {
        const opening = { signal, submitted: false };
        pendingWindow = opening;
        const cleanup = (): void => {
          if (pendingWindow === opening) pendingWindow = undefined;
          bot.off('windowOpen', onOpen);
          bot.off('end', onEnd);
          signal.removeEventListener('abort', onAbort);
        };
        const onOpen = (window: Window): void => {
          cleanup();
          if (!signal.aborted) { resolve(window); return; }
          void bot.closeWindow(window).then(() => reject(signal.reason), reject);
        };
        const onEnd = (): void => {
          cleanup();
          reject(new ActionError('session_interrupted', '连接已关闭，容器打开结果不可确认'));
        };
        const onAbort = (): void => {
          if (opening.submitted) return;
          cleanup();
          reject(signal.reason);
        };
        // Window replies have no request id; a cancelled open owns its late reply until drained.
        bot.once('windowOpen', onOpen);
        bot.once('end', onEnd);
        signal.addEventListener('abort', onAbort, { once: true });
        void bot.activateBlock(target).catch((error: unknown) => { cleanup(); reject(error); });
      });
    };
    const navigate = async (target: Vector3, range = 1, maxDistance = 128): Promise<void> => {
      const point = vector(target);
      if (point.distanceTo(bot.entity.position) > maxDistance) throw new ActionError('distance_limit', '目标超出本次导航距离上限');
      await wait(bot.pathfinder.goto(new goals.GoalNear(point.x, point.y, point.z, range)));
      if (point.distanceTo(bot.entity.position) > range + 1) throw new ActionError('goal_not_reached', '导航结束但未满足到达条件');
    };
    const place = async (payload: PlacePayload): Promise<void> => {
      const target = blockAt(payload.position);
      if (target.boundingBox !== 'empty' && !['water', 'tall_grass', 'short_grass', 'snow'].includes(target.name)) throw new ActionError('target_occupied', '放置目标已被方块占据');
      const faces = { up: new Vec3(0, 1, 0), down: new Vec3(0, -1, 0), north: new Vec3(0, 0, -1), south: new Vec3(0, 0, 1), east: new Vec3(1, 0, 0), west: new Vec3(-1, 0, 0) };
      const face = payload.face ? faces[payload.face] : Object.values(faces).find((direction) => bot.blockAt(target.position.minus(direction))?.boundingBox === 'block');
      if (!face) throw new ActionError('missing_support', '目标没有可用支撑方块');
      const support = bot.blockAt(target.position.minus(face));
      if (!support || support.boundingBox !== 'block') throw new ActionError('missing_support', '指定方向没有可用支撑方块');
      await wait(bot.equip(itemNamed(payload.item), 'hand'));
      await wait(bot.placeBlock(support, face));
      if (bot.blockAt(target.position)?.name !== payload.item) throw new ActionError('placement_unverified', '服务端未确认期望放置结果');
    };
    return await actionScope.run(signal, async () => {
      try {
        if (request.action === 'redstone_inspect') {
          return { components: request.payload.positions.map(inspect) };
        }
        if (request.action === 'redstone_operate') {
          const payload = request.payload;
          const target = blockAt(payload.position);
          if (target.name !== 'lever' && !target.name.endsWith('_button')) throw new ActionError('unsupported_component', '只允许操作拉杆或按钮');
          const powered = (): boolean => {
            const current = bot.blockAt(target.position);
            return current?.name === target.name && current.getProperties().powered === payload.powered;
          };
          const activated = !powered() && (target.name === 'lever' || payload.powered);
          if (activated) await wait(bot.activateBlock(target));
          const deadline = Date.now() + (payload.verify_timeout_ms ?? 1500);
          while (!powered() && Date.now() < deadline) await wait(delay(50, undefined, { signal }));
          if (!powered()) throw new ActionError('redstone_unverified', '服务端未确认期望的红石信号状态');
          return { ...inspect(payload.position), activated, verified: true };
        }
        if (request.action === 'automation_monitor') {
          const payload = request.payload;
          let components = payload.checks.map((check) => inspect(check.position));
          const matches = (): boolean => payload.checks.every((check, index) => components[index].name === check.block && Object.entries(check.properties ?? {}).every(([name, value]) => components[index].properties[name] === value));
          const deadline = Date.now() + (payload.verify_timeout_ms ?? 1000);
          while (!matches() && Date.now() < deadline) {
            await wait(delay(50, undefined, { signal }));
            components = payload.checks.map((check) => inspect(check.position));
          }
          const issues = payload.checks.flatMap((check, index) => {
            const actual = components[index];
            return actual.name !== check.block || Object.entries(check.properties ?? {}).some(([name, value]) => actual.properties[name] !== value)
              ? [{ code: 'component_mismatch', position: check.position, expected: check.block }]
              : [];
          });
          if (!payload.container) return { ready: issues.length === 0, issues, components };
          const target = blockAt(payload.container);
          if (!['chest', 'trapped_chest', 'barrel', 'hopper', 'dispenser', 'dropper', 'shulker_box'].includes(target.name) && !target.name.endsWith('_shulker_box')) {
            throw new ActionError('unsupported_container', '此监控仅允许箱子、木桶、漏斗、发射器、投掷器或潜影盒');
          }
          const window = await wait(openWindow(target));
          try {
            const slots = window.slots.slice(0, window.inventoryStart);
            const items = slots.flatMap((item, slot) => item ? [{ slot, name: item.name, count: item.count }] : []);
            const count = items.filter((item) => !payload.item || item.name === payload.item).reduce((sum, item) => sum + item.count, 0);
            const emptySlots = slots.filter((item) => item === null).length;
            if (emptySlots === 0) issues.push({ code: 'container_full', position: payload.container, expected: target.name });
            if (payload.minimum_count !== undefined && count < payload.minimum_count) issues.push({ code: 'container_underflow', position: payload.container, expected: target.name });
            if (payload.maximum_count !== undefined && count > payload.maximum_count) issues.push({ code: 'container_overflow', position: payload.container, expected: target.name });
            return { ready: issues.length === 0, issues, components, container: { position: payload.container, name: target.name, items, count, empty_slots: emptySlots, full: emptySlots === 0 } };
          } finally {
            if (bot.currentWindow === window) await bot.closeWindow(window);
          }
        }
        if (request.action === 'farm_maintenance') {
          const crops = { wheat: { seed: 'wheat_seeds', age: 7, support: 'farmland' }, carrots: { seed: 'carrot', age: 7, support: 'farmland' }, potatoes: { seed: 'potato', age: 7, support: 'farmland' }, beetroots: { seed: 'beetroot_seeds', age: 3, support: 'farmland' }, nether_wart: { seed: 'nether_wart', age: 3, support: 'soul_sand' } };
          const targets = request.payload.positions.map((position) => {
            const block = blockAt(position);
            const crop = crops[block.name as keyof typeof crops];
            if (!crop) throw new ActionError('unsupported_crop', '只允许维护小麦、胡萝卜、马铃薯、甜菜根或下界疣');
            const support = bot.blockAt(block.position.offset(0, -1, 0));
            if (!support || support.name !== crop.support) throw new ActionError('missing_support', '作物下方缺少对应耕地');
            if (!bot.canDigBlock(block)) throw new ActionError('cannot_dig', '当前状态不能收获目标作物');
            return { block, crop, support, mature: Number(block.getProperties().age) === crop.age };
          });
          const mature = targets.filter((target) => target.mature);
          if (mature.length > 0 && bot.inventory.emptySlotCount() === 0) throw new ActionError('inventory_full', '背包已满，停止收获');
          const required = new Map<string, number>();
          for (const target of mature) required.set(target.crop.seed, (required.get(target.crop.seed) ?? 0) + 1);
          for (const [seed, count] of required) {
            if (bot.inventory.items().filter((item) => item.name === seed).reduce((sum, item) => sum + item.count, 0) < count) throw new ActionError('missing_material', `收获前须备齐补种材料: ${seed} × ${count}`);
          }
          let harvested = 0;
          for (const target of mature) {
            signal.throwIfAborted();
            if (bot.blockAt(target.block.position)?.stateId !== target.block.stateId) throw new ActionError('crop_changed', '作物状态已改变，停止收获');
            await wait(bot.dig(target.block));
            if (bot.blockAt(target.block.position)?.name !== 'air') throw new ActionError('mining_unverified', '服务端未确认作物收获');
            await wait(bot.equip(itemNamed(target.crop.seed), 'hand'));
            await wait(bot.placeBlock(target.support, new Vec3(0, 1, 0)));
            const replanted = bot.blockAt(target.block.position);
            if (replanted?.name !== target.block.name || Number(replanted.getProperties().age) !== 0) throw new ActionError('replant_unverified', '服务端未确认作物补种');
            harvested += 1;
          }
          return { inspected: targets.length, harvested, replanted: harvested, immature: targets.length - mature.length };
        }
        if (request.action === 'navigate') {
          await navigate(request.payload.target, request.payload.range ?? 1, request.payload.max_distance ?? 128);
          return { reached: true, position: { x: bot.entity.position.x, y: bot.entity.position.y, z: bot.entity.position.z } };
        }
        if (request.action === 'interact') {
          if (request.payload.operation === 'close') {
            if (bot.currentWindow) await wait(bot.closeWindow(bot.currentWindow));
            return { closed: true };
          }
          const target = blockAt(request.payload.position);
          if (request.payload.operation === 'activate') {
            await wait(bot.activateBlock(target));
            return { activated: target.name };
          }
          const window = await wait(openWindow(target));
          return { window_id: window.id, title: window.title, items: window.slots.flatMap((item, slot) => item ? [{ slot, name: item.name, count: item.count }] : []) };
        }
        if (request.action === 'mine') {
          const target = blockAt(request.payload.position);
          if (!bot.canDigBlock(target)) throw new ActionError('cannot_dig', '当前状态不能采掘目标方块');
          if (bot.inventory.emptySlotCount() === 0) throw new ActionError('inventory_full', '背包已满，停止采掘');
          const tool = bot.pathfinder.bestHarvestTool(target);
          if (tool) await wait(bot.equip(tool, 'hand'));
          await wait(bot.dig(target));
          if (bot.blockAt(target.position)?.type === target.type) throw new ActionError('mining_unverified', '服务端未确认方块采掘结果');
          return { mined: target.name, position: request.payload.position };
        }
        if (request.action === 'place') {
          await place(request.payload);
          return { placed: request.payload.item, position: request.payload.position };
        }
        if (request.action === 'build_structure') {
          for (const block of request.payload.blocks) await place(block);
          return { placed: request.payload.blocks.length };
        }
        if (request.action === 'inventory_action') {
          const payload = request.payload;
          if (payload.operation === 'select') bot.setQuickBarSlot(payload.slot!);
          if (payload.operation === 'move') await wait(bot.moveSlotItem(payload.from_slot!, payload.to_slot!));
          if (payload.operation === 'equip') await wait(bot.equip(itemNamed(payload.item!), payload.destination ?? 'hand'));
          if (payload.operation === 'toss') {
            const item = itemNamed(payload.item!, payload.count ?? 1);
            await wait(bot.toss(item.type, null, payload.count ?? 1));
          }
          return { operation: payload.operation, completed: true };
        }
        if (request.action === 'craft_process') {
          const item = bot.registry.itemsByName[request.payload.item];
          if (!item) throw new ActionError('unknown_item', '未知合成物品');
          const table = request.payload.table ? blockAt(request.payload.table) : null;
          if (table && table.name !== 'crafting_table') throw new ActionError('wrong_workstation', '指定方块不是工作台');
          const recipe = bot.recipesFor(item.id, null, request.payload.count ?? 1, table)[0];
          if (!recipe) throw new ActionError('missing_recipe_material', '无可用配方或合成材料不足');
          const repetitions = Math.ceil((request.payload.count ?? 1) / recipe.result.count);
          for (let index = 0; index < repetitions; index += 1) await wait(bot.craft(recipe, 1, table ?? undefined));
          return { crafted: item.name, count: repetitions * recipe.result.count };
        }
        if (request.action === 'combat') {
          if (request.payload.operation === 'stop') { stopMotion(); return { stopped: true }; }
          const entity = bot.entities[request.payload.entity_id];
          if (!entity || !entity.isValid || !visibleEntities.has(entity.id)) throw new ActionError('entity_unavailable', '目标实体已不可见');
          if (entity.type === 'player') throw new ActionError('player_combat_rejected', '不允许攻击玩家');
          for (let index = 0; index < (request.payload.attacks ?? 1); index += 1) {
            signal.throwIfAborted();
            if (!entity.isValid) break;
            if (entity.position.distanceTo(bot.entity.position) > 3) throw new ActionError('out_of_reach', '攻击目标超出3格范围');
            bot.attack(entity);
            await wait(delay(650, undefined, { signal }));
          }
          return { attacked: entity.id, target_visible: entity.isValid };
        }
        const entity = bot.entities[request.payload.entity_id];
        if (!entity || !entity.isValid || !visibleEntities.has(entity.id) || entity.name !== 'item') throw new ActionError('item_entity_unavailable', '待收集掉落物不存在');
        await navigate(entity.position, 0.5, 64);
        await wait(delay(400, undefined, { signal }));
        const item = itemNamed(request.payload.item, request.payload.count ?? 1);
        await navigate(request.payload.target, 1, 128);
        await wait(bot.toss(item.type, null, request.payload.count ?? 1));
        return { delivered: request.payload.item, count: request.payload.count ?? 1, target: request.payload.target };
      } finally {
        clearTimeout(timer);
        if (!signal.aborted) stopMotion();
        active = undefined;
        emit(null);
        changed();
      }
    });
  };

  return {
    run,
    interrupt,
    cancel: (id: string): boolean => {
      if (active?.request.cancellation_id !== id) return false;
      interrupt('cancelled', '行动已取消');
      return true;
    },
    task: (): TaskSummary | null => active?.task ?? null
  };
}
