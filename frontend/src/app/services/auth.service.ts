import { Injectable, signal, computed, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { tap } from 'rxjs/operators';
import { LoginRequest, RegisterRequest, TokenResponse } from '../models/auth.model';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);
  private router = inject(Router);

  // Инициализируем сигнал токеном из localStorage (чтобы сессия жила после перезагрузки)
  private _token = signal<string | null>(localStorage.getItem('token'));
  
  // Публичный computed-сигнал для проверки статуса
  readonly isLoggedIn = computed(() => !!this._token());
  
  // Имя пользователя (извлекаем из payload токена)
  readonly currentUser = computed(() => {
    const token = this._token();
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return payload.sub as string;
    } catch {
      return null;
    }
  });

  getToken(): string | null {
    return this._token();
  }

  login(data: LoginRequest) {
    return this.http.post<TokenResponse>('http://localhost:8000/login', data).pipe(
      tap((res) => {
        localStorage.setItem('token', res.access_token);
        this._token.set(res.access_token);
      })
    );
  }

  register(data: RegisterRequest) {
    return this.http.post('http://localhost:8000/register', data);
  }

  logout(): void {
    localStorage.removeItem('token');
    this._token.set(null);
    this.router.navigate(['/login']);
  }
}