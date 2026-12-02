// services/websocket.service.ts
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { ClusterEvent } from '../models/cluster-event.model';

@Injectable({ providedIn: 'root' })
export class WebSocketService {
  private socket: WebSocket | null = null;

  connect(tenantId: string): Observable<ClusterEvent> {
    return new Observable<ClusterEvent>((subscriber) => {
      this.socket = new WebSocket(`ws://localhost:8000/ws/${tenantId}`);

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
    });
  }
}