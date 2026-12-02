// services/task.service.ts
import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiService } from './api.service';
import { CreateTaskDto, Task } from '../models/task.model';

@Injectable({ providedIn: 'root' })
export class TaskService extends ApiService<Task> {
  constructor() {
    super(inject(HttpClient), 'http://localhost:8000/tasks');
  }

  getByTenant(tenantId: string): Observable<Task[]> {
    return this.http.get<Task[]>(`${this.baseUrl}/${tenantId}`);
  }

  enqueue(dto: CreateTaskDto): Observable<Task> {
    return this.http.post<Task>(this.baseUrl, dto);
  }
}