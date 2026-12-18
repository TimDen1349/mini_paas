// frontend/src/app/components/dashboard/dashboard.component.ts
import { Component, OnInit, inject, DestroyRef, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { WebSocketService } from '../../services/websocket.service';
import { TaskService } from '../../services/task.service';
import { AuthService } from '../../services/auth.service';
import { ClusterEvent, DeploymentSnapshot, DeploymentEvent } from '../../models/cluster-event.model';
import { StatusPipe } from '../../pipes/status.pipe';
import { HighlightDirective } from '../../directives/highlight.directive';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AdminUser } from '../../models/auth.model';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [RouterLink, StatusPipe, HighlightDirective],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css'
})
export class DashboardComponent implements OnInit {
  private wsService = inject(WebSocketService);
  private taskService = inject(TaskService);
  private authService = inject(AuthService);
  private destroyRef = inject(DestroyRef);
  readonly publicHost = location.hostname;

  getDeployUrl(hostPort: number): string {
    return `http://${this.publicHost}:${hostPort}`;
  }
  
  readonly tasksResource = this.taskService.tasksResource;
  readonly deployments = signal<DeploymentSnapshot[]>([]);
  readonly tenantId = this.authService.currentUser;

  readonly isAdmin = this.authService.isAdmin;
  readonly usersForAdmin = signal<AdminUser[]>([]);
  readonly userToDelete = signal<string>('');

  tasksForDeletion = signal<string>('');

  ngOnInit(): void {
    this.taskService.getDeployments()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (data) => this.deployments.set(data),
        error: (err) => console.error('Failed to load initial deployments', err),
      });

    this.wsService.connect()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((event: ClusterEvent) => {
        if (event.kind === 'deployment') {
          const deployEvent = event as DeploymentEvent;
          this.deployments.update((current) => {
            const others = current.filter((d) => d.name !== deployEvent.object.name);
            return deployEvent.type === 'DELETED' ? others : [...others, deployEvent.object];
          });
        } else if (event.kind === 'task') {
          this.tasksResource.reload();
        }
      });
    if (this.isAdmin()) {
      this.loadUsersForAdmin();
    }
  }

  logout(): void {
    this.authService.logout();
  }

  deleteTask() {
    const taskId = this.tasksForDeletion();
    if (!taskId) return;
    if (confirm('Удалить запись о задаче? (Действие в кластере останется)')) {
      this.taskService.deleteTask(taskId).subscribe(() => {
        this.tasksResource.reload();
        this.tasksForDeletion.set('');
      });
    }
  }

  deleteAccount() {
    if (confirm('ВНИМАНИЕ! Это удалит ваш кластер и все данные. Продолжить?')) {
      this.authService.deleteAccount().subscribe(() => {
        this.authService.logout();
      });
    }
  }

  changeUsername() {
    const newName = prompt('Введите новое имя пользователя:');
    if (newName) {
      this.authService.updateProfile(newName).subscribe({
        next: () => {
          alert('Имя изменено! Войдите заново.');
          this.authService.logout();
        },
        error: (err) => alert('Ошибка: ' + err.error.detail)
      });
    }
  }

  loadUsersForAdmin(): void {
    this.authService.getAllUsers().subscribe({
      next: (users) => this.usersForAdmin.set(users),
      error: (err) => console.error('Failed to load users for admin', err),
    });
  }

  deleteUser(): void {
    const tid = this.userToDelete();
    if (!tid) return;
    const user = this.usersForAdmin().find((u) => u.tenant_id === tid);
    if (!confirm(`Удалить пользователя '${user?.username ?? tid}'? Кластер и все данные будут удалены.`)) {
      return;
    }
    this.authService.deleteUser(tid).subscribe({
      next: () => {
        this.loadUsersForAdmin();
        this.userToDelete.set('');
      },
      error: (err) => alert('Ошибка: ' + (err.error?.detail || err.message || 'Неизвестная ошибка')),
    });
  }
}
