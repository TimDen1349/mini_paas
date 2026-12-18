// models/cluster-event.model.ts

export interface DeploymentSnapshot {
  name: string;
  namespace: string;
  replicas: number;
  availableReplicas: number;
  readyReplicas: number;
  images: string[];
  host_port?: number | null;
  container_port?: number;
}

export interface DeploymentEvent {
  kind: 'deployment';
  tenant_id: string;
  type: 'ADDED' | 'MODIFIED' | 'DELETED';
  object: DeploymentSnapshot;
}

export interface TaskEvent {
  kind: 'task';
  tenant_id: string;
  task_id: string;
  status: 'done' | 'failed';
}

export type ClusterEvent = DeploymentEvent | TaskEvent;
