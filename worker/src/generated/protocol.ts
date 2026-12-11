/* 此文件由 protocol/bridge.schema.json 自动生成，请勿手动编辑。 */

export type Request =
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "navigate";
      payload: NavigatePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "interact";
      payload: InteractPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "mine";
      payload: MinePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "place";
      payload: PlacePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "inventory_action";
      payload: InventoryActionPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "craft_process";
      payload: CraftProcessPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "combat";
      payload: CombatPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "collect_and_deliver";
      payload: CollectAndDeliverPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "build_structure";
      payload: BuildStructurePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "redstone_inspect";
      payload: RedstoneInspectPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "redstone_operate";
      payload: RedstoneOperatePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "automation_monitor";
      payload: AutomationMonitorPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "farm_maintenance";
      payload: FarmMaintenancePayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "health" | "observe" | "shutdown";
      payload: EmptyPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "chat_action";
      payload: ChatActionPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    }
  | {
      version: 1;
      kind: "request";
      request_id: string;
      action: "cancel";
      payload: CancelPayload;
      deadline_ms: number;
      task_id?: string;
      cancellation_id?: string;
    };

export type Response =
  | {
      version: 1;
      kind: "response";
      request_id: string;
      ok: true;
      result: {
        [k: string]: unknown;
      };
    }
  | {
      version: 1;
      kind: "response";
      request_id: string;
      ok: false;
      error: ResponseError;
    };

export type Event =
  | {
      version: 1;
      kind: "event";
      event: "danger";
      sequence: number;
      timestamp: number;
      payload: DangerPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "task_progress";
      sequence: number;
      timestamp: number;
      payload: TaskProgressPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "ready";
      sequence: number;
      timestamp: number;
      payload: ReadyPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "spawn";
      sequence: number;
      timestamp: number;
      payload: SpawnPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "authentication";
      sequence: number;
      timestamp: number;
      payload: AuthenticationPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "microsoft_device_code";
      sequence: number;
      timestamp: number;
      payload: MicrosoftDeviceCodePayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "chat";
      sequence: number;
      timestamp: number;
      payload: ChatPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "state_changed";
      sequence: number;
      timestamp: number;
      payload: StateChangedPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "snapshot";
      sequence: number;
      timestamp: number;
      payload: SnapshotPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "death" | "respawn";
      sequence: number;
      timestamp: number;
      payload: EmptyPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "kicked" | "disconnected";
      sequence: number;
      timestamp: number;
      payload: ReasonPayload;
    }
  | {
      version: 1;
      kind: "event";
      event: "error";
      sequence: number;
      timestamp: number;
      payload: ResponseError;
    };

export type Frame = Request | Response | Event;

export interface MaiCraftBridge {
  $defs: {
    [k: string]: unknown;
  };
  [k: string]: unknown;
}

export interface WorkerConfig {
  host: string;
  port: number;
  username: string;
  auth?: "offline" | "microsoft";
  version: string;
  edition: "java";
  release: "release";
  experimental: boolean;
  profiles_folder: string;
  chat_cooldown_ms: number;
  actions_enabled?: boolean;
  reactive?: ReactiveConfig;
  proxy_url?: string;
  login_password_env?: string;
  login_timeout_ms?: number;
  microsoft_timeout_ms?: number;
}

export interface ReactiveConfig {
  enabled: boolean;
  sample_ms: number;
  hostile_distance: number;
  low_health: number;
  low_hunger: number;
  action_ms: number;
  cooldown_ms: number;
}

export interface NavigatePayload {
  target: Vector3;
  range?: number;
  max_distance?: number;
}

export interface Vector3 {
  x: number;
  y: number;
  z: number;
}

export interface InteractPayload {
  position: Vector3;
  operation: "activate" | "open" | "close";
}

export interface MinePayload {
  position: Vector3;
}

export interface PlacePayload {
  position: Vector3;
  item: string;
  face?: "up" | "down" | "north" | "south" | "east" | "west";
}

export interface InventoryActionPayload {
  operation: "equip" | "toss" | "move" | "select";
  item?: string;
  count?: number;
  from_slot?: number;
  to_slot?: number;
  slot?: number;
  destination?: "hand" | "off-hand" | "head" | "torso" | "legs" | "feet";
}

