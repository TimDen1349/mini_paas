// services/api.service.ts
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

export class ApiService<T> {
  constructor(
    protected http: HttpClient,
    protected baseUrl: string,
  ) {}

  getAll(): Observable<T[]> {
    return this.http.get<T[]>(this.baseUrl);
  }

  getById(id: string): Observable<T> {
    return this.http.get<T>(`${this.baseUrl}/${id}`);
  }

  create(dto: Partial<T>): Observable<T> {
    return this.http.post<T>(this.baseUrl, dto);
  }

  update(id: string, dto: Partial<T>): Observable<T> {
    return this.http.put<T>(`${this.baseUrl}/${id}`, dto);
  }

  delete(id: string): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/${id}`);
  }
}