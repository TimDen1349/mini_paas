// models/cluster-event.model.ts
export interface DeploymentSnapshot {
  name: string;
  namespace: string;
  replicas: number;
  availableReplicas: number;
  readyReplicas: number;
  images: string[];
}

export interface ClusterEvent {
  tenant_id: string;
  type: 'ADDED' | 'MODIFIED' | 'DELETED';
  object: DeploymentSnapshot;
}