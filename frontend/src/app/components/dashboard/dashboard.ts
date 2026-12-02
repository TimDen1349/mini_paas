// components/dashboard/dashboard.component.ts
import { Component, OnInit, OnDestroy, inject, signal } from '@angular/core';
import { DatePipe, NgFor, NgIf } from '@angular/common';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { TaskService } from '../../services/task.service';
import { WebSocketService } from '../../services/websocket.service';
import { Task } from '../../models/task.model';
import { ClusterEvent, DeploymentSnapshot } from '../../models/cluster-event.model';
import { StatusPipe } from '../../pipes/status.pipe';
import { HighlightDirective } from '../../directives/highlight.directive';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [NgFor, NgIf, RouterLink, DatePipe, StatusPipe, HighlightDirective],
  templateUrl: './dashboard.component.html',
})
export class DashboardComponent implements OnInit, OnDestroy {
  private taskService = inject(TaskService);
  private wsService = inject(WebSocketService);

  readonly tenantId = 'minikube';
  readonly tasks = signal<Task[]>([]);
  readonly deployments = signal<DeploymentSnapshot[]>([]);
  private wsSub?: Subscription;

  ngOnInit(): void {
    this.taskService.getByTenant(this.tenantId).subscribe({
      next: (tasks) => this.tasks.set(tasks),
      error: (err) => console.error('Failed to load tasks', err),
    });

    this.wsSub = this.wsService.connect(this.tenantId).subscribe({
      next: (event: ClusterEvent) => {
        this.deployments.update((current) => {
          const others = current.filter(
            (d) => d.name !== event.object.name,
          );
          return event.type === 'DELETED'
            ? others
            : [...others, event.object];
        });
      },
      error: (err) => console.error('WebSocket error', err),
    });
  }

  ngOnDestroy(): void {
    this.wsSub?.unsubscribe();
  }
}