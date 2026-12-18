import { Injectable, signal, computed, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { tap } from 'rxjs/operators';
import { LoginRequest, RegisterRequest, TokenResponse } from '../models/auth.model';
import { TaskService } from './task.service';
import { Observable } from 'rxjs';
import { AdminUser } from '../models/auth.model';
import { environment } from '../../environments/environment';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);
  private router = inject(Router);
  private taskService = inject(TaskService);

  private _token = signal<string | null>(localStorage.getItem('token'));
  
  readonly isLoggedIn = computed(() => !!this._token());
  
  readonly currentUser = computed(() => {
    const token = this._token();
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return (payload.username ?? payload.sub) as string;
    } catch {
      return null;
    }
  });

  getToken(): string | null {
    return this._token();
  }

  login(data: LoginRequest) {
    return this.http.post<TokenResponse>(`${environment.apiUrl}/login`, data).pipe(
      tap((res) => {
        localStorage.setItem('token', res.access_token);
        this._token.set(res.access_token);
      })
    );
  }

  register(data: RegisterRequest) {
    return this.http.post(`${environment.apiUrl}/register`, data);
  }

  logout(): void {
    localStorage.removeItem('token');
    this._token.set(null);
    this.taskService.tasksResource.set([]); 
    this.router.navigate(['/login']);
  }

  deleteAccount(): Observable<void> {
    return this.http.delete<void>(`${environment.apiUrl}/users/me`);
  }

  updateProfile(username: string): Observable<any> {
    return this.http.put(`${environment.apiUrl}/users/me`, { username });
  }

  checkEmailExists(email: string): Observable<{ exists: boolean }> {
    return this.http.get<{ exists: boolean }>(
      `${environment.apiUrl}/users/exists`,
      { params: { email } }
    );
  }

  readonly isAdmin = computed(() => {
    const token = this._token();
    if (!token) return false;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return payload.role === 'admin';
    } catch {
      return false;
    }
  });

  getAllUsers(): Observable<AdminUser[]> {
    return this.http.get<AdminUser[]>(`${environment.apiUrl}/admin/users`);
  }

  deleteUser(tenantId: string): Observable<void> {
    return this.http.delete<void>(`${environment.apiUrl}/admin/users/${tenantId}`);
  }
}