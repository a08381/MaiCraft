import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { appendFileSync, copyFileSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join, resolve } from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'

const require = createRequire(import.meta.url)
const mineflayer = require('mineflayer')
const { Vec3 } = require('vec3')
const { pathfinder, Movements, goals } = require('mineflayer-pathfinder')
const mode = process.argv[2]
const root = resolve(process.argv[3])
const serverDir = join(root, 'vanilla-offline')
const evidenceDir = join(root, 'evidence')
const commands = join(serverDir, 'commands.jsonl')
const serverLog = join(serverDir, 'server.log')
const results = []
const port = 25566
mkdirSync(serverDir, { recursive: true })
mkdirSync(evidenceDir, { recursive: true })

async function waitFor(predicate, description, timeout = 10000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    const result = predicate()
    if (result) return result
    await delay(50)
  }
  throw new Error(`Timed out: ${description}`)
}

async function command(text) {
  const offset = statSync(serverLog).size
  const marker = `VANILLA_COMMAND_${Date.now()}_${Math.random().toString(16).slice(2)}`
  appendFileSync(commands, `${text}\nsay ${marker}\n`)
  return waitFor(() => {
    const output = readFileSync(serverLog).subarray(offset).toString('utf8')
    return output.includes(marker) ? output : false
  }, text, 15000)
}

async function startServer() {
  const sourceJar = process.env.MAICRAFT_SERVER_JAR
  const java = process.env.MAICRAFT_JAVA
  assert.ok(sourceJar && java, 'MAICRAFT_SERVER_JAR and MAICRAFT_JAVA are required')
  assert.equal(createHash('sha1').update(readFileSync(sourceJar)).digest('hex'), '33680f5f2ac32864d6d7cf5e56a705fdb3e05f4c')
  copyFileSync(sourceJar, join(serverDir, 'server.jar'))
  writeFileSync(join(serverDir, 'eula.txt'), 'eula=true\n')
  writeFileSync(join(serverDir, 'server.properties'), [
    'server-ip=127.0.0.1', `server-port=${port}`, 'online-mode=false', 'enforce-secure-profile=false',
    'white-list=false', 'enforce-whitelist=false', 'enable-rcon=false', 'enable-query=false',
    'enable-management-server=false', 'management-server-enabled=false', 'spawn-protection=0',
    'gamemode=survival', 'difficulty=peaceful', 'pvp=true', 'view-distance=3', 'simulation-distance=3',
    'level-name=acceptance-world', 'level-type=minecraft:flat', 'generate-structures=false',
    'max-players=8', 'motd=MaiCraft isolated acceptance', 'sync-chunk-writes=false',
    'pause-when-empty-seconds=0', 'max-tick-time=60000', 'initial-disabled-packs=',
    'resource-pack=', 'require-resource-pack=false', 'accepts-transfers=false'
  ].join('\n') + '\n')
  writeFileSync(commands, '')
  writeFileSync(serverLog, '')
  const child = spawn(java, [
    '-Xms512M', '-Xmx2G', '-jar', 'server.jar', 'nogui'
  ], { cwd: serverDir, stdio: ['pipe', 'pipe', 'pipe'] })
  writeFileSync(join(serverDir, 'process.json'), JSON.stringify({ manager_pid: process.pid, java_pid: child.pid, port }))
  child.stdout.on('data', data => { appendFileSync(serverLog, data); process.stdout.write(data) })
  child.stderr.on('data', data => { appendFileSync(serverLog, data); process.stderr.write(data) })
  let consumed = 0
  const timer = setInterval(() => {
    const input = readFileSync(commands, 'utf8')
    const lastLine = input.lastIndexOf('\n') + 1
    if (lastLine > consumed) child.stdin.write(input.slice(consumed, lastLine))
    consumed = lastLine
  }, 100)
  child.once('exit', code => { clearInterval(timer); process.exitCode = code ?? 1 })
  process.once('SIGTERM', () => child.stdin.write('stop\n'))
  process.once('SIGINT', () => child.stdin.write('stop\n'))
  await once(child, 'exit')
}

