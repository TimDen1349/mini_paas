// services/websocket.service.ts
import { Injectable, inject } from '@angular/core';
import { Observable, retry, timer } from 'rxjs';
import { ClusterEvent } from '../models/cluster-event.model';
import { AuthService } from './auth.service'; // Предполагается, что сервис будет создан на 3 этапе
import { environment } from '../../enviroments/environments';

@Injectable({ providedIn: 'root' })
export class WebSocketService {
  private socket: WebSocket | null = null;
  private authService = inject(AuthService);

  connect(): Observable<ClusterEvent> {
    return new Observable<ClusterEvent>((subscriber) => {
      const token = this.authService.getToken(); // Метод получения токена
      if (!token) {
        subscriber.error('No token available');
        return;
      }
      const wsBase = environment.wsUrl ||
        `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`;
        this.socket = new WebSocket(`${wsBase}/ws?token=${token}`);
      
      this.socket.onmessage = (event) => {
        try {
          subscriber.next(JSON.parse(event.data) as ClusterEvent);
        } catch {
          // Игнорируем невалидный JSON, чтобы поток не рвался.
        }
      };
      this.socket.onerror = (err) => subscriber.error(err);
      this.socket.onclose = () => subscriber.complete();

      // Teardown-функция: вызывается при unsubscribe().
      return () => {
        this.socket?.close();
        this.socket = null;
      };
    }).pipe(
      retry({
        count: 10,
        delay: (_error, retryCount) => timer(1000 * 2 ** (retryCount - 1)),
      }),
    );
  }
}