// models/task.model.ts
export type TaskType = 'deploy' | 'scale' | 'update' | 'delete';
export type TaskStatus = 'pending' | 'processing' | 'done' | 'failed';

export interface Task {
  id: string;
  tenant_id: string;
  type: TaskType;
  payload: Record<string, unknown>;
  status: TaskStatus;
}

export interface CreateTaskDto {
  tenant_id: string;
  type: TaskType;
  payload: Record<string, unknown>;
}