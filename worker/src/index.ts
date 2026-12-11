import { createInterface } from 'node:readline';
import { accessSync, constants, mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { isAbsolute } from 'node:path';
import { setTimeout as scheduleTimeout, clearTimeout } from 'node:timers';
import { Ajv } from 'ajv';
import type { Bot, BotEvents } from 'mineflayer';
import { createProxyConnection } from './proxy.js';
import { createStateObserver } from './state.js';
import { ACTIONS, ActionError, createActionController, type ActionRequest } from './actions.js';
import { createReactiveController } from './reactive.js';
import type {
  ChatPayload,
  Event,
  MicrosoftDeviceCodePayload,
  ReadyPayload,
  ReasonPayload,
  Request,
  Response,
  SpawnPayload,
  StateChangedPayload,
  WorkerConfig
} from './generated/protocol.js';

const MAX_FRAME_BYTES = 64 * 1024;
const VERIFIED_VERSION = '1.21.1';
const NATIVE_VERSION = '26.3';
const schema = JSON.parse(readFileSync(new URL('../../protocol/bridge.schema.json', import.meta.url), 'utf8')) as { $id: string };
const validator = new Ajv({ allErrors: false, strict: true });
validator.addSchema(schema);
const validateConfig = validator.getSchema<WorkerConfig>(`${schema.$id}#/$defs/workerConfig`)!;

const validateRequest = validator.getSchema<Request>(`${schema.$id}#/$defs/request`)!;
const validateDeviceCode = validator.getSchema<MicrosoftDeviceCodePayload>(`${schema.$id}#/$defs/microsoftDeviceCodePayload`)!;

type WorkerState = 'connecting' | 'online' | 'dead' | 'disconnected';
type PendingChat = { timer: NodeJS.Timeout; request: Extract<Request, { action: 'chat_action' }> };

const writeThirdPartyLog = (...values: unknown[]): void => {
  process.stderr.write(`${redact(values.map((value) => String(value)).join(' '))}\n`);
};
console.log = writeThirdPartyLog;
console.info = writeThirdPartyLog;
console.debug = writeThirdPartyLog;

let eventSequence = 0;
let state: WorkerState = 'connecting';
let bot: Bot | undefined;
let stopping = false;
let chatAvailableAt = 0;
let spawned = false;
let authenticated = false;
let loginSubmitted = false;
let loginPassword = '';
let deviceCodeShown = false;
let authenticationTimer: NodeJS.Timeout | undefined;
let proxyConnection: ReturnType<typeof createProxyConnection> | undefined;
let observer: ReturnType<typeof createStateObserver> | undefined;
let actions: ReturnType<typeof createActionController> | undefined;
let reactive: ReturnType<typeof createReactiveController> | undefined;
const redact = (text: string): string => loginPassword ? text.split(loginPassword).join('[REDACTED]') : text;
const pendingChats = new Map<string, PendingChat>();

const writeFrame = (frame: Record<string, unknown>): void => {
  const encoded = JSON.stringify(frame);
  const serialized = `${loginPassword ? encoded.split(JSON.stringify(loginPassword).slice(1, -1)).join('[REDACTED]') : encoded}\n`;
  if (Buffer.byteLength(serialized, 'utf8') > MAX_FRAME_BYTES) {
    process.stderr.write('协议输出帧超过64KiB\n');
    return;
  }
  process.stdout.write(serialized);
};

const emitEvent = (event: Event['event'], payload: object): void => {
  eventSequence += 1;
  writeFrame({ version: 1, kind: 'event', event, sequence: eventSequence, timestamp: Date.now(), payload });
};

const emitProtocolError = (code: string, message: string, retryable: boolean): void => {
  emitEvent('error', { code, message, retryable });
};

const sendResponse = (requestId: string, result: Record<string, unknown>): void => {
  const response: Response = { version: 1, kind: 'response', request_id: requestId, ok: true, result };
  writeFrame(response);
};

const sendErrorResponse = (requestId: string, code: string, message: string, retryable: boolean): void => {
  const response: Response = { version: 1, kind: 'response', request_id: requestId, ok: false, error: { code, message, retryable } };
  writeFrame(response);
};

const reasonText = (reason: unknown): string => typeof reason === 'string' ? reason : JSON.stringify(reason) ?? 'unknown';

const currentDimension = (): string => bot?.game?.dimension ?? 'unknown';

const stop = (): void => {
  if (stopping) return;
  stopping = true;
  scheduleTimeout(() => {
    bot?.removeAllListeners();
    process.exit(process.exitCode ?? 0);
  }, 50);
  for (const pending of pendingChats.values()) {
    clearTimeout(pending.timer);
    sendErrorResponse(pending.request.request_id, 'worker_stopping', 'worker正在停止，聊天未提交', true);
  }
  pendingChats.clear();
  clearTimeout(authenticationTimer);
  observer?.stop();
  reactive?.stop();
  actions?.interrupt('worker_stopping', 'worker 正在停止');
  proxyConnection?.stop();
  if (bot) bot.end();
  input.close();
  process.stdin.destroy();
};

const checkDeadline = (request: Request): boolean => {
  if (request.deadline_ms >= Date.now()) return true;
  sendErrorResponse(request.request_id, 'deadline_exceeded', '请求已超过截止时间', true);
  return false;
};

const healthResult = (): Record<string, unknown> => ({
  connected: state === 'online',
  version: config?.version ?? '',
  protocol_version: config?.version === NATIVE_VERSION ? 777 : 767,
  authenticated,
  capabilities: ['chat_action', 'observe', ...(config?.actions_enabled ? ACTIONS : [])],
  runtime: {
    uptime_ms: Math.round(process.uptime() * 1000),
    memory: process.memoryUsage(),
    listeners: bot ? Object.fromEntries(bot.eventNames().map((name) => [String(name), bot!.listenerCount(name as keyof BotEvents)])) : {},
    pending_chats: pendingChats.size
  }
});

const submitChat = (request: Extract<Request, { action: 'chat_action' }>, config: WorkerConfig): void => {
  const cancellationId = request.cancellation_id;
  if (cancellationId && [...pendingChats.values()].some((pending) => pending.request.cancellation_id === cancellationId)) {
    sendErrorResponse(request.request_id, 'cancellation_id_in_use', 'cancellation_id 已在使用', false);
    return;
  }
  const now = Date.now();
  const delay = Math.max(0, chatAvailableAt - now);
  const deadlineDelay = request.deadline_ms - now;
  if (deadlineDelay <= 0 || delay > deadlineDelay) {
    sendErrorResponse(request.request_id, 'deadline_exceeded', '聊天动作无法在截止时间前提交', true);
    return;
  }
  chatAvailableAt = Math.max(now, chatAvailableAt) + config.chat_cooldown_ms;
  const timer = scheduleTimeout(() => {
    pendingChats.delete(request.request_id);
    if (Date.now() >= request.deadline_ms) {
      sendErrorResponse(request.request_id, 'deadline_exceeded', '聊天动作已超过截止时间', true);
      return;
    }
    if (request.payload.text.startsWith('/')) {
      sendErrorResponse(request.request_id, 'chat_command_rejected', '不允许发送斜杠命令', false);
      return;
    }
    if (state !== 'online' || !bot) {
      sendErrorResponse(request.request_id, 'not_connected', '机器人尚未在线', true);
      return;
    }
    bot.chat(request.payload.text);
    sendResponse(request.request_id, { submitted: true });
  }, delay);
  pendingChats.set(request.request_id, { timer, request });
};

const handleRequest = (request: Request, config: WorkerConfig): void => {
  if (!checkDeadline(request)) return;
  if (request.action === 'health') {
    sendResponse(request.request_id, healthResult());
    return;
  }
  if (request.action === 'observe') {
    if (!observer) {
      sendErrorResponse(request.request_id, 'not_ready', '状态观察尚未初始化', true);
      return;
    }
    sendResponse(request.request_id, { ...observer.sample() });
    return;
  }
  if (request.action === 'cancel') {
    const cancelledAction = actions?.cancel(request.payload.cancellation_id) ?? false;
    const pending = [...pendingChats.values()].find((chat) => chat.request.cancellation_id === request.payload.cancellation_id);
    if (!pending) {
      sendResponse(request.request_id, { cancelled: cancelledAction });
      return;
    }
    clearTimeout(pending.timer);
    pendingChats.delete(pending.request.request_id);
    sendErrorResponse(pending.request.request_id, 'cancelled', '聊天动作已取消，未提交', false);
    sendResponse(request.request_id, { cancelled: true });
    return;
  }
  if (request.action === 'chat_action') {
    submitChat(request, config);
    return;
  }
  if (request.action !== 'shutdown') {
    if (!actions) {
      sendErrorResponse(request.request_id, 'capability_unavailable', '当前连接未启用行动能力', false);
      return;
    }
    if (state !== 'online') {
      sendErrorResponse(request.request_id, 'not_connected', '机器人尚未在线', true);
      return;
    }
    if (reactive?.danger()) {
      sendErrorResponse(request.request_id, 'safety_interrupted', '本地避险尚未解除', true);
      return;
    }
    void actions.run(request as ActionRequest).then((result) => sendResponse(request.request_id, result)).catch((error: unknown) => {
      sendErrorResponse(request.request_id, error instanceof ActionError ? error.code : 'action_failed', error instanceof Error ? error.message : '行动失败', false);
    });
    return;
  }
  sendResponse(request.request_id, { stopping: true });
  stop();
};

const handleLine = (line: string, config: WorkerConfig): void => {
  if (stopping) return;
  if (Buffer.byteLength(line, 'utf8') > MAX_FRAME_BYTES) {
    emitProtocolError('frame_too_large', '输入帧超过64KiB', false);
    process.exitCode = 1;
    stop();
    return;
  }
  let candidate: unknown;
  try {
    candidate = JSON.parse(line);
  } catch {
    emitProtocolError('invalid_json', '输入帧不是有效JSON', false);
    process.exitCode = 1;
    stop();
    return;
  }
  if (!validateRequest(candidate)) {
    emitProtocolError('invalid_request', '输入帧不符合request协议', false);
    process.exitCode = 1;
    stop();
    return;
  }
  handleRequest(candidate as Request, config);
};

const parseConfig = (): WorkerConfig | undefined => {
  const raw = process.env.MAICRAFT_WORKER_CONFIG;
  if (!raw) {
    emitProtocolError('config_missing', '缺少MAICRAFT_WORKER_CONFIG', false);
    process.exitCode = 1;
    return undefined;
  }
  let candidate: unknown;
  try {
    candidate = JSON.parse(raw);
  } catch {
    emitProtocolError('config_invalid_json', 'MAICRAFT_WORKER_CONFIG不是有效JSON', false);
    process.exitCode = 1;
    return undefined;
  }
  if (!validateConfig(candidate)) {
    emitProtocolError('config_invalid', 'worker配置不符合协议', false);
    process.exitCode = 1;
    return undefined;
  }
  return candidate as WorkerConfig;
};

const config = parseConfig();

const start = async (config: WorkerConfig | undefined): Promise<void> => {
  if (!config) {
    stop();
    return;
  }
  if (config.version !== VERIFIED_VERSION && (config.version !== NATIVE_VERSION || !config.experimental)) {
    emitProtocolError('unsupported_minecraft_version', `支持${VERIFIED_VERSION}；原生${NATIVE_VERSION}需要experimental=true`, false);
    process.exitCode = 1;
    stop();
    return;
  }
  if (config.auth === 'microsoft') {
    for (const name of Object.keys(process.env)) {
      if (/^(?:https?_proxy|all_proxy|no_proxy|node_use_env_proxy|debug)$/i.test(name)) delete process.env[name];
    }
    (createRequire(import.meta.url)('debug') as { disable(): void }).disable();
    console.log = console.info = console.debug = console.warn = console.error = () => {};
    if (!isAbsolute(config.profiles_folder)) {
      emitProtocolError('microsoft_cache_unavailable', 'Microsoft 凭据缓存必须使用宿主数据目录中的绝对路径', false);
      process.exitCode = 1;
      stop();
      return;
    }
    try {
      process.umask(0o077);
      mkdirSync(config.profiles_folder, { recursive: true, mode: 0o700 });
      accessSync(config.profiles_folder, constants.R_OK | constants.W_OK);
    } catch {
      emitProtocolError('microsoft_cache_unavailable', 'Microsoft 凭据缓存目录无法创建或读写', false);
      process.exitCode = 1;
      stop();
      return;
    }
  }
  if (config.login_password_env) {
    loginPassword = process.env[config.login_password_env] ?? '';
    if (!loginPassword || /[\s\u0000]/u.test(loginPassword)) {
      emitProtocolError('login_password_unavailable', '登录密码环境变量缺失或含命令分隔字符', false);
      process.exitCode = 1;
      stop();
      return;
    }
  }
  authenticated = config.auth !== 'microsoft' && !config.login_password_env;
  const failAuthentication = (code: string): void => {
    if (stopping) return;
    emitProtocolError(code, config.auth === 'microsoft' ? 'Microsoft 认证或正版服务器连接失败，请检查账号授权后重新启用连接' : '服务器登录认证失败或未在期限内完成', false);
    process.exitCode = 1;
    stop();
  };
  if (config.auth === 'microsoft') {
    const directFetch = globalThis.fetch;
    globalThis.fetch = async (url, options) => {
      const response = await directFetch(url, options);
      const endpoint = new URL(url instanceof globalThis.Request ? url.url : String(url));
      if (endpoint.origin === 'https://login.live.com' && endpoint.pathname === '/oauth20_token.srf') {
        const result: unknown = await response.clone().json();
        if (typeof result === 'object' && result !== null && 'error' in result && result.error !== 'authorization_pending' && result.error !== 'slow_down') {
          failAuthentication('microsoft_auth_rejected');
        }
      }
      return response;
    };
  }
  const { createBot } = await import('mineflayer');
  const pathfinderPlugin = config.version === VERIFIED_VERSION || config.actions_enabled ? (await import('mineflayer-pathfinder')).pathfinder : undefined;
  if (config.proxy_url) proxyConnection = createProxyConnection(config.proxy_url, config.host, config.port, config.login_timeout_ms ?? 30000);
  const ready: ReadyPayload = { capabilities: ['chat_action', 'observe', ...(config.actions_enabled ? ACTIONS : [])], minecraft_version: config.version, experimental: config.experimental };
  emitEvent('ready', ready);
  emitEvent('authentication', { state: authenticated ? 'not_required' : 'waiting' });
  emitEvent('state_changed', { state: 'connecting' } satisfies StateChangedPayload);
  if (!authenticated) authenticationTimer = scheduleTimeout(() => failAuthentication(config.auth === 'microsoft' ? 'microsoft_auth_timeout' : 'login_timeout'),
    config.auth === 'microsoft' ? config.microsoft_timeout_ms ?? 900000 : config.login_timeout_ms ?? 30000);
  bot = createBot({
    host: config.host,
    port: config.port,
    username: config.username,
    auth: config.auth,
    version: config.version,
    profilesFolder: config.profiles_folder,
    ...(config.auth === 'microsoft' ? {
      onMsaCode: (response) => {
        if (stopping) return;
        const payload = { verification_uri: response.verification_uri, user_code: response.user_code, expires_in: response.expires_in };
        if (deviceCodeShown || !validateDeviceCode(payload)) {
          failAuthentication('microsoft_auth_failed');
          return;
        }
        deviceCodeShown = true;
        emitEvent('microsoft_device_code', payload);
      }
    } : {}),
    logErrors: false,
    hideErrors: true,
    physicsEnabled: config.version !== NATIVE_VERSION || config.actions_enabled === true,
    ...(proxyConnection ? { connect: proxyConnection.connect } : {})
  });
  if (pathfinderPlugin) bot.loadPlugin(pathfinderPlugin);
  if (config.actions_enabled) bot.once('inject_allowed', () => {
    actions = createActionController(bot!, (task) => emitEvent('task_progress', { task }), () => observer?.refresh());
  });
  observer = createStateObserver(bot, config, () => ({ state, authenticated }), () => spawned,
    (payload) => emitEvent('snapshot', payload), () => ({ task: actions?.task() ?? null, danger: reactive?.danger() ?? null }));
  reactive = createReactiveController(bot, config.reactive ?? {
    enabled: false, sample_ms: 100, hostile_distance: 5, low_health: 8, low_hunger: 6, action_ms: 750, cooldown_ms: 2000
  }, config.actions_enabled === true, () => state === 'online', (code, message) => actions?.interrupt(code, message) ?? null,
  (payload) => emitEvent('danger', payload), () => observer?.refresh());
  if (config.auth === 'microsoft') bot._client.on('session', (session) => {
    if (stopping) return;
    if (typeof session.accessToken !== 'string' || !session.accessToken || !/^[a-f0-9]{32}$/i.test(session.selectedProfile.id) || !/^[A-Za-z0-9_]{1,16}$/.test(session.selectedProfile.name)) {
      failAuthentication('microsoft_auth_failed');
      return;
    }
    authenticated = true;
    emitEvent('authentication', { state: 'authenticated' });
    if (spawned) {
      clearTimeout(authenticationTimer);
      state = 'online';
      emitEvent('state_changed', { state } satisfies StateChangedPayload);
    }
    observer!.refresh();
  });
  bot.on('messagestr', (message, position) => {
    if (!config.login_password_env || authenticated || position !== 'system' || /^\s*[<［\[]/.test(message)) return;
    const text = message.replace(/§[0-9A-FK-OR]/gi, '').trim();
    if (loginSubmitted && /^(?:Connecting to game server\.\.\.|Successfully logged in!|Logged in successfully!|登录成功[！!]?|登陆成功[！!]?)$/i.test(text)) {
      authenticated = true;
      clearTimeout(authenticationTimer);
      emitEvent('authentication', { state: 'authenticated' });
      if (spawned) {
        state = 'online';
        emitEvent('state_changed', { state } satisfies StateChangedPayload);
      }
      observer!.refresh();
      return;
    }
    if (/^(?:Wrong password!|密码错误[！!]?|登录失败[！!]?)$/i.test(text)) {
      failAuthentication('login_rejected');
      return;
    }
    if (loginSubmitted) return;
    if (text !== 'Your account already exists! Use /login <password>' && text !== '首次进服：/register 密码 密码　已注册：/login 密码') return;
    loginSubmitted = true;
    emitEvent('authentication', { state: 'submitted' });
    bot!.chat(`/login ${loginPassword}`);
  });
  bot.on('spawn', () => {
    spawned = true;
    if (authenticated) clearTimeout(authenticationTimer);
    state = authenticated ? 'online' : 'connecting';
    emitEvent('state_changed', { state } satisfies StateChangedPayload);
    emitEvent('spawn', { username: bot?.username ?? config.username, dimension: currentDimension() } satisfies SpawnPayload);
    observer!.refresh();
  });
  bot.on('chat', (username, message) => {
    if (state !== 'online' || message.startsWith('/login ') || message.startsWith('/register ')) return;
    emitEvent('chat', { username, message, dimension: currentDimension() } satisfies ChatPayload);
  });
  bot.on('death', () => {
    spawned = false;
    state = 'dead';
    emitEvent('state_changed', { state } satisfies StateChangedPayload);
    emitEvent('death', {});
    observer!.refresh();
  });
  bot.on('respawn', () => {
    spawned = false;
    state = 'connecting';
    emitEvent('state_changed', { state } satisfies StateChangedPayload);
    emitEvent('respawn', {});
    observer!.refresh();
  });
  bot.on('kicked', (reason) => {
    spawned = false;
    authenticated = false;
    state = 'disconnected';
    emitEvent('kicked', { reason: reasonText(reason) } satisfies ReasonPayload);
    observer!.refresh();
  });
  bot.on('error', (error) => {
    if (config.auth === 'microsoft') {
      failAuthentication('microsoft_auth_failed');
      return;
    }
    emitProtocolError('mineflayer_error', error.message, !config.login_password_env && !config.proxy_url);
  });
  bot.on('end', (reason) => {
    spawned = false;
    clearTimeout(authenticationTimer);
    authenticated = false;
    state = 'disconnected';
    emitEvent('state_changed', { state } satisfies StateChangedPayload);
    emitEvent('disconnected', { reason: reasonText(reason) } satisfies ReasonPayload);
    observer!.sample();
    stop();
  });
};

process.stdin.setEncoding('utf8');
const input = createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on('line', (line) => {
  if (config) handleLine(line, config);
});
input.on('close', () => {
  if (!stopping) stop();
});
process.once('SIGTERM', () => stop());
process.once('SIGINT', () => stop());

void start(config).catch((error: unknown) => {
  emitProtocolError('worker_start_failed', config?.auth === 'microsoft' ? 'Microsoft 认证入口启动失败' : error instanceof Error ? error.message : 'worker启动失败', false);
  process.exitCode = 1;
  stop();
});
