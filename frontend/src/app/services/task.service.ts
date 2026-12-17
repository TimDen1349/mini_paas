import { Injectable, inject } from '@angular/core';
import { HttpClient, httpResource } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiService } from './api.service';
import { CreateTaskDto, Task } from '../models/task.model';
import { DeploymentSnapshot } from '../models/cluster-event.model';

@Injectable({ providedIn: 'root' })
export class TaskService extends ApiService<Task> {
  constructor() {
    super(inject(HttpClient), 'http://localhost:8000/tasks');
  }

  readonly tasksResource = httpResource<Task[]>(() => 'http://localhost:8000/tasks');

  enqueue(dto: CreateTaskDto): Observable<Task> {
    return this.http.post<Task>(this.baseUrl, dto);
  }

  getDeployments(): Observable<DeploymentSnapshot[]> {
    return this.http.get<DeploymentSnapshot[]>('http://localhost:8000/clusters/deployments');
  }

  deploymentExists(name: string): Observable<{ exists: boolean }> {
    return this.http.get<{ exists: boolean }>(`http://localhost:8000/clusters/deployments/${name}/exists`);
  }

  deleteTask(taskId: string): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/${taskId}`);
  }
}