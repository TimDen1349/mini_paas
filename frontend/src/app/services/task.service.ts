import { Injectable, inject } from '@angular/core';
import { HttpClient, httpResource } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiService } from './api.service';
import { CreateTaskDto, Task } from '../models/task.model';
import { DeploymentSnapshot } from '../models/cluster-event.model';
import { environment } from '../../environments/environment';

@Injectable({ providedIn: 'root' })
export class TaskService extends ApiService<Task> {
  constructor() {
    super(inject(HttpClient), `${environment.apiUrl}/tasks`);
  }

  readonly tasksResource = httpResource<Task[]>(() => `${environment.apiUrl}/tasks`);

  enqueue(dto: CreateTaskDto): Observable<Task> {
    return this.http.post<Task>(this.baseUrl, dto);
  }

  getDeployments(): Observable<DeploymentSnapshot[]> {
    return this.http.get<DeploymentSnapshot[]>(`${environment.apiUrl}/clusters/deployments`);
  }

  deploymentExists(name: string): Observable<{ exists: boolean }> {
    return this.http.get<{ exists: boolean }>(`${environment.apiUrl}/clusters/deployments/${name}/exists`);
  }

  deleteTask(taskId: string): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/${taskId}`);
  }
}