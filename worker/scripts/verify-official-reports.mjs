import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const require = createRequire(import.meta.url);
const data = require('minecraft-data')('26.3');
const reportDirectory = process.argv[2];
if (!reportDirectory) throw new Error('Usage: node scripts/verify-official-reports.mjs <official datagen reports directory>');
const report = (name) => JSON.parse(readFileSync(join(reportDirectory, `${name}.json`), 'utf8'));
assert.equal(data.version.minecraftVersion, '26.3');
assert.equal(data.version.majorVersion, '26.3');
assert.equal(data.version.version, 777);
assert.equal(data.version.dataVersion, 5023);

const packets = report('packets');
let packetIdsChecked = 0;
const aliases = {
  spawn_entity: 'add_entity',
  animation: 'animate',
  position: 'player_position',
  map_chunk: 'level_chunk_with_light',
  player_info: 'player_info_update',
  entity_update_attributes: 'update_attributes',
  chat_message: 'chat',
  teleport_confirm: 'accept_teleportation',
  success: 'login_finished',
  set_protocol: 'intention',
  finish_configuration: 'finish_configuration'
};
for (const [state, directions] of Object.entries(packets)) {
  const nativeState = state === 'handshake' ? 'handshaking' : state;
  for (const [direction, entries] of Object.entries(directions)) {
    const native = data.protocol[nativeState]?.[direction === 'clientbound' ? 'toClient' : 'toServer'];
    if (!native) {
      assert.equal(Object.keys(entries).length, 0, `${state}/${direction} missing`);
      continue;
    }
    // The legacy 0xfe server-list probe is not a modern protocol packet.
    const mappings = Object.entries(native.types.packet[1][0].type[1].mappings).filter(([, name]) => name !== 'legacy_server_list_ping');
    assert.equal(mappings.length, Object.keys(entries).length, `${state}/${direction} packet count`);
    for (const [id, name] of mappings) {
      const entry = entries[`minecraft:${aliases[name] ?? name}`];
      if (!entry) continue;
      assert.equal(Number(id), entry.protocol_id, `${state}/${direction}/${name}`);
      packetIdsChecked += 1;
    }
  }
}
for (const [state, direction, name, id] of [
  ['configuration', 'clientbound', 'post_effects', 0x0a],
  ['play', 'clientbound', 'add_transient_block', 0x25],
  ['play', 'clientbound', 'post_effects', 0x53],
  ['play', 'clientbound', 'swing_animation', 0x7b],
  ['play', 'serverbound', 'punch', 0x2e],
  ['play', 'serverbound', 'spectator_action', 0x3f]
]) assert.equal(packets[state][direction][`minecraft:${name}`].protocol_id, id, `${name} official 26.3 ID`);

const registries = report('registries');
const registryCounts = {};
for (const [name, entries] of [
  ['block', data.blocksArray],
  ['item', data.itemsArray],
  ['entity_type', data.entitiesArray],
  ['particle_type', data.particlesArray],
  ['mob_effect', data.effectsArray],
  ['attribute', data.attributesArray]
]) {
  const official = registries[`minecraft:${name}`].entries;
  assert.equal(entries.length, Object.keys(official).length, `${name} registry count`);
  for (const [index, entry] of entries.entries()) {
    const resource = entry.resource ?? `minecraft:${entry.name === 'BadLuck' ? 'unluck' : entry.name.replace(/([a-z])([A-Z])/g, '$1_$2').toLowerCase()}`;
    assert.equal(entry.id ?? index, official[resource]?.protocol_id, `${name}/${resource}`);
  }
  registryCounts[name] = entries.length;
}
const blocks = report('blocks');
let blockStatesChecked = 0;
for (const block of data.blocksArray) {
  const states = blocks[`minecraft:${block.name}`].states;
  assert.equal(block.minStateId, Math.min(...states.map((state) => state.id)), `${block.name} minStateId`);
  assert.equal(block.maxStateId, Math.max(...states.map((state) => state.id)), `${block.name} maxStateId`);
  assert.equal(block.defaultState, states.find((state) => state.default).id, `${block.name} defaultState`);
  blockStatesChecked += states.length;
}
console.log(JSON.stringify({ minecraft_version: '26.3', protocol: 777, data_version: 5023, packet_ids_checked: packetIdsChecked, registry_counts: registryCounts, block_states_checked: blockStatesChecked }));