export interface CraftProcessPayload {
  item: string;
  count?: number;
  table?: Vector3;
}

export interface CombatPayload {
  entity_id: number;
  operation: "attack" | "stop";
  attacks?: number;
}

export interface CollectAndDeliverPayload {
  entity_id: number;
  target: Vector3;
  item: string;
  count?: number;
}

export interface BuildStructurePayload {
  
  blocks: PlacePayload[];
}

export interface RedstoneInspectPayload {
  
  positions: BlockPosition[];
}

export interface BlockPosition {
  x: number;
  y: number;
  z: number;
}

export interface RedstoneOperatePayload {
  position: BlockPosition;
  powered: boolean;
  verify_timeout_ms?: number;
}

export interface AutomationCheck {
  position: BlockPosition;
  block: string;
  properties?: {
    [k: string]: string | number | boolean;
  };
}

export interface AutomationMonitorPayload {
  
  checks: AutomationCheck[];
  container?: BlockPosition;
  item?: string;
  minimum_count?: number;
  maximum_count?: number;
  verify_timeout_ms?: number;
}

export interface FarmMaintenancePayload {
  
  positions: BlockPosition[];
  replant: true;
}

export interface TaskSummary {
  request_id: string;
  action: string;
  status: "running" | "interrupted";
  started_at: number;
}

export interface DangerSummary {
  reason: string;
  priority: number;
  detected_at: number;
}

export interface DangerPayload {
  danger: DangerSummary | null;
  action: string;
  interrupted_request_id: string | null;
}

export interface TaskProgressPayload {
  task: TaskSummary | null;
}

export interface EmptyPayload {}

export interface ChatActionPayload {
  text: string;
}

export interface CancelPayload {
  cancellation_id: string;
}

export interface ResponseError {
  code: string;
  message: string;
  retryable: boolean;
}

export interface ReadyPayload {
  
  capabilities: (
    | "chat_action"
    | "observe"
    | "navigate"
    | "interact"
    | "mine"
    | "place"
    | "inventory_action"
    | "craft_process"
    | "combat"
    | "collect_and_deliver"
    | "build_structure"
    | "redstone_inspect"
    | "redstone_operate"
    | "automation_monitor"
    | "farm_maintenance"
  )[];
  minecraft_version: string;
  experimental: boolean;
}

export interface SpawnPayload {
  username: string;
  dimension: string;
}

export interface ChatPayload {
  username: string;
  uuid?: string;
  message: string;
  dimension: string;
}

export interface StateChangedPayload {
  state: "connecting" | "online" | "dead" | "disconnected";
}

export interface AuthenticationPayload {
  state: "not_required" | "waiting" | "submitted" | "authenticated";
}

export interface MicrosoftDeviceCodePayload {
  verification_uri: "https://www.microsoft.com/link";
  user_code: string;
  expires_in: number;
}

export interface EntitySummary {
  id: number;
  name: string;
  type: string;
  username: string | null;
  position: Vector3;
  velocity: Vector3;
  distance: number;
}

export interface InventorySummary {
  
  items: {
    slot: number;
    name: string;
    count: number;
  }[];
  empty_slots: number;
  selected_slot: number | null;
}

export interface BlockSummary {
  position: Vector3;
  name: string;
  state_id: number;
}

export interface BotSnapshot {
  snapshot_version: 1;
  revision: number;
  captured_at: number;
  connection: {
    state: "connecting" | "online" | "dead" | "disconnected";
    authenticated: boolean;
  };
  server: {
    host: string;
    port: number;
    version: string;
  };
  player: {
    username: string;
    uuid: string | null;
  };
  dimension: string;
  position: Vector3 | null;
  velocity: Vector3 | null;
  health: number | null;
  hunger: number | null;
  
  entities: EntitySummary[];
  inventory: InventorySummary;
  
  blocks: BlockSummary[];
  task: TaskSummary | null;
  danger: DangerSummary | null;
}

export interface SnapshotPayload {
  snapshot: BotSnapshot;
  
  changed: (
    | "connection"
    | "server"
    | "player"
    | "dimension"
    | "position"
    | "velocity"
    | "health"
    | "hunger"
    | "entities"
    | "inventory"
    | "blocks"
    | "task"
    | "danger"
  )[];
}

export interface ReasonPayload {
  reason: string;
}
