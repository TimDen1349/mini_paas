// components/dashboard/dashboard.component.ts
import { Component, OnInit, inject, DestroyRef, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { HttpClient, httpResource } from '@angular/common/http';
import { WebSocketService } from '../../services/websocket.service';
import { Task } from '../../models/task.model';
import { ClusterEvent, DeploymentSnapshot, DeploymentEvent, TaskEvent } from '../../models/cluster-event.model';
import { StatusPipe } from '../../pipes/status.pipe';
import { HighlightDirective } from '../../directives/highlight.directive';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from '../../services/auth.service';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [RouterLink, StatusPipe, HighlightDirective],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
})
export class DashboardComponent implements OnInit {
  private wsService = inject(WebSocketService);
  private http = inject(HttpClient);
  private destroyRef = inject(DestroyRef);
  private authService = inject(AuthService);
  readonly tasksResource = httpResource<Task[]>(() => `http://localhost:8000/tasks`);
  readonly tenantId = this.authService.currentUser;
  readonly deployments = signal<DeploymentSnapshot[]>([]);

  ngOnInit(): void {
    this.http
      .get<DeploymentSnapshot[]>(`http://localhost:8000/clusters/deployments`)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (data) => this.deployments.set(data),
        error: (err) => console.error('Failed to load initial deployments', err),
      });

    this.wsService
      .connect()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((event: ClusterEvent) => {
        if (event.kind === 'deployment') {
          const deployEvent = event as DeploymentEvent;
          this.deployments.update((current) => {
            const others = current.filter((d) => d.name !== deployEvent.object.name);
            return deployEvent.type === 'DELETED' ? others : [...others, deployEvent.object];
          });
        } else if (event.kind === 'task') {
          // Задача обновилась — принудительно перезапрашиваем список задач
          this.tasksResource.reload();
        }
      });
  }

  logout() {
    this.authService.logout();
  }
}