async function probe() {
  const username = 'VanillaProbe'
  let bot
  const errors = []
  const disconnects = []
  const packetCounts = {}
  const connect = async () => {
    const candidate = mineflayer.createBot({ host: '127.0.0.1', port, username, version: '26.3', auth: 'offline', physicsEnabled: true })
    candidate.on('error', error => errors.push(error.message))
    candidate.on('kicked', reason => disconnects.push(reason))
    candidate._client.on('packet', (packet, metadata) => { packetCounts[metadata.name] = (packetCounts[metadata.name] ?? 0) + 1 })
    bot = candidate
    await Promise.race([once(candidate, 'spawn'), delay(30000).then(() => { throw new Error('spawn timeout') })])
    await Promise.race([candidate.waitForChunksToLoad(), delay(30000).then(() => { throw new Error('chunk load timeout') })])
    return candidate
  }
  const position = () => ({ x: bot.entity.position.x, y: bot.entity.position.y, z: bot.entity.position.z })
  const teleport = async (x = 0.5, y = 64, z = 0.5) => {
    await command(`tp ${username} ${x} ${y} ${z} 0 0`)
    await waitFor(() => bot.entity.position.distanceTo(new Vec3(x, y, z)) < 0.5, 'teleport setup')
    await delay(300)
  }
  const block = (x, y, z) => bot.blockAt(new Vec3(x, y, z))
  const items = () => bot.inventory.items().map(item => ({ name: item.name, count: item.count, slot: item.slot }))
  const test = async (name, action) => {
    const started = Date.now()
    try {
      const evidence = await Promise.race([action(), delay(25000).then(() => { throw new Error(`${name} deadline`) })])
      results.push({ name, status: 'passed', duration_ms: Date.now() - started, evidence })
    } catch (error) {
      results.push({ name, status: 'failed', duration_ms: Date.now() - started, error: error.stack })
      bot.clearControlStates()
      if (bot.pathfinder) bot.pathfinder.setGoal(null)
    }
    writeFileSync(join(evidenceDir, 'vanilla-results.json'), JSON.stringify({ version: '26.3', protocol: 777, product_actions: 'disabled', results, errors, disconnects, packet_counts: packetCounts }, null, 2))
    process.stdout.write(`${JSON.stringify(results.at(-1))}\n`)
  }
  const serverPosition = async () => {
    const output = await command(`data get entity ${username} Pos`)
    const coordinates = /following entity data: \[([-\d.]+)d, ([-\d.]+)d, ([-\d.]+)d\]/.exec(output)
    assert.ok(coordinates, output)
    const server = new Vec3(...coordinates.slice(1).map(Number))
    assert.ok(bot.entity.position.distanceTo(server) < 1, 'server and client positions agree')
    return { position: server, output }
  }
  try {
    bot = await connect()
    await command(`clear ${username}`)
    await command('kill @e[tag=acceptance_entity]')
    await command('kill @e[tag=acceptance_combat]')
    await command('fill -24 63 -24 24 63 24 stone')
    await command('fill -24 64 -24 24 69 24 air')
    await command('time set day')
    await command('weather clear')
    await command(`spawnpoint ${username} 0 64 0`)
    await teleport()
    await test('handshake_spawn_chunks', async () => {
      assert.equal(bot.version, '26.3')
      assert.equal(bot.registry.version.version, 777)
      assert.equal(block(0, 63, 0).name, 'stone')
      await command('setblock 16 64 1 sea_lantern')
      await waitFor(() => block(16, 64, 1)?.name === 'sea_lantern', 'cross chunk block')
      return { position: position(), chunk_count: Object.keys(bot.world.async.columns).length, cross_chunk_block: block(16, 64, 1).name }
    })
    await test('chunk_block_sky_light', async () => {
      await waitFor(() => bot.world.getColumn(1, 0).getBlockLight(new Vec3(0, 64, 1)) === 15, 'sea lantern light')
      const column = bot.world.getColumn(1, 0)
      assert.equal(column.getSkyLight(new Vec3(1, 66, 1)), 15)
      assert.equal(column.getBlockLight(new Vec3(1, 64, 1)), 14)
      return { block_light: column.getBlockLight(new Vec3(0, 64, 1)), adjacent_block_light: column.getBlockLight(new Vec3(1, 64, 1)), sky_light: column.getSkyLight(new Vec3(1, 66, 1)) }
    })
    await test('chinese_url_chat', async () => {
      const marker = `Vanilla中文 https://example.com/${Date.now()}`
      const received = []
      const listener = (username, message) => received.push({ username, message })
      bot.on('chat', listener)
      bot.chat(marker)
      await waitFor(() => received.some(message => message.message === marker), 'real server echoed chat')
      bot.off('chat', listener)
      assert.ok(readFileSync(serverLog, 'utf8').includes(marker))
      return { sent: marker, received: received.find(message => message.message === marker), server_log: true }
    })
    await test('entity_block_entity', async () => {
      await command('summon armor_stand 2 64 2 {Tags:["acceptance_entity"],CustomName:{text:"AcceptanceEntity"},NoGravity:1b}')
      await waitFor(() => Object.values(bot.entities).some(entity => entity.name === 'armor_stand' && entity.position.distanceTo(new Vec3(2, 64, 2)) < 1), 'armor stand entity')
      await command('setblock 2 64 0 oak_sign[rotation=0]{front_text:{messages:[{text:"MaiCraft"},{text:"Vanilla26.3"},{text:""},{text:""}]}}')
      await waitFor(() => block(2, 64, 0)?.entity, 'sign block entity')
      const sign = block(2, 64, 0)
      assert.match(JSON.stringify(sign.entity), /MaiCraft/)
      return { entity: Object.values(bot.entities).find(entity => entity.name === 'armor_stand')?.position, sign_nbt: sign.entity }
    })
    await test('inventory_chest_transfer', async () => {
      await teleport()
      await command('setblock 2 64 0 chest')
      await command('item replace block 2 64 0 container.0 with diamond 5')
      await waitFor(() => block(2, 64, 0)?.name === 'chest', 'chest block')
      const chest = await bot.openContainer(block(2, 64, 0))
      assert.equal(chest.containerItems().find(item => item.name === 'diamond').count, 5)
      await chest.withdraw(bot.registry.itemsByName.diamond.id, null, 2)
      assert.equal(chest.containerItems().find(item => item.name === 'diamond').count, 3)
      await chest.close()
      const reopened = await bot.openContainer(block(2, 64, 0))
      assert.equal(reopened.containerItems().find(item => item.name === 'diamond').count, 3)
      const inventory = items()
      assert.equal(inventory.find(item => item.name === 'diamond').count, 2)
      await reopened.close()
      const server = await command('data get block 2 64 0 Items')
      assert.match(server, /count: 3/)
      return { inventory, chest_diamonds: 3, server }
    })
    await test('dig_place', async () => {
      await teleport()
      await command('setblock 2 64 0 dirt')
      await command(`give ${username} dirt 4`)
      await waitFor(() => block(2, 64, 0)?.name === 'dirt' && bot.inventory.items().some(item => item.name === 'dirt'), 'dig and place setup')
      await bot.dig(block(2, 64, 0))
      await waitFor(() => block(2, 64, 0)?.name === 'air', 'bot mined dirt')
      const before = bot.inventory.items().filter(item => item.name === 'dirt').reduce((sum, item) => sum + item.count, 0)
      await bot.equip(bot.inventory.items().find(item => item.name === 'dirt'), 'hand')
      await bot.placeBlock(block(2, 63, 0), new Vec3(0, 1, 0))
      await waitFor(() => block(2, 64, 0)?.name === 'dirt', 'bot placed dirt')
      const server = await command('execute if block 2 64 0 dirt run say VANILLA_PLACED_CONFIRMED')
      assert.match(server, /VANILLA_PLACED_CONFIRMED/)
      return { block: block(2, 64, 0).name, inventory_before_place: before, inventory_after: items(), server }
    })
    await test('movement_collision_jump_step', async () => {
      await teleport(0.5, 64, 5.5)
      const start = position()
      await bot.look(-Math.PI / 2, 0, true)
      bot.setControlState('forward', true)
      await delay(1000)
      bot.clearControlStates()
      assert.ok(bot.entity.position.x > start.x + 1)
      const moved = position()
      await command('fill 5 64 4 5 66 6 stone')
      bot.setControlState('forward', true)
      await delay(1600)
      bot.clearControlStates()
      assert.ok(bot.entity.position.x < 4.8, 'wall blocks actual movement')
      const collided = position()
      const collisionServer = await serverPosition()
      let maxY = bot.entity.position.y
      const tick = () => { maxY = Math.max(maxY, bot.entity.position.y) }
      bot.on('physicsTick', tick)
      bot.setControlState('jump', true)
      await delay(650)
      bot.clearControlStates()
      bot.off('physicsTick', tick)
      assert.ok(maxY > 64.8, 'jump rises above ground')
      await command('fill 5 64 4 5 66 6 air')
      await teleport(0.5, 64, 8.5)
      await command('setblock 2 64 8 stone_slab[type=bottom]')
      await bot.look(-Math.PI / 2, 0, true)
      let stepPeak = bot.entity.position.y
      const stepTick = () => { stepPeak = Math.max(stepPeak, bot.entity.position.y) }
      bot.on('physicsTick', stepTick)
      bot.setControlState('forward', true)
      await delay(1500)
      bot.clearControlStates()
      bot.off('physicsTick', stepTick)
      assert.ok(bot.entity.position.x > 2.5, 'walk over half slab')
      assert.ok(stepPeak >= 64.5, 'half slab caused step up')
      return { start, moved, collided, collision_server: collisionServer, jump_peak: maxY, step_peak: stepPeak, after_slab: position(), server: await serverPosition() }
    })
    await test('pathfinder_reach_obstacle_cancel_timeout', async () => {
      bot.loadPlugin(pathfinder)
      const movements = new Movements(bot)
      movements.canDig = false
      movements.allow1by1towers = false
      movements.allowParkour = false
      bot.pathfinder.setMovements(movements)
      await command('fill 3 64 9 3 66 11 stone')
      await teleport(0.5, 64, 10.5)
      const positions = []
      const tick = () => positions.push(position())
      bot.on('physicsTick', tick)
      await bot.pathfinder.goto(new goals.GoalBlock(7, 64, 10))
      bot.off('physicsTick', tick)
      assert.ok(bot.entity.position.distanceTo(new Vec3(7.5, 64, 10.5)) < 1)
      assert.ok(positions.some(point => point.z < 8.8 || point.z > 12.2), 'path physically goes around wall')
      const reached = position()
      const reachedServer = await serverPosition()
      await teleport(0.5, 64, 14.5)
      bot.pathfinder.setGoal(new goals.GoalBlock(20, 64, 14))
      await delay(250)
      bot.pathfinder.setGoal(null)
      const cancelled = position()
      await delay(600)
      assert.ok(bot.entity.position.distanceTo(new Vec3(cancelled.x, cancelled.y, cancelled.z)) < 1)
      const searchStarted = Date.now()
      const search = [...bot.pathfinder.getPathFromTo(movements, bot.entity.position, new goals.GoalBlock(10000, 64, 10000), { timeout: 150, tickTimeout: 40 })]
      assert.equal(search.at(-1).result.status, 'timeout')
      return { reached, reached_server: reachedServer, cancelled_server: await serverPosition(), sampled_positions: positions.length, min_z: Math.min(...positions.map(point => point.z)), max_z: Math.max(...positions.map(point => point.z)), cancelled, far_path_status: search.at(-1).result.status, search_ms: Date.now() - searchStarted }
    })
    await test('combat_server_damage', async () => {
      await teleport(0.5, 64, -3.5)
      await command('summon pig 2 64 -3 {Tags:["acceptance_combat"],NoAI:1b,PersistenceRequired:1b,Health:10f}')
      const target = await waitFor(() => Object.values(bot.entities).find(entity => entity.name === 'pig' && entity.position.distanceTo(new Vec3(2, 64, -3)) < 1), 'combat pig')
      await command(`give ${username} wooden_sword`)
      await waitFor(() => bot.inventory.items().some(item => item.name === 'wooden_sword'), 'combat sword')
      await bot.equip(bot.inventory.items().find(item => item.name === 'wooden_sword'), 'hand')
      await bot.lookAt(target.position.offset(0, 0.5, 0), true)
      bot.attack(target)
      await delay(700)
      const server = await command('data get entity @e[tag=acceptance_combat,limit=1] Health')
      const health = /following entity data: ([\d.]+)f/.exec(server)
      assert.ok(health && Number(health[1]) < 10, server)
      return { target_id: target.id, health: Number(health[1]), server }
    })
    await test('redstone_lever_lamp_hopper', async () => {
      await teleport(0.5, 64, -8.5)
      await command('setblock 2 64 -8 lever[face=floor,facing=north,powered=false]')
      await command('setblock 3 64 -8 redstone_wire')
      await command('setblock 4 64 -8 redstone_lamp')
      await waitFor(() => block(2, 64, -8)?.name === 'lever', 'redstone setup')
      await bot.activateBlock(block(2, 64, -8))
      await waitFor(() => block(4, 64, -8)?.getProperties().lit === true, 'lamp lit by bot lever')
      const lamp = await command('execute if block 4 64 -8 redstone_lamp[lit=true] run say VANILLA_LAMP_CONFIRMED')
      assert.match(lamp, /VANILLA_LAMP_CONFIRMED/)
      await command('setblock 2 64 -10 chest')
      await command('setblock 2 65 -10 hopper[facing=down]')
      await command('item replace block 2 65 -10 container.0 with cobblestone 3')
      await delay(1800)
      const hopper = await command('data get block 2 64 -10 Items')
      assert.match(hopper, /cobblestone/)
      assert.match(hopper, /count: 3/)
      const destination = await bot.openContainer(block(2, 64, -10))
      const transferred = destination.containerItems().find(item => item.name === 'cobblestone').count
      assert.equal(transferred, 3)
      await destination.close()
      return { lever: block(2, 64, -8).getProperties(), lamp: block(4, 64, -8).getProperties(), hopper_client_count: transferred, hopper_server: hopper }
    })
    await test('death_respawn', async () => {
      const initial = position()
      const death = once(bot, 'death')
      await command(`kill ${username}`)
      await death
      await waitFor(() => bot.health > 0 && bot.entity.position.distanceTo(new Vec3(0.5, 64, 0.5)) < 3, 'automatic respawn', 15000)
      return { initial, after: position(), health: bot.health, server: await serverPosition() }
    })
    await test('disconnect_reconnect', async () => {
      const ended = once(bot, 'end')
      await command(`kick ${username} Vanilla acceptance reconnect`)
      await ended
      bot = await connect()
      assert.equal(bot.health, 20)
      return { reconnected: true, position: position(), server: await serverPosition() }
    })
    process.exitCode = results.some(result => result.status === 'failed') || errors.length ? 1 : 0
  } finally {
    if (bot) bot.quit('Vanilla diagnostics complete')
    await delay(500)
    writeFileSync(join(evidenceDir, 'vanilla-results.json'), JSON.stringify({ version: '26.3', protocol: 777, product_actions: 'disabled', results, errors, disconnects, packet_counts: packetCounts }, null, 2))
  }
}

if (mode === 'server') await startServer()
else if (mode === 'probe') await probe()
else throw new Error('Usage: node acceptance-vanilla.mjs server|probe <run-root>')
