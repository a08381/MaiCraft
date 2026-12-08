import type { Bot } from 'mineflayer';
import pathfinding from 'mineflayer-pathfinder';
import { Vec3 } from 'vec3';
import type { DangerPayload, DangerSummary, ReactiveConfig } from './generated/protocol.js';

const { goals } = pathfinding;

const HOSTILE = new Set(['zombie', 'husk', 'drowned', 'skeleton', 'stray', 'bogged', 'wither_skeleton', 'creeper', 'spider', 'cave_spider', 'witch', 'pillager', 'vindicator', 'evoker', 'ravager', 'phantom', 'endermite', 'silverfish', 'slime', 'magma_cube', 'blaze', 'ghast', 'guardian', 'elder_guardian', 'breeze', 'warden', 'wither', 'ender_dragon']);
const HOT = new Set(['lava', 'fire', 'soul_fire', 'campfire', 'soul_campfire', 'magma_block']);
const FOOD = new Set(['bread', 'cooked_beef', 'cooked_porkchop', 'cooked_chicken', 'cooked_mutton', 'cooked_rabbit', 'baked_potato', 'golden_carrot', 'apple', 'carrot']);

export function createReactiveController(
  bot: Bot,
  config: ReactiveConfig,
  actionsEnabled: boolean,
  online: () => boolean,
  interrupt: (code: string, message: string) => string | null,
  emit: (payload: DangerPayload) => void,
  changed: () => void
) {
  let danger: DangerSummary | null = null;
  let lastDetectedAt = 0;
  let actionTimer: NodeJS.Timeout | undefined;
  let stopped = false;
  let reactionGeneration = 0;
  const visibleEntities = new Set<number>();
  const stopMotion = (): void => {
    if (actionsEnabled) bot.pathfinder.setGoal(null);
    bot.clearControlStates();
  };
  const evaluate = (): void => {
    if (stopped || !config.enabled || !online()) return;
    const position = bot.entity.position;
    const feet = bot.blockAt(position.floored());
    const head = bot.blockAt(position.floored().offset(0, 1, 0));
    const below = bot.blockAt(position.floored().offset(0, -1, 0));
    const hostiles = Object.values(bot.entities).filter((entity) => visibleEntities.has(entity.id) && entity.id !== bot.entity.id && entity.isValid && HOSTILE.has(entity.name ?? '') && entity.position.distanceTo(position) <= config.hostile_distance);
    const projectile = Object.values(bot.entities).find((entity) => {
      if (!visibleEntities.has(entity.id) || !entity.isValid || !['arrow', 'spectral_arrow', 'fireball', 'small_fireball', 'wither_skull', 'trident', 'tnt'].includes(entity.name ?? '')) return false;
      const relative = entity.position.minus(position);
      return relative.norm() < 5 && (entity.name === 'tnt' || relative.dot(entity.velocity) < 0);
    });
    const threat = position.y < (bot.game as Bot['game'] & { minY: number }).minY + 2 ? { reason: 'void', priority: 100 }
      : feet && HOT.has(feet.name) ? { reason: 'fire_lava', priority: 95 }
      : bot.oxygenLevel < 5 ? { reason: 'drowning', priority: 94 }
      : head?.boundingBox === 'block' ? { reason: 'suffocation', priority: 93 }
      : bot.entity.velocity.y < -0.6 && !bot.entity.onGround ? { reason: 'falling', priority: 90 }
      : projectile ? { reason: 'projectile_explosion', priority: 88 }
      : bot.health > 0 && bot.health <= config.low_health ? { reason: 'low_health', priority: 85 }
      : hostiles.length ? { reason: 'hostile', priority: 80 }
      : Number(bot.entity.metadata[0]) & 1 ? { reason: 'burning', priority: 78 }
      : bot.food <= config.low_hunger ? { reason: 'low_hunger', priority: 70 }
      : below && below.boundingBox === 'empty' && !['water', 'bubble_column'].includes(feet?.name ?? '') && !bot.entity.onGround ? { reason: 'edge', priority: 65 }
      : null;
    if (!threat) {
      if (!danger || Date.now() - lastDetectedAt < config.cooldown_ms) return;
      danger = null;
      reactionGeneration += 1;
      stopMotion();
      bot.deactivateItem();
      emit({ danger: null, action: 'cleared', interrupted_request_id: null });
      changed();
      return;
    }
    lastDetectedAt = Date.now();
    if (danger?.reason === threat.reason) return;
    if (danger && danger.priority > threat.priority) return;
    danger = { ...threat, detected_at: Date.now() };
    const interrupted = interrupt('safety_interrupted', `本地避险中断: ${threat.reason}`);
    clearTimeout(actionTimer);
    const generation = ++reactionGeneration;
    let action = 'stop';
    if (actionsEnabled) {
      if (threat.reason === 'drowning') {
        bot.setControlState('jump', true);
        action = 'surface';
      }
      const source = hostiles[0]?.position ?? projectile?.position;
      const candidates = [new Vec3(1, 0, 0), new Vec3(-1, 0, 0), new Vec3(0, 0, 1), new Vec3(0, 0, -1)]
        .map((direction) => position.floored().plus(direction))
        .filter((point) => {
          const floor = bot.blockAt(point.offset(0, -1, 0));
          const space = bot.blockAt(point);
          return floor?.boundingBox === 'block' && !HOT.has(floor.name) && space?.boundingBox === 'empty' && !HOT.has(space.name) && bot.blockAt(point.offset(0, 1, 0))?.boundingBox === 'empty';
        })
        .sort((left, right) => source ? right.distanceTo(source) - left.distanceTo(source) : left.distanceTo(position) - right.distanceTo(position));
      if (candidates.length && ['hostile', 'fire_lava', 'burning', 'suffocation', 'projectile_explosion', 'low_health'].includes(threat.reason)) {
        bot.pathfinder.setGoal(new goals.GoalNear(candidates[0].x, candidates[0].y, candidates[0].z, 0));
        action = 'retreat';
      }
      const food = bot.inventory.items().find((item) => FOOD.has(item.name));
      const reactionMs = food && bot.food < 20 && ['low_health', 'low_hunger'].includes(threat.reason) ? Math.max(2000, config.action_ms) : config.action_ms;
      const expiresAt = Date.now() + reactionMs;
      if (food && bot.food < 20 && ['low_health', 'low_hunger'].includes(threat.reason)) {
        // The signal owns this finite reaction; ordinary actions remain blocked until danger clears.
        void bot.equip(food, 'hand').then(() => {
          if (stopped || reactionGeneration !== generation || Date.now() >= expiresAt) return;
          return bot.consume();
        }).catch(() => undefined);
        action = 'eat';
      }
      actionTimer = setTimeout(() => { reactionGeneration += 1; stopMotion(); bot.deactivateItem(); }, reactionMs);
    }
    emit({ danger, action, interrupted_request_id: interrupted });
    changed();
  };
  const onUnavailable = (): void => {
    interrupt('session_interrupted', '连接、死亡或维度变化中断行动');
    clearTimeout(actionTimer);
    reactionGeneration += 1;
    bot.deactivateItem();
    danger = null;
    visibleEntities.clear();
    changed();
  };
  const onEntitySpawn = (entity: Bot['entity']): void => { visibleEntities.add(entity.id); evaluate(); };
  const onEntityGone = (entity: Bot['entity']): void => { visibleEntities.delete(entity.id); evaluate(); };
  const onTeleport = (): void => {
    interrupt('session_interrupted', '服务器位置修正中断行动');
    clearTimeout(actionTimer);
    reactionGeneration += 1;
    bot.deactivateItem();
    changed();
  };
  const events = ['health', 'entityMoved', 'move', 'blockUpdate'] as const;
  for (const event of events) bot.on(event, evaluate);
  bot.on('entitySpawn', onEntitySpawn);
  bot.on('entityGone', onEntityGone);
  for (const event of ['death', 'respawn', 'end', 'kicked'] as const) bot.on(event, onUnavailable);
  bot.on('forcedMove', onTeleport);
  const timer = setInterval(evaluate, config.sample_ms);
  return {
    danger: (): DangerSummary | null => danger,
    evaluate,
    stop: (): void => {
      stopped = true;
      reactionGeneration += 1;
      clearInterval(timer);
      clearTimeout(actionTimer);
      stopMotion();
      for (const event of events) bot.off(event, evaluate);
      bot.off('entitySpawn', onEntitySpawn);
      bot.off('entityGone', onEntityGone);
      for (const event of ['death', 'respawn', 'end', 'kicked'] as const) bot.off(event, onUnavailable);
      bot.off('forcedMove', onTeleport);
    }
  };
}